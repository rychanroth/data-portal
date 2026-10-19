"""Data processing layer for uploaded data files.

Reads .xlsx, .csv, .tsv, and .parquet uploads entirely in memory, profiles
the data with Pandas, and generates Plotly chart fragments for the
dashboard template. Nothing in this module touches the filesystem.
"""

import zipfile
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.io as pio
from django.core.files.uploadedfile import UploadedFile
from openpyxl.utils.exceptions import InvalidFileException
from plotly.graph_objects import Figure
from pyarrow import ArrowInvalid, ArrowNotImplementedError

pio.templates.default = 'plotly_white'

NUMERIC = 'numeric'
DATETIME = 'datetime'
CATEGORICAL = 'categorical'

PREVIEW_ROWS = 10
MAX_CHARTS = 10
MAX_CHARTS_PER_TYPE = 4
MAX_CATEGORICAL_BARS = 15
MAX_LINE_SERIES = 3


class UnsupportedFormatError(ValueError):
    """Raised by read_dataframe() when no parser matches the extension."""


# Everything process_workbook converts into a user-facing banner —
# the service layer never lets these escape to a 500.
PARSE_ERRORS = (
    ValueError,               # covers UnsupportedFormatError, UnicodeDecodeError
    TypeError,
    KeyError,
    # .xlsx
    zipfile.BadZipFile,
    InvalidFileException,
    # .csv / .tsv
    pd.errors.ParserError,
    pd.errors.EmptyDataError,
    UnicodeDecodeError,       # subclass of ValueError; listed for readability
    # .parquet
    ArrowInvalid,             # e.g. "Parquet magic bytes not found" on corrupt files
    ArrowNotImplementedError,
    OSError,                  # pyarrow surfaces some truncated files this way
)


def process_workbook(uploaded_file: UploadedFile) -> dict:
    """Analyze an uploaded data file in memory.

    Never raises for bad input: parse failures come back as
    ``{'error': ...}`` so the view layer stays free of data logic.

    Args:
        uploaded_file: The validated upload from the request.

    Returns:
        Context dict for the dashboard template, containing either an
        ``error`` message or the full analysis results.
    """
    try:
        df = read_dataframe(uploaded_file)
    except PARSE_ERRORS as exc:
        detail = ' '.join(str(exc).split())[:120] or type(exc).__name__
        return {'error': f'Could not read the file. ({detail})'}

    if df.empty:
        return {'error': 'The uploaded file contains no data.'}

    df = _normalize(df)
    column_types = _infer_column_types(df)
    preview_columns, preview_rows = _build_preview(df, column_types)

    return {
        'filename': uploaded_file.name,
        'size_display': _format_size(uploaded_file.size),
        'row_count': len(df),
        'column_count': len(df.columns),
        'duplicate_rows': int(df.duplicated().sum()),
        'profiles': _build_profiles(df, column_types),
        'charts': _build_charts(df, column_types),
        'preview_columns': preview_columns,
        'preview_rows': preview_rows,
    }


# --- Format readers ---------------------------------------------------------
# Each reader takes a freshly-seeked BytesIO and returns a raw DataFrame.
# Type inference / profiling happens downstream and is format-agnostic.


def _read_xlsx(stream: BytesIO) -> pd.DataFrame:
    """First worksheet of an .xlsx workbook (openpyxl engine)."""
    with pd.ExcelFile(stream, engine='openpyxl') as workbook:
        return workbook.parse(workbook.sheet_names[0])


def _read_csv(stream: BytesIO) -> pd.DataFrame:
    """Comma-separated text; utf-8-sig strips the BOM Excel exports add."""
    return pd.read_csv(stream, sep=',', encoding='utf-8-sig')


def _read_tsv(stream: BytesIO) -> pd.DataFrame:
    """Tab-separated text; same BOM handling as CSV."""
    return pd.read_csv(stream, sep='\t', encoding='utf-8-sig')


def _read_parquet(stream: BytesIO) -> pd.DataFrame:
    """Arrow columnar file via pyarrow — reads straight from the buffer."""
    return pd.read_parquet(stream, engine='pyarrow')


READERS: dict[str, Callable] = {
    '.xlsx': _read_xlsx,
    '.csv': _read_csv,
    '.tsv': _read_tsv,
    '.parquet': _read_parquet,
}


def read_dataframe(uploaded_file: UploadedFile) -> pd.DataFrame:
    """Dispatch an upload to the matching reader by file extension.

    Raises (never swallows) so process_workbook owns the error banner.
    """
    suffix = Path(uploaded_file.name).suffix.lower()
    reader = READERS.get(suffix)
    if reader is None:
        raise UnsupportedFormatError(
            f'No parser registered for "{suffix}" '
            f'(expected one of: {", ".join(sorted(READERS))})'
        )

    uploaded_file.seek(0)
    stream = BytesIO(uploaded_file.read())

    frame = reader(stream)

    # Uniform hygiene for every format: drop columns that are entirely
    # empty (Excel ghost columns, CSVs saved with trailing commas, ...).
    return frame.dropna(axis=1, how='all')


def _normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce string columns to numeric or datetime where safely possible."""
    df = df.copy()
    for name in df.columns:
        if not pd.api.types.is_object_dtype(df[name]):
            continue
        numeric = _try_numeric(df[name])
        if numeric is not None:
            df[name] = numeric
            continue
        dates = _try_datetime(df[name])
        if dates is not None:
            df[name] = dates
    return df


def _try_numeric(series: pd.Series) -> pd.Series | None:
    """Return a numeric version of the series, or None if any value fails."""
    coerced = pd.to_numeric(series, errors='coerce')
    # An identical null mask means every originally-present value parsed.
    if series.notna().any() and coerced.notna().equals(series.notna()):
        return coerced
    return None


def _try_datetime(series: pd.Series) -> pd.Series | None:
    """Return a datetime version of the series, or None if not date-like."""
    non_null = series.dropna()
    if non_null.empty:
        return None
    # Guard: pure numbers would otherwise parse as nanosecond timestamps.
    sample = str(non_null.iloc[0])
    if not any(separator in sample for separator in ('-', '/', ':')):
        return None
    try:
        # format='mixed' permits varying formats across rows (pandas >= 2.0).
        parsed = pd.to_datetime(series, errors='raise', format='mixed')
    except (ValueError, TypeError, OverflowError):
        return None
    return None if parsed.isna().all() else parsed


def _infer_column_types(df: pd.DataFrame) -> dict[str, str]:
    """Classify each column as numeric, datetime, or categorical."""
    column_types: dict[str, str] = {}
    for name, series in df.items():
        if pd.api.types.is_numeric_dtype(series):
            column_types[name] = NUMERIC
        elif pd.api.types.is_datetime64_any_dtype(series):
            column_types[name] = DATETIME
        else:
            column_types[name] = CATEGORICAL
    return column_types


def _build_profiles(df: pd.DataFrame, column_types: dict[str, str]) -> list[dict]:
    """Compute per-column summary statistics for the profile table."""
    profiles = []
    for name, column_type in column_types.items():
        series = df[name]
        profile = {
            'name': name,
            'type': column_type,
            'non_null': int(series.notna().sum()),
            'nulls': int(series.isna().sum()),
            'unique': int(series.nunique()),
        }
        if column_type == NUMERIC:
            profile.update(mean=series.mean(), min=series.min(), max=series.max())
        elif column_type == DATETIME:
            profile.update(min=series.min(), max=series.max())
        profiles.append(profile)
    return profiles


def _build_charts(df: pd.DataFrame, column_types: dict[str, str]) -> list[dict]:
    """Generate Plotly chart fragments matched to the inferred column types."""
    charts: list[dict] = []
    charts += _distribution_charts(df, column_types)
    charts += _breakdown_charts(df, column_types)
    charts += _timeline_charts(df, column_types)
    return charts[:MAX_CHARTS]


def _distribution_charts(
    df: pd.DataFrame, column_types: dict[str, str]
) -> list[dict]:
    """Histogram for each numeric column."""
    charts = []
    numeric = [name for name, kind in column_types.items() if kind == NUMERIC]
    for name in numeric[:MAX_CHARTS_PER_TYPE]:
        fig = px.histogram(df, x=name)
        charts.append(_package_chart(fig, f'Distribution — {name}'))
    return charts


def _breakdown_charts(
    df: pd.DataFrame, column_types: dict[str, str]
) -> list[dict]:
    """Horizontal bar chart of the most frequent values per categorical column."""
    charts = []
    categorical = [
        name for name, kind in column_types.items() if kind == CATEGORICAL
    ]
    for name in categorical[:MAX_CHARTS_PER_TYPE]:
        counts = df[name].value_counts().head(MAX_CATEGORICAL_BARS)
        if counts.empty:
            continue
        fig = px.bar(
            x=counts.values,
            y=counts.index.astype(str),
            orientation='h',
            labels={'x': 'count', 'y': name},
        )
        fig.update_yaxes(autorange='reversed')
        charts.append(_package_chart(fig, f'Top values — {name}'))
    return charts


def _timeline_charts(df: pd.DataFrame, column_types: dict[str, str]) -> list[dict]:
    """Line chart of numeric columns over each datetime column."""
    numeric = [
        name for name, kind in column_types.items() if kind == NUMERIC
    ][:MAX_LINE_SERIES]
    if not numeric:
        return []

    charts = []
    dates = [name for name, kind in column_types.items() if kind == DATETIME]
    for name in dates[:MAX_CHARTS_PER_TYPE]:
        frame = df[[name, *numeric]].dropna().sort_values(name)
        if frame.empty:
            continue
        fig = px.line(frame, x=name, y=numeric)
        charts.append(_package_chart(fig, f'Trend over {name}'))
    return charts


def _build_preview(
    df: pd.DataFrame, column_types: dict[str, str]
) -> tuple[list[str], list[dict]]:
    """Return the first rows as template-friendly records (NaN -> None)."""
    preview = df.head(PREVIEW_ROWS).copy()
    for name, column_type in column_types.items():
        if column_type == DATETIME:
            preview[name] = preview[name].dt.strftime('%Y-%m-%d %H:%M')
    preview = preview.astype(object).where(preview.notna(), None)
    return list(preview.columns), preview.to_dict('records')


def _package_chart(fig: Figure, title: str) -> dict:
    """Standardize chart dimensions and serialize to an HTML fragment.

    The Plotly modebar stays enabled so users can export charts
    client-side (camera icon -> PNG at 2x scale) with zero backend work.
    Swap 'png' for 'svg' in toImageButtonOptions for vector exports.
    """
    fig.update_layout(
        margin=dict(l=10, r=10, t=10, b=10),
        height=320,
    )
    html = pio.to_html(
        fig,
        full_html=False,
        include_plotlyjs=False,
        config={
            'displayModeBar': True,
            'displaylogo': False,
            'toImageButtonOptions': {'format': 'png', 'scale': 2},
        },
    )
    return {'title': title, 'html': html}


def _format_size(size_bytes: int) -> str:
    """Render a byte count as a human-readable string."""
    size = float(size_bytes)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024:
            return f'{size:.0f} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024
    return f'{size:.1f} TB'
# Data Portal

A single-page Django app that turns an uploaded dataset into an instant dashboard: column profiles, summary statistics, and interactive Plotly charts. Files are parsed and analyzed entirely in memory — nothing is written to disk or stored in a database.

```
.xlsx / .csv / .tsv / .parquet  →  pandas  →  Plotly
```

## Features

- **Drag-and-drop upload** (or click to browse) with a 10 MiB size limit.
- **Four input formats**: Excel workbooks, CSV, TSV, and Parquet.
- **Automatic type inference** — string columns are coerced to numbers or datetimes when every value parses cleanly.
- **Column profiles** — type, non-null/null counts, unique values, and min/mean/max where applicable.
- **Interactive charts**, auto-selected by column type:
  - Histograms for numeric columns (distribution)
  - Horizontal bar charts for categorical columns (top values)
  - Line charts for numeric series over datetime columns (trends)
- **Data preview** — the first 10 rows, rendered as a table.
- **Client-side chart export** — Plotly's modebar saves any chart as a 2× PNG with no backend work.
- **Layered validation** so bad uploads never produce a 500.

## Requirements

- Python ≥ 3.14
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

## Quick start

```bash
# Install dependencies into a managed virtualenv
uv sync

# Create the SQLite tables used by Django's built-in apps
uv run python manage.py migrate

# Run the development server
uv run python manage.py runserver
```

Open <http://127.0.0.1:8000/> and upload a file.

With plain pip instead of uv:

```bash
python -m venv .venv
source .venv/bin/activate
pip install "django>=6.1.2" openpyxl pandas plotly pyarrow
python manage.py migrate
python manage.py runserver
```

## Tests

```bash
uv run python manage.py test
```

The suite covers the full upload contract: the happy path for all four formats, BOM handling in CSV, empty/corrupt/oversized files, unsupported extensions, and the two validation layers described below.

## How validation works

Validation is split into two gates so the view layer stays thin and the service layer never raises for user input.

| Layer | Where | What it checks | Response |
| --- | --- | --- | --- |
| 1 — form gate | `core/forms.py` | Extension whitelist, non-empty payload, advisory content type, hard 10 MiB ceiling | `400` with a field error |
| 2 — service gate | `core/services.py` | Actual parsing: corrupt zip/Parquet, undecodable text, header-only files | `200` with an error banner |

Browsers guess MIME types poorly (Parquet has no registered MIME), so the extension whitelist and the parsers are the real format gate; the content-type check is deliberately permissive.

## Project layout

```
config/               Django project (settings, URLs, WSGI/ASGI)
core/
  forms.py            UploadForm + layered validation constants
  services.py         Format readers, normalization, profiling, chart building
  views.py            DashboardView (GET form, POST analyze)
  urls.py             Routes (the dashboard at /)
  tests.py            End-to-end upload tests
  templatetags/
    portal_extras.py  get_item filter for dynamic dict lookups in templates
templates/
  base.html           Layout, CDN includes (Tailwind, Alpine.js, Plotly)
  dashboard.html      Upload zone, error banner, results dashboard
manage.py
pyproject.toml
uv.lock
```

## Analysis pipeline

1. **Read** — dispatch on file extension to `openpyxl`, `pandas.read_csv`, or `pyarrow` via `read_dataframe()`.
2. **Clean** — drop all-empty columns; strip BOMs from text imports.
3. **Normalize** — attempt numeric then datetime coercion on object columns, keeping the original values if any row fails.
4. **Profile** — classify each column and compute summary statistics.
5. **Chart** — build Plotly figures matched to column types, capped at 10 charts total (4 per chart type, 15 bars, 3 line series).
6. **Preview** — first 10 rows, NaNs mapped to `None` for clean template rendering.

## Limitations

- Only the **first worksheet** of an `.xlsx` workbook is analyzed.
- Text imports are assumed UTF-8 (a BOM is tolerated).
- Charts are serialized server-side as HTML fragments, so the Plotly CDN script must load before the page body.
- Tailwind and Alpine are loaded from CDNs for development; bundle them for production.
- SQLite is the default database and no domain models exist yet — it is only needed for Django's built-in admin/auth/session tables.

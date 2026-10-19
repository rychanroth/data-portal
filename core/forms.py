"""Upload form with layered validation for multi-format data files.

Validation order is cheapest-first:
    1. Extension whitelist   (the real format gate)
    2. Non-empty payload
    3. Content-type sanity   (advisory — browsers guess MIMEs badly)
    4. Hard size ceiling
"""

from pathlib import Path

from django import forms

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024  # keep in sync with settings.FILE_UPLOAD_MAX_MEMORY_SIZE

ALLOWED_EXTENSIONS = frozenset({'.xlsx', '.csv', '.tsv', '.parquet'})

# Browsers derive content types from extensions, and Parquet has no registered
# MIME — so this list is deliberately permissive. The extension whitelist above
# and the parsers in services.py are the real gate.
ALLOWED_CONTENT_TYPES = frozenset({
    # .xlsx
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',          # some Windows browsers guess this
    'application/zip',                   # .xlsx is a zip container
    # .csv / .tsv
    'text/csv',
    'text/tab-separated-values',
    'text/plain',
    # .parquet and unknown-but-harmless fallbacks
    'application/octet-stream',
    'application/x-parquet',
    'application/vnd.apache.parquet',
    '',                                  # missing content type
})


class ExcelUploadForm(forms.Form):
    """Single-file upload. Class name kept for v1 view/test compatibility."""

    file = forms.FileField(label='Data file (.xlsx, .csv, .tsv, .parquet)')

    def clean_file(self):
        uploaded = self.cleaned_data['file']

        # 1. Extension whitelist — reject anything we have no parser for.
        suffix = Path(uploaded.name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            allowed = ', '.join(sorted(ALLOWED_EXTENSIONS))
            raise forms.ValidationError(
                f'Unsupported file type "{suffix or "(missing extension)"}". '
                f'Allowed formats: {allowed}.'
            )

        # 2. Must not be empty.
        if uploaded.size == 0:
            raise forms.ValidationError('The uploaded file is empty.')

        # 3. Advisory content-type check.
        content_type = (uploaded.content_type or '').split(';')[0].strip().lower()
        if content_type not in ALLOWED_CONTENT_TYPES:
            raise forms.ValidationError(
                f'Unexpected content type "{content_type or "unknown"}" '
                f'for "{uploaded.name}".'
            )

        # 4. Hard size ceiling (belt and braces for the settings cap).
        if uploaded.size > MAX_UPLOAD_SIZE_BYTES:
            megs = uploaded.size / (1024 * 1024)
            raise forms.ValidationError(
                f'File is too large ({megs:.1f} MiB); '
                f'the limit is {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MiB.'
            )

        return uploaded
"""End-to-end tests for the Data Portal's multi-format upload contract.

The suite mirrors the layered validation design:

    Layer 1 (form gate)      -> 400 + field error
    Layer 2 (service gate)   -> 200 + ``error`` banner in context
    Success                  -> 200 + profiles, charts, preview in context
"""

import io
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

import pandas as pd

from core.services import UnsupportedFormatError, read_dataframe

DASHBOARD_URL = reverse('core:dashboard')

SAMPLE_FRAME = pd.DataFrame({
    'product': ['alpha', 'beta', 'gamma', 'delta'] * 5,
    'units': range(20),
    'sold_at': pd.date_range('2026-01-01', periods=20, freq='h'),
})

MIME_BY_EXTENSION = {
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.csv': 'text/csv',
    '.tsv': 'text/tab-separated-values',
    '.parquet': 'application/octet-stream',
}


def make_payload(extension: str) -> bytes:
    """Serialize SAMPLE_FRAME to bytes in the requested format."""
    buffer = io.BytesIO()
    if extension == '.xlsx':
        SAMPLE_FRAME.to_excel(buffer, index=False, engine='openpyxl')
    elif extension == '.csv':
        buffer.write(SAMPLE_FRAME.to_csv(index=False).encode('utf-8'))
    elif extension == '.tsv':
        buffer.write(SAMPLE_FRAME.to_csv(index=False, sep='\t').encode('utf-8'))
    elif extension == '.parquet':
        SAMPLE_FRAME.to_parquet(buffer, index=False, engine='pyarrow')
    else:
        raise ValueError(f'unsupported fixture format: {extension}')
    return buffer.getvalue()


def make_upload(name: str, payload: bytes, mime: str = 'application/octet-stream'):
    return SimpleUploadedFile(name, payload, content_type=mime)


class DashboardPageTests(TestCase):
    """The landing page and the full happy path."""

    def test_dashboard_renders_dropzone(self):
        response = self.client.get(DASHBOARD_URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Drag &amp; drop your data file here')
        # The accept attribute must mirror the form's extension whitelist.
        self.assertContains(response, 'accept=".csv, .parquet, .tsv, .xlsx"')

    def test_valid_xlsx_upload_renders_full_dashboard(self):
        response = self.client.post(
            DASHBOARD_URL,
            {'file': make_upload('report.xlsx', make_payload('.xlsx'), MIME_BY_EXTENSION['.xlsx'])},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('error', response.context)
        self.assertContains(response, 'Distribution — units')
        self.assertContains(response, 'Top values — product')
        self.assertContains(response, 'Trend over sold_at')
        self.assertContains(response, 'Reset &amp; start over')


class MultiFormatIngestionTests(TestCase):
    """Every supported format flows through the same pipeline to a charted page."""

    def test_each_supported_format_renders_results(self):
        for extension in ('.xlsx', '.csv', '.tsv', '.parquet'):
            with self.subTest(extension=extension):
                response = self.client.post(
                    DASHBOARD_URL,
                    {'file': make_upload(f'data{extension}', make_payload(extension), MIME_BY_EXTENSION[extension])},
                )
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('error', response.context)
                self.assertTrue(response.context['charts'])
                self.assertEqual(response.context['row_count'], 20)
                self.assertContains(response, 'Column profile')

    def test_csv_bom_is_stripped_from_first_column(self):
        # Build the BOM from a *str* escape — bytes literals reject \u.
        csv_text = '\ufeff' + SAMPLE_FRAME.to_csv(index=False)
        payload = csv_text.encode('utf-8')
        response = self.client.post(DASHBOARD_URL, {'file': make_upload('bom.csv', payload)})
        self.assertEqual(response.status_code, 200)
        names = [profile['name'] for profile in response.context['profiles']]
        self.assertIn('product', names)


class FormGateTests(TestCase):
    """Layer 1: the form rejects bad uploads with a 400 before any parsing."""

    def test_unknown_extension_returns_400(self):
        response = self.client.post(DASHBOARD_URL, {'file': make_upload('data.txt', b'nope')})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Unsupported file type', status_code=400)

    def test_empty_file_returns_400(self):
        response = self.client.post(DASHBOARD_URL, {'file': make_upload('data.csv', b'')})
        self.assertEqual(response.status_code, 400)

    def test_oversized_file_returns_400(self):
        with mock.patch('core.forms.MAX_UPLOAD_SIZE_BYTES', 16):
            response = self.client.post(DASHBOARD_URL, {'file': make_upload('data.csv', b'x' * 32)})
        self.assertEqual(response.status_code, 400)


class ServiceGateTests(TestCase):
    """Layer 2: legal extension + unparseable content -> banner on a 200 page."""

    def test_corrupt_csv_renders_banner(self):
        response = self.client.post(
            DASHBOARD_URL, {'file': make_upload('broken.csv', b'\xff\xfe garbage \xff bytes')}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('error', response.context)

    def test_corrupt_parquet_renders_banner(self):
        response = self.client.post(
            DASHBOARD_URL, {'file': make_upload('broken.parquet', b'not parquet at all')}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('error', response.context)

    def test_header_only_file_renders_banner(self):
        response = self.client.post(
            DASHBOARD_URL, {'file': make_upload('empty.csv', b'col_a,col_b\n')}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('error', response.context)

    def test_read_dataframe_raises_for_unknown_extension(self):
        with self.assertRaises(UnsupportedFormatError):
            read_dataframe(make_upload('mystery.txt', b'zzz'))
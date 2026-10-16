import io

import pandas as pd
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def make_xlsx(**columns) -> bytes:
    """Build a single-sheet workbook in memory and return its bytes."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
        pd.DataFrame(columns).to_excel(writer, index=False)
    return buffer.getvalue()


class DashboardViewTests(TestCase):
    def setUp(self):
        self.url = reverse('core:dashboard')

    def test_get_renders_upload_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Upload a workbook')

    def test_valid_upload_renders_results(self):
        content = make_xlsx(region=['north', 'south'], revenue=[1.5, 2.5])
        upload = SimpleUploadedFile('report.xlsx', content, content_type=XLSX_MIME)
        response = self.client.post(self.url, {'file': upload})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['row_count'], 2)
        self.assertEqual(len(response.context['charts']), 2)
        self.assertContains(response, 'Column profile')

    def test_wrong_extension_rejected(self):
        upload = SimpleUploadedFile('report.csv', b'a,b\n1,2', content_type='text/csv')
        response = self.client.post(self.url, {'file': upload})
        self.assertEqual(response.status_code, 400)

    def test_empty_file_rejected(self):
        upload = SimpleUploadedFile('empty.xlsx', b'', content_type=XLSX_MIME)
        response = self.client.post(self.url, {'file': upload})
        self.assertEqual(response.status_code, 400)

    def test_corrupt_workbook_shows_error_banner(self):
        upload = SimpleUploadedFile(
            'broken.xlsx', b'not a zip file', content_type='application/octet-stream'
        )
        response = self.client.post(self.url, {'file': upload})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Could not read the file')

    def test_header_only_sheet_shows_error_banner(self):
        content = make_xlsx(name=[], value=[])
        upload = SimpleUploadedFile('hollow.xlsx', content, content_type=XLSX_MIME)
        response = self.client.post(self.url, {'file': upload})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'contains no data')
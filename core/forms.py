from django import forms

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

# Browsers report .xlsx content types inconsistently; accept common variants.
ALLOWED_CONTENT_TYPES = frozenset({
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',
    'application/octet-stream',
})


class ExcelUploadForm(forms.Form):
    """Handles a single .xlsx upload with layered validation."""

    file = forms.FileField(label='Excel workbook')

    def clean_file(self):
        """Validate extension, content type, and size of the upload."""
        file = self.cleaned_data['file']

        if not file.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('Only .xlsx files are supported.')

        if file.size == 0:
            raise forms.ValidationError('The uploaded file is empty.')

        if file.content_type not in ALLOWED_CONTENT_TYPES:
            raise forms.ValidationError(
                'The uploaded file is not a valid Excel workbook.'
            )

        if file.size > MAX_UPLOAD_SIZE_BYTES:
            raise forms.ValidationError('File exceeds the 10 MB upload limit.')

        return file
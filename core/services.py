"""Data processing layer for uploaded workbooks.

Now placeholder: returns upload metadata only.
Soon to be replaced with Pandas analysis and Plotly chart generation.
"""

from django.core.files.uploadedfile import UploadedFile


def process_workbook(uploaded_file: UploadedFile) -> dict:
    """Process an uploaded .xlsx file entirely in memory.

    Args:
        uploaded_file: The validated upload from the request.

    Returns:
        Context dict for the dashboard template.
    """
    return {
        'filename': uploaded_file.name,
        'size_bytes': uploaded_file.size,
    }
"""Dashboard views: render the upload form and analyze submitted files."""

from django.shortcuts import render
from django.views import View

from core.forms import ALLOWED_EXTENSIONS, ExcelUploadForm
from core.services import process_workbook


class DashboardView(View):
    """Single-page dashboard: GET renders the form, POST analyzes a file."""

    template_name = 'dashboard.html'

    def get(self, request):
        return self._render(request, ExcelUploadForm())

    def post(self, request):
        form = ExcelUploadForm(request.POST, request.FILES)
        if not form.is_valid():
            # Layer 1 rejections (extension, emptiness, size) are client
            # errors: field messages re-render with a 400 status.
            return self._render(request, form, status=400)

        result = process_workbook(form.cleaned_data['file'])
        # Layer 2 rejections (unparseable content) come back as a banner on
        # a normal 200 page — the server worked, the file was just bad.
        return self._render(request, ExcelUploadForm(), result=result)

    def _render(self, request, form, result=None, status=200):
        context = {
            'form': form,
            'accepted_extensions': ', '.join(sorted(ALLOWED_EXTENSIONS)),
            **(result or {}),
        }
        return render(request, self.template_name, context, status=status)

from django.shortcuts import render
from django.views import View

from core.forms import ExcelUploadForm
from core.services import process_workbook


class DashboardView(View):
    """Renders the upload form and displays results for a processed workbook."""

    template_name = 'dashboard.html'

    def get(self, request):
        """Show the empty upload form."""
        return self._render_dashboard(request, form=ExcelUploadForm())

    def post(self, request):
        """Validate the upload, process it in memory, and show results."""
        form = ExcelUploadForm(request.POST, request.FILES)

        if not form.is_valid():
            return self._render_dashboard(request, form=form, status=400)

        context = process_workbook(form.cleaned_data['file'])
        context['form'] = ExcelUploadForm()
        return render(request, self.template_name, context)

    def _render_dashboard(self, request, form, status=200):
        return render(request, self.template_name, {'form': form}, status=status)
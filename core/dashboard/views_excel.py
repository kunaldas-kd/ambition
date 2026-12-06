"""Admin Dashboard views for downloading website-provided Excel templates and importing bulk Excel data."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods

from core.excel_io import EXCEL_MODULES, build_excel_template, import_excel_for_module
from core.permissions import user_has_role


def _get_authorized_spec(request, module: str):
    if module not in EXCEL_MODULES:
        raise Http404("Unknown Excel import module.")
    spec = EXCEL_MODULES[module]
    if not user_has_role(request.user, set(spec.allowed_roles)):
        raise PermissionDenied("You do not have permission to import or download Excel data for this module.")
    return spec


@login_required
@require_http_methods(["GET"])
def download_excel_template_view(request, module: str):
    """Download the official AMBITION .xlsx template for bulk data upload."""
    spec = _get_authorized_spec(request, module)
    xlsx_bytes = build_excel_template(module)
    response = HttpResponse(
        xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="ambition_{spec.key}_template.xlsx"'
    return response


@login_required
@require_http_methods(["POST"])
def import_excel_view(request, module: str):
    """Upload a filled .xlsx file matching the website's template and save records to the database."""
    spec = _get_authorized_spec(request, module)
    uploaded = request.FILES.get("excel_file")
    if not uploaded:
        messages.error(request, "Please select an .xlsx Excel file before uploading.")
        return redirect(spec.redirect_url_name)

    res = import_excel_for_module(module, uploaded, request.user)
    if not res["ok"]:
        messages.error(request, res["error"])
        return redirect(spec.redirect_url_name)

    if res["created"] or res["updated"]:
        messages.success(
            request,
            f"Excel import for {spec.title} completed: {res['created']} created, {res['updated']} updated.",
        )
    else:
        messages.warning(request, f"No records were imported for {spec.title}.")

    if res["errors"]:
        preview = "; ".join(res["errors"][:4])
        extra = f" (+{len(res['errors']) - 4} more)" if len(res["errors"]) > 4 else ""
        messages.warning(request, f"Skipped {len(res['errors'])} row(s): {preview}{extra}")

    return redirect(spec.redirect_url_name)

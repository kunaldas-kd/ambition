"""Shared validators for AMBITION (mobile numbers, file uploads, and text cleaning)."""
import os
import re

from django.conf import settings
from django.core.exceptions import ValidationError

INDIAN_MOBILE_REGEX = re.compile(r"^(?:\+?91[\s-]?)?([6-9]\d{9})$")

ALLOWED_DOCUMENT_EXTENSIONS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".txt"}
ALLOWED_PDF_EXTENSIONS = {".pdf"}
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_FAVICON_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".ico"}


def normalize_indian_mobile(value: str) -> str:
    """Validate and normalize an Indian 10-digit mobile number."""
    cleaned = re.sub(r"[\s\-()]", "", (value or "").strip())
    match = INDIAN_MOBILE_REGEX.match(cleaned)
    if not match:
        raise ValidationError(
            "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8, or 9 (optional +91)."
        )
    return match.group(1)


def validate_document_file(file_obj):
    """Validate document extension and maximum size."""
    ext = os.path.splitext(file_obj.name)[1].lower()
    if ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file type '{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))}."
        )
    max_bytes = getattr(settings, "MAX_MATERIAL_UPLOAD_MB", 10) * 1024 * 1024
    if file_obj.size > max_bytes:
        raise ValidationError(f"File size must not exceed {getattr(settings, 'MAX_MATERIAL_UPLOAD_MB', 10)} MB.")


def validate_pdf_file(file_obj):
    """Validate PDF extension and maximum size."""
    ext = os.path.splitext(file_obj.name)[1].lower()
    if ext not in ALLOWED_PDF_EXTENSIONS:
        raise ValidationError("Only PDF files (.pdf) are allowed.")
    max_bytes = getattr(settings, "MAX_MATERIAL_UPLOAD_MB", 10) * 1024 * 1024
    if file_obj.size > max_bytes:
        raise ValidationError(f"PDF size must not exceed {getattr(settings, 'MAX_MATERIAL_UPLOAD_MB', 10)} MB.")


def validate_image_file(file_obj):
    """Validate image extension and maximum size (5 MB)."""
    ext = os.path.splitext(file_obj.name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(
            f"Unsupported image type '{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
        )
    if file_obj.size > 5 * 1024 * 1024:
        raise ValidationError("Image size must not exceed 5 MB.")


def validate_favicon_file(file_obj):
    """Validate browser favicon extension (.ico, .png, .jpg, .webp) and size (2 MB)."""
    ext = os.path.splitext(file_obj.name)[1].lower()
    if ext not in ALLOWED_FAVICON_EXTENSIONS:
        raise ValidationError(
            f"Unsupported favicon type '{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_FAVICON_EXTENSIONS))}."
        )
    if file_obj.size > 2 * 1024 * 1024:
        raise ValidationError("Favicon size must not exceed 2 MB.")


def parse_int_id(value) -> int | None:
    """Safely parse a positive integer ID from request params; return None if invalid."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw or not raw.isdigit():
        return None
    val = int(raw)
    return val if val > 0 else None


def sanitize_csv_cell(value):
    """Neutralize spreadsheet formula-injection prefixes in CSV exports."""
    if value is None:
        return ""
    s = str(value)
    if s and s[0] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + s
    return s

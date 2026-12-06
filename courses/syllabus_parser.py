"""Automatic syllabus PDF text extraction delegating structuring to the dedicated Syllabus AI system."""
import re

from django.db import transaction
from pypdf import PdfReader

from .models import Subject, SyllabusChapter, SyllabusTopic, SyllabusVersion
from .syllabus_ai import structure_syllabus_lines

PAGE_NOISE_RE = re.compile(r"^(?:page\s+\d+(?:\s+of\s+\d+)?|\d+)$", re.IGNORECASE)


def extract_pdf_lines(pdf_source) -> tuple[list[str], int]:
    """Extract clean non-empty text lines from a PDF file path or file-like object."""
    reader = PdfReader(pdf_source)
    pages_count = len(reader.pages)
    lines: list[str] = []
    for page in reader.pages:
        raw = page.extract_text() or ""
        for line in raw.splitlines():
            cleaned = re.sub(r"\s+", " ", line).strip()
            if not cleaned or PAGE_NOISE_RE.match(cleaned):
                continue
            lines.append(cleaned)
    return lines, pages_count


def organize_syllabus_from_pdf(
    syllabus_version: SyllabusVersion,
    pdf_source=None,
    replace_existing: bool = True,
) -> dict:
    """
    Extract text from a SyllabusVersion's PDF, standardize it via the Syllabus AI system,
    and persist organized Subjects, Chapters, and Topics.
    """
    target_source = pdf_source
    if target_source is None:
        if not syllabus_version.syllabus_pdf:
            return {
                "ok": False,
                "pages_parsed": 0,
                "subjects_count": 0,
                "chapters_count": 0,
                "topics_count": 0,
                "engine_used": "",
                "warning": "No syllabus PDF is attached to this version.",
            }
        target_source = syllabus_version.syllabus_pdf.path

    try:
        if hasattr(target_source, "seek"):
            target_source.seek(0)
        lines, pages_count = extract_pdf_lines(target_source)
    except Exception as exc:
        return {
            "ok": False,
            "pages_parsed": 0,
            "subjects_count": 0,
            "chapters_count": 0,
            "topics_count": 0,
            "engine_used": "",
            "warning": f"Could not read PDF text: {exc}",
        }

    if not lines:
        return {
            "ok": False,
            "pages_parsed": pages_count,
            "subjects_count": 0,
            "chapters_count": 0,
            "topics_count": 0,
            "engine_used": "",
            "warning": "Uploaded PDF contains no extractable text (it may be a scanned image PDF). The PDF was saved for download.",
        }

    parsed_subjects, engine_used = structure_syllabus_lines(lines)
    if not parsed_subjects:
        return {
            "ok": False,
            "pages_parsed": pages_count,
            "subjects_count": 0,
            "chapters_count": 0,
            "topics_count": 0,
            "engine_used": engine_used,
            "warning": "Could not detect structured syllabus topics in the PDF.",
        }

    subjects_created = 0
    chapters_created = 0
    topics_created = 0

    with transaction.atomic():
        if replace_existing:
            syllabus_version.chapters.all().delete()

        existing_subject_count = syllabus_version.course.subjects.count()
        for s_idx, p_subj in enumerate(parsed_subjects, start=1):
            subj_obj = syllabus_version.course.subjects.filter(name__iexact=p_subj.name).first()
            if not subj_obj:
                subj_obj = Subject.objects.create(
                    course=syllabus_version.course,
                    name=p_subj.name[:150],
                    display_order=existing_subject_count + s_idx,
                )
                subjects_created += 1

            for c_idx, p_chap in enumerate(p_subj.chapters, start=1):
                chap_obj = SyllabusChapter.objects.create(
                    syllabus_version=syllabus_version,
                    subject=subj_obj,
                    chapter_number=c_idx,
                    title=p_chap.title[:200],
                    description=p_chap.description,
                )
                chapters_created += 1

                for t_idx, p_topic in enumerate(p_chap.topics, start=1):
                    SyllabusTopic.objects.create(
                        chapter=chap_obj,
                        title=p_topic.title[:220],
                        description=p_topic.description,
                        learning_objectives=p_topic.learning_objectives,
                        estimated_hours=p_topic.estimated_hours,
                        display_order=t_idx,
                    )
                    topics_created += 1

    return {
        "ok": True,
        "pages_parsed": pages_count,
        "subjects_count": len(parsed_subjects),
        "subjects_created": subjects_created,
        "chapters_count": chapters_created,
        "topics_count": topics_created,
        "engine_used": engine_used,
        "warning": "",
    }

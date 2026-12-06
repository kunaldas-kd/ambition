"""
Dedicated Small AI System for Syllabus Extraction, Standardization & Visualization.

Scope: Used EXCLUSIVELY for converting raw syllabus PDF text into a standardized,
student-friendly Subject -> Chapter -> Topic structure and visualization metrics.
Uses Gemini API JSON mode when SYLLABUS_AI_API_KEY is configured, and falls back
to the built-in Local Syllabus NLP Engine automatically when offline or unconfigured.
"""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import json
import logging
import re
from urllib import error as urllib_error
from urllib import request as urllib_request

from django.conf import settings

logger = logging.getLogger(__name__)

ABBREVIATION_MAP = {
    "qa": "Quantitative Aptitude",
    "quant": "Quantitative Aptitude",
    "maths": "Mathematics & Quantitative Aptitude",
    "gi": "General Intelligence & Reasoning",
    "reasoning": "General Intelligence & Reasoning",
    "ga": "General Awareness",
    "gk": "General Knowledge & Awareness",
    "gs": "General Science & Studies",
    "di": "Data Interpretation",
    "ca": "Current Affairs",
    "eng": "English Comprehension",
    "wb gk": "West Bengal General Knowledge",
    "wbgk": "West Bengal General Knowledge",
}

SUBJECT_PREFIX_RE = re.compile(
    r"^(?:subject|paper|section|part|module)\s*(?:[ivxlcdm]+|\d+|[a-z])?\s*[:\-–]\s*(.+)$",
    re.IGNORECASE,
)
CHAPTER_PREFIX_RE = re.compile(
    r"^(?:chapter|ch\.?|unit|lesson)\s*(\d+|[ivxlcdm]+)?\s*[:\-–.]?\s*(.+)$",
    re.IGNORECASE,
)
NUMBERED_CHAPTER_RE = re.compile(r"^(\d{1,2})\s*[.)]\s+([A-Za-z][^\n]{2,140})$")
SUBNUMBERED_TOPIC_RE = re.compile(r"^(?:\d+\.\d+|[a-zA-Z]\)|\([a-zA-Z0-9]+\)|[•\-\*▪◦‣])\s*(.+)$")
TOPICS_LIST_RE = re.compile(r"^topics?\s*[:\-–]\s*(.+)$", re.IGNORECASE)
OBJECTIVE_RE = re.compile(r"^(?:learning\s+)?objectives?\s*[:\-–]\s*(.+)$", re.IGNORECASE)
HOURS_RE = re.compile(r"[\(\[]\s*(\d+(?:\.\d+)?)\s*(?:hrs?|hours?)\s*[\)\]]", re.IGNORECASE)
MARKS_NOISE_RE = re.compile(r"[\(\[]\s*\d+\s*marks?\s*[\)\]]", re.IGNORECASE)


@dataclass
class ParsedTopic:
    title: str
    description: str = ""
    learning_objectives: str = ""
    estimated_hours: Decimal | None = None


@dataclass
class ParsedChapter:
    title: str
    description: str = ""
    topics: list[ParsedTopic] = field(default_factory=list)


@dataclass
class ParsedSubject:
    name: str
    chapters: list[ParsedChapter] = field(default_factory=list)


def normalize_subject_name(raw_name: str) -> str:
    cleaned = MARKS_NOISE_RE.sub("", raw_name).strip(" :-–|")
    key = cleaned.lower()
    if key in ABBREVIATION_MAP:
        return ABBREVIATION_MAP[key]
    return cleaned[:145]


def _extract_hours(text: str) -> tuple[str, Decimal | None]:
    cleaned = MARKS_NOISE_RE.sub("", text).strip()
    match = HOURS_RE.search(cleaned)
    if not match:
        return cleaned.strip(), None
    try:
        hours_val = Decimal(match.group(1))
    except InvalidOperation:
        hours_val = None
    stripped = (cleaned[: match.start()] + cleaned[match.end() :]).strip(" -–:,")
    return stripped, hours_val


def _is_all_caps_heading(line: str) -> bool:
    letters = [ch for ch in line if ch.isalpha()]
    if len(letters) < 4 or len(line) > 80:
        return False
    if any(p in line for p in (".", ",", ";")) and not line.endswith(":"):
        return False
    return (sum(1 for ch in letters if ch.isupper()) / len(letters)) >= 0.85


def _enrich_topic_for_student(topic: ParsedTopic, chapter_title: str, subject_name: str) -> ParsedTopic:
    """Ensure every extracted topic has student-friendly clarity, objective, and study hours."""
    if not topic.description:
        topic.description = f"Key concepts, shortcuts, and exam-pattern questions for {topic.title} ({chapter_title})."
    if not topic.learning_objectives:
        topic.learning_objectives = f"Understand fundamentals of {topic.title} and solve timed {subject_name} MCQs accurately."
    if topic.estimated_hours is None:
        word_count = len(topic.title.split())
        topic.estimated_hours = Decimal("3.0") if word_count >= 4 else Decimal("2.0")
    return topic


def _parse_with_local_nlp(lines: list[str]) -> list[ParsedSubject]:
    """Local NLP heuristic engine converting raw syllabus lines into standardized hierarchy."""
    # Rejoin hyphenated line breaks across raw lines
    merged_lines: list[str] = []
    for line in lines:
        if merged_lines and merged_lines[-1].endswith("-") and not merged_lines[-1].endswith(" -"):
            merged_lines[-1] = merged_lines[-1][:-1] + line.lstrip()
        else:
            merged_lines.append(line)

    subjects: list[ParsedSubject] = []
    current_subject: ParsedSubject | None = None
    current_chapter: ParsedChapter | None = None
    last_topic: ParsedTopic | None = None

    def ensure_subject(default_name: str = "Core Syllabus") -> ParsedSubject:
        nonlocal current_subject, current_chapter, last_topic
        if current_subject is None:
            current_subject = ParsedSubject(name=default_name)
            subjects.append(current_subject)
            current_chapter = None
            last_topic = None
        return current_subject

    def ensure_chapter(default_title: str = "Core Concepts & Practice") -> ParsedChapter:
        nonlocal current_chapter, last_topic
        subj = ensure_subject()
        if current_chapter is None:
            current_chapter = ParsedChapter(title=default_title)
            subj.chapters.append(current_chapter)
            last_topic = None
        return current_chapter

    for line in merged_lines:
        if not subjects and re.match(r"^(?:ambition|course\s+syllabus|syllabus\s+document)\b", line, re.IGNORECASE):
            continue

        subj_match = SUBJECT_PREFIX_RE.match(line)
        if subj_match:
            subj_name = normalize_subject_name(subj_match.group(1))
            if subj_name:
                current_subject = next((s for s in subjects if s.name.lower() == subj_name.lower()), None)
                if current_subject is None:
                    current_subject = ParsedSubject(name=subj_name)
                    subjects.append(current_subject)
                current_chapter = None
                last_topic = None
                continue

        if _is_all_caps_heading(line) and not line.lower().startswith(("chapter", "unit")):
            subj_name = normalize_subject_name(line.rstrip(":").title())
            current_subject = next((s for s in subjects if s.name.lower() == subj_name.lower()), None)
            if current_subject is None:
                current_subject = ParsedSubject(name=subj_name)
                subjects.append(current_subject)
            current_chapter = None
            last_topic = None
            continue

        obj_match = OBJECTIVE_RE.match(line)
        if obj_match:
            obj_text = obj_match.group(1).strip()
            if last_topic:
                last_topic.learning_objectives = obj_text
            elif current_chapter:
                current_chapter.description = obj_text
            continue

        chap_match = CHAPTER_PREFIX_RE.match(line)
        if chap_match:
            chap_title = MARKS_NOISE_RE.sub("", chap_match.group(2)).strip(" :-–")[:195]
            if chap_title:
                subj = ensure_subject()
                current_chapter = ParsedChapter(
                    title=chap_title,
                    description=f"Structured learning unit covering {chap_title}.",
                )
                subj.chapters.append(current_chapter)
                last_topic = None
                continue

        num_chap = NUMBERED_CHAPTER_RE.match(line)
        if num_chap and "," not in line:
            chap_title, _ = _extract_hours(num_chap.group(2).strip())
            subj = ensure_subject()
            current_chapter = ParsedChapter(
                title=chap_title[:195],
                description=f"Structured learning unit covering {chap_title}.",
            )
            subj.chapters.append(current_chapter)
            last_topic = None
            continue

        topics_list_match = TOPICS_LIST_RE.match(line)
        if topics_list_match:
            chap = ensure_chapter()
            parts = [p.strip() for p in re.split(r"[;,]", topics_list_match.group(1)) if p.strip()]
            for part in parts:
                clean_title, hrs = _extract_hours(part)
                if clean_title:
                    t = ParsedTopic(title=clean_title[:215], estimated_hours=hrs)
                    chap.topics.append(t)
                    last_topic = t
            continue

        sub_match = SUBNUMBERED_TOPIC_RE.match(line)
        if sub_match:
            chap = ensure_chapter()
            clean_title, hrs = _extract_hours(sub_match.group(1).strip())
            if clean_title:
                if ":" in clean_title and len(clean_title.split(":", 1)[0]) <= 60:
                    t_title, t_desc = clean_title.split(":", 1)
                    t = ParsedTopic(title=t_title.strip()[:215], description=t_desc.strip(), estimated_hours=hrs)
                else:
                    t = ParsedTopic(title=clean_title[:215], estimated_hours=hrs)
                chap.topics.append(t)
                last_topic = t
            continue

        if line.endswith(":") and len(line) <= 120:
            subj = ensure_subject()
            ctitle = line.rstrip(":").strip()[:195]
            current_chapter = ParsedChapter(title=ctitle, description=f"Structured learning unit covering {ctitle}.")
            subj.chapters.append(current_chapter)
            last_topic = None
            continue

        chap = ensure_chapter()
        if ";" in line or (line.count(",") >= 2 and len(line) <= 240):
            parts = [p.strip() for p in re.split(r"[;,]", line) if p.strip()]
            for part in parts:
                clean_title, hrs = _extract_hours(part)
                if clean_title:
                    t = ParsedTopic(title=clean_title[:215], estimated_hours=hrs)
                    chap.topics.append(t)
                    last_topic = t
        else:
            clean_title, hrs = _extract_hours(line)
            if clean_title:
                t = ParsedTopic(title=clean_title[:215], estimated_hours=hrs)
                chap.topics.append(t)
                last_topic = t

    standardized: list[ParsedSubject] = []
    for subj in subjects:
        chapters_out = []
        for ch in subj.chapters:
            if not ch.topics and ch.title:
                ch.topics.append(ParsedTopic(title=ch.title[:215]))
            ch.topics = [_enrich_topic_for_student(t, ch.title, subj.name) for t in ch.topics]
            if ch.topics:
                chapters_out.append(ch)
        if chapters_out:
            subj.chapters = chapters_out
            standardized.append(subj)

    return standardized


def _parse_with_gemini_api(lines: list[str], api_key: str, model_name: str) -> list[ParsedSubject] | None:
    """
    Call Gemini API in JSON mode strictly for syllabus extraction & student-friendly standardization.
    Returns None on any failure so the local NLP engine can take over transparently.
    """
    raw_text = "\n".join(lines)[:24000]
    prompt = (
        "You are an educational syllabus structurer for competitive government exam students.\n"
        "Convert the following syllabus text into clean JSON ONLY with this exact schema:\n"
        '{"subjects":[{"name":"Subject Name","chapters":[{"title":"Chapter Title","description":"1-line student summary",'
        '"topics":[{"title":"Topic Title","description":"Clear student-friendly explanation",'
        '"learning_objectives":"Measurable study goal","estimated_hours":2.5}]}]}]}\n'
        "Rules: Keep factual exam topics faithful to the source text; make titles clear and standardized; "
        "do not add unrelated commentary.\n\n"
        f"SYLLABUS TEXT:\n{raw_text}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
    ).encode("utf-8")
    req = urllib_request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")

    try:
        with urllib_request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        text_out = body["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(text_out)
        subjects: list[ParsedSubject] = []
        for s_item in data.get("subjects") or []:
            s_name = normalize_subject_name(str(s_item.get("name") or "General Syllabus"))
            chapters: list[ParsedChapter] = []
            for c_item in s_item.get("chapters") or []:
                c_title = str(c_item.get("title") or "Core Chapter").strip()[:195]
                c_desc = str(c_item.get("description") or "").strip()
                topics: list[ParsedTopic] = []
                for t_item in c_item.get("topics") or []:
                    t_title = str(t_item.get("title") or "").strip()[:215]
                    if not t_title:
                        continue
                    hrs = None
                    if t_item.get("estimated_hours") is not None:
                        try:
                            hrs = Decimal(str(t_item["estimated_hours"]))
                        except InvalidOperation:
                            hrs = None
                    t_obj = ParsedTopic(
                        title=t_title,
                        description=str(t_item.get("description") or "").strip(),
                        learning_objectives=str(t_item.get("learning_objectives") or "").strip(),
                        estimated_hours=hrs,
                    )
                    topics.append(_enrich_topic_for_student(t_obj, c_title, s_name))
                if topics:
                    chapters.append(ParsedChapter(title=c_title, description=c_desc, topics=topics))
            if chapters:
                subjects.append(ParsedSubject(name=s_name, chapters=chapters))
        return subjects or None
    except (urllib_error.URLError, KeyError, IndexError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("External Syllabus AI fallback triggered: %s", exc)
        return None


def structure_syllabus_lines(lines: list[str]) -> tuple[list[ParsedSubject], str]:
    """
    Standardize raw syllabus lines into Subject -> Chapter -> Topic using the dedicated Syllabus AI system.
    Returns (parsed_subjects, engine_label).
    """
    ai_enabled = getattr(settings, "SYLLABUS_AI_ENABLED", True)
    api_key = getattr(settings, "SYLLABUS_AI_API_KEY", "").strip()
    model_name = getattr(settings, "SYLLABUS_AI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    if ai_enabled and api_key:
        ai_subjects = _parse_with_gemini_api(lines, api_key=api_key, model_name=model_name)
        if ai_subjects:
            return ai_subjects, f"Syllabus AI ({model_name})"

    return _parse_with_local_nlp(lines), "Built-in Syllabus NLP Engine"


def build_syllabus_visualization(grouped_subjects: list, completed_topic_ids: set[int] | None = None) -> dict:
    """Build Chart.js and visual roadmap summary metrics for a syllabus."""
    completed_set = completed_topic_ids or set()
    subject_labels: list[str] = []
    subject_topic_counts: list[int] = []
    subject_hours: list[float] = []
    subject_completed_counts: list[int] = []

    total_chapters = 0
    total_topics = 0
    total_hours = Decimal("0.0")
    completed_topics = 0

    for subject, chapters in grouped_subjects:
        s_topics = 0
        s_hours = Decimal("0.0")
        s_completed = 0
        total_chapters += len(chapters)
        for chapter in chapters:
            topics = list(chapter.topics.all())
            s_topics += len(topics)
            for t in topics:
                if t.estimated_hours:
                    s_hours += t.estimated_hours
                if t.id in completed_set:
                    s_completed += 1
        total_topics += s_topics
        total_hours += s_hours
        completed_topics += s_completed

        subject_labels.append(subject.name)
        subject_topic_counts.append(s_topics)
        subject_hours.append(float(s_hours))
        subject_completed_counts.append(s_completed)

    completion_percent = round((completed_topics / total_topics) * 100, 1) if total_topics else 0.0

    return {
        "total_subjects": len(grouped_subjects),
        "total_chapters": total_chapters,
        "total_topics": total_topics,
        "total_hours": float(total_hours),
        "completed_topics": completed_topics,
        "completion_percent": completion_percent,
        "subject_labels": subject_labels,
        "subject_topic_counts": subject_topic_counts,
        "subject_hours": subject_hours,
        "subject_completed_counts": subject_completed_counts,
    }

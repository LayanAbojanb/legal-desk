"""Checks the model's answer against the evidence it was given, before anyone sees it."""
import json
import re
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError

from backend.indexer import CaseChunk
from backend.prompt import NOT_FOUND, meeting_display
from backend.retrieval import Evidence
from backend.schemas import (CaseDocSource, MeetingToolSource, NoMeeting, PublicSource,
                             ScheduledMeeting, Source)

MARKER = re.compile(r"\[\s*((?:C\d+|M)(?:\s*[,;]\s*(?:C\d+|M))*)\s*\]")
NUMBER = re.compile(r"\d+")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{2,4}")
TIME = re.compile(r"(?<!\d)\d{1,2}:\d{2}(?!\d)")
HEBREW = re.compile(r"[א-ת]")


class InvalidAnswer(Exception):
    """The answer is not supported by the evidence. The message is sent back to the model once."""


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    found: StrictBool
    answer: str


@dataclass(frozen=True)
class CheckedAnswer:
    answer: str
    found: bool
    sources: list[Source]


def parse_model_output(raw: str) -> ModelAnswer:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        return ModelAnswer.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as error:
        raise InvalidAnswer("הפלט אינו JSON תקין עם השדות found ו-answer") from error


def _source(chunk) -> Source:
    if isinstance(chunk, CaseChunk):
        return CaseDocSource(doc=chunk.doc, section=chunk.section, page=chunk.page)
    return PublicSource(name=chunk.name, publisher=chunk.publisher, url=chunk.url, section=chunk.section)


def _citation(chunk) -> str:
    if isinstance(chunk, CaseChunk):
        return f"({chunk.doc}, סעיף {chunk.section}, עמוד {chunk.page})"
    return f"[{chunk.name}, קטע: {chunk.section}, {chunk.url} ]"


def _numbers(evidence: list[Evidence]) -> set[str]:
    return {n for e in evidence for n in NUMBER.findall(f"{e.chunk.title} {e.chunk.text}")}


def _check_numbers(text: str, evidence: list[Evidence], cited: set[str],
                   meeting: ScheduledMeeting | NoMeeting | None, case_id: str) -> None:
    used = set(NUMBER.findall(text))
    allowed = _numbers(evidence) | set(NUMBER.findall(case_id))
    for e in evidence:
        labels = [e.chunk.section, getattr(e.chunk, "doc", None) or getattr(e.chunk, "name", ""),
                  str(getattr(e.chunk, "page", "")), str(getattr(e.chunk, "version", ""))]
        allowed |= set(NUMBER.findall(" ".join(labels)))
    if isinstance(meeting, ScheduledMeeting):
        allowed |= set(NUMBER.findall(f"{meeting_display(meeting)} {meeting.start}"))
    if unknown := used - allowed:
        raise InvalidAnswer(f"מספרים שאינם מופיעים בראיות: {', '.join(sorted(unknown))}")

    # A term that appears only in an outdated chunk may not be presented as the binding one
    current = _numbers([e for e in evidence if e.status in ("binding", "public")])
    for e in evidence:
        if e.status not in ("superseded", "unsigned_draft"):
            continue
        if e.chunk.key not in cited and not (used & (_numbers([e]) - current)):
            continue
        if e.governed_by and e.governed_by.key not in cited:
            raise InvalidAnswer("הוזכר קטע שאינו תקף בלי לצטט את הקטע החתום שגובר עליו")
        if e.status == "unsigned_draft" and not re.search(r"טיוט|לא חתו|לא נחתמ", text):
            raise InvalidAnswer("הוזכרה טיוטה לא חתומה בלי לציין שהיא טיוטה שאינה תקפה")


def _check_meeting(text: str, cites_meeting: bool, evidence: list[Evidence],
                   meeting: ScheduledMeeting | NoMeeting | None, asked: bool) -> None:
    if cites_meeting and meeting is None:
        raise InvalidAnswer("צוטט [M] אף שאין נתוני פגישה")
    if asked and meeting is not None and not cites_meeting:
        raise InvalidAnswer("נשאלה שאלה על הפגישה, ולא ניתנה תשובה עם הסימון [M]")

    evidence_text = " ".join(e.chunk.text for e in evidence)
    dates = [d for d in DATE.findall(text) if d not in evidence_text]
    times = [t for t in TIME.findall(text) if t not in evidence_text]
    if isinstance(meeting, ScheduledMeeting):
        display = meeting_display(meeting)
        date, time = DATE.search(display).group(), TIME.search(display).group()
        if any(d not in (date, meeting.start[:10]) for d in dates) or any(t != time for t in times):
            raise InvalidAnswer("מועד הפגישה בתשובה שונה מתוצאת הכלי")
        if cites_meeting and (date not in text or time not in text):
            raise InvalidAnswer(f"יש לכתוב את מועד הפגישה כלשונו: {display}")
        if (dates or times) and not cites_meeting:
            raise InvalidAnswer("מועד הפגישה הוזכר בלי הסימון [M]")
    else:
        if dates or times:
            raise InvalidAnswer("הוזכר מועד שאינו מופיע בראיות")
        if cites_meeting and not re.search(r"אין[^.\n]{0,40}פגיש", text):
            raise InvalidAnswer('יש לכתוב במפורש "אין פגישה מתוכננת"')


def check_answer(raw: str, scope: str, case_id: str, evidence: list[Evidence],
                 meeting: ScheduledMeeting | NoMeeting | None, meeting_asked: bool) -> CheckedAnswer:
    output = parse_model_output(raw)
    if not output.found:
        if meeting_asked and meeting is not None:
            raise InvalidAnswer("יש תשובה לשאלה על הפגישה, לכן found חייב להיות true")
        return CheckedAnswer(NOT_FOUND[scope], False, [])

    by_marker = {f"C{i}": e.chunk for i, e in enumerate(evidence, 1)}
    markers = list(dict.fromkeys(
        m for group in MARKER.findall(output.answer) for m in re.findall(r"C\d+|M", group)))
    if not markers:
        raise InvalidAnswer("אין בתשובה סימון מקור")
    if unknown := [m for m in markers if m != "M" and m not in by_marker]:
        raise InvalidAnswer(f"סימוני מקור שלא סופקו: {', '.join(unknown)}")

    text = MARKER.sub(" ", output.answer)
    if not HEBREW.search(text):
        raise InvalidAnswer("התשובה חייבת להיות בעברית")
    if re.search(r"\[\s*[CM]\d*\b", text):
        raise InvalidAnswer("סימון מקור בפורמט לא תקין")
    if re.search(r"https?://", text):
        raise InvalidAnswer("אין לכתוב קישורים; המערכת מוסיפה אותם לפי הסימון")
    cited = {by_marker[m].key for m in markers if m != "M"}
    _check_numbers(text, evidence, cited, meeting, case_id)
    _check_meeting(text, "M" in markers, evidence, meeting, meeting_asked)

    def render(match: re.Match) -> str:
        return " ".join("(כלי MCP: get_next_meeting)" if m == "M" else _citation(by_marker[m])
                        for m in re.findall(r"C\d+|M", match.group(1)))

    sources = [MeetingToolSource() if m == "M" else _source(by_marker[m]) for m in markers]
    sources.sort(key=lambda s: s.type == "meeting_tool")
    return CheckedAnswer(MARKER.sub(render, output.answer).strip(), True, sources)

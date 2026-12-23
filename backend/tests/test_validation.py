import pytest

from backend.mcp_client import parse_meeting
from backend.tests.fakes import reply
from backend.validation import InvalidAnswer, check_answer

SCHEDULED = parse_meeting({"status": "scheduled", "start": "2031-02-03T09:15:00", "tz": "Asia/Jerusalem"})
NONE = parse_meeting({"status": "no_meeting_planned"})


@pytest.fixture
def check(retriever):
    evidence = retriever.retrieve("A-101", "case", "מה תקופת ההודעה המוקדמת?")
    assert [e.status for e in evidence] == ["binding", "superseded", "unsigned_draft"]  # C1, C2, C3

    def run(answer, meeting=SCHEDULED, asked=False, found=True):
        return check_answer(reply(answer, found), "case", "A-101", evidence, meeting, asked)
    return run


def test_markers_become_real_citations(check):
    result = check("התקופה היא 45 יום [C1].")
    assert result.answer == "התקופה היא 45 יום (נספח תיקון להסכם השירותים, סעיף 2, עמוד 1)."
    assert [s.model_dump() for s in result.sources] == [
        {"type": "case_doc", "doc": "נספח תיקון להסכם השירותים", "section": "2", "page": 1}]


@pytest.mark.parametrize("answer", [
    "התקופה היא 45 יום.",                              # no source
    "התקופה היא 45 יום [C9].",                         # source that was never sent
    "התקופה היא 45 יום [C1] [C 2].",                   # malformed marker
    "התקופה היא 120 יום [C1].",                        # number that is not in the evidence
    "התקופה היא 30 יום [C2].",                         # superseded clause as if binding
    "התקופה היא 60 יום [C3].",                         # draft as if binding
    "התקופה היא 45 יום, ובמסמך אחר 60 יום [C1].",      # draft term not described as a draft
    "The period is 45 [C1].",                          # not Hebrew
    "45 יום [C1], ראו https://example.com",            # link that did not come from the KB
    "45 יום [C1]. הפגישה ב-03.02.2031 בשעה 09:15.",    # meeting without its source
])
def test_unsupported_answers_are_rejected(check, answer):
    with pytest.raises(InvalidAnswer):
        check(answer)


def test_outdated_versions_may_be_explained(check):
    result = check("45 יום [C1]. בהסכם המקורי נקבעו 30 יום [C2], ובטיוטה, שאינה תקפה, הוצעו 60 יום [C3].")
    assert len(result.sources) == 3


@pytest.mark.parametrize("answer, meeting", [
    ("45 יום [C1].", SCHEDULED),                                        # ignored the meeting question
    ("45 יום [C1]. הפגישה ב-02.03.2031 בשעה 09:15 [M].", SCHEDULED),    # day and month swapped
    ("45 יום [C1]. הפגישה ב-03.02.2031 בשעה 15:09 [M].", SCHEDULED),    # wrong time
    ("45 יום [C1]. הפגישה ב-03.02.2031 [M].", SCHEDULED),               # time is missing
    ("45 יום [C1]. הפגישה בקרוב [M].", NONE),                           # does not say there is none
    ("45 יום [C1]. הפגישה ב-01.01.2045 [M].", None),                    # tool failed, date invented
])
def test_wrong_meeting_answers_are_rejected(check, answer, meeting):
    with pytest.raises(InvalidAnswer):
        check(answer, meeting, asked=True)


def test_not_found_uses_the_fixed_text(check):
    result = check("אולי 30 יום", found=False)
    assert (result.answer, result.found, result.sources) == ("לא נמצא מידע מספיק", False, [])


@pytest.mark.parametrize("raw", ["", "טקסט חופשי", "[]", '{"answer": "x"}', '{"found": "yes", "answer": "x"}'])
def test_malformed_output(raw):
    with pytest.raises(InvalidAnswer):
        check_answer(raw, "case", "A-101", [], None, False)

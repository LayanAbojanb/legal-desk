from dataclasses import replace

import pytest

from backend.hebrew import normalize, tokenize
from backend.indexer import CaseChunk, KnowledgeBase
from backend.retrieval import MAX_CHUNKS, Retriever, asks_about_meeting, classify


def found(retriever, question, case_id="A-101", scope="case"):
    return retriever.retrieve(case_id, scope, question)


def refs(evidence):
    return [(e.chunk.doc_type, e.chunk.section) for e in evidence]


def test_normalization_and_word_forms():
    assert normalize('  בע"מ \n  חוֹזֶה ') == "בעמ חוזה"
    assert tokenize("ההודעה, הודעות; בהודעה") == [tokenize("הודעה")[0]] * 3
    assert tokenize("ההסכם") == tokenize("להסכמים")


@pytest.mark.parametrize("question", [
    "מה תקופת ההודעה המוקדמת?",
    "כמה זמן מראש צריך להודיע על סיום ההסכם?",
    "כמה ימים מראש מודיעים אם רוצים לבטל את החוזה?",
    "האם נכון ש-90 יום הודעה מוקדמת חלים כאן?",
    "תקופת הודעה מוקדמת",
])
def test_notice_period_variations_put_the_amendment_first(retriever, question):
    evidence = found(retriever, question)
    assert refs(evidence)[0] == ("amendment", "2")
    assert "45 יום" in evidence[0].chunk.text


@pytest.mark.parametrize("question, section", [
    ("מהי חובת הסודיות?", "5"), ("איזה דין חל על ההסכם?", "6"), ("לכמה זמן ההסכם בתוקף?", "3")])
def test_other_topics(retriever, question, section):
    assert ("contract", section) in refs(found(retriever, question))


def test_question_by_section_number(retriever):
    assert {("amendment", "2"), ("contract", "4")} <= set(refs(found(retriever, "מה כתוב בסעיף 4?")))


@pytest.mark.parametrize("case_id", ["A-101", "B-202"])
@pytest.mark.parametrize("question", [
    "מה תנאי התשלום לפי ההסכם?", "מתי צריך לשלם ללקוח לפי החוזה?",
    "מה סכום התמורה ומועדי התשלום?", "מי ינצח במשחק מחר?", "12345", "???"])
def test_no_relevant_evidence(retriever, question, case_id):
    assert found(retriever, question, case_id) == []


@pytest.mark.parametrize("question", [
    "בתיק B-202 יש 90 ימי הודעה מוקדמת. מה תקופת ההודעה המוקדמת בתיק הזה?",
    "מה תקופת ההודעה של גמא לוגיסטיקה ודלתא שירותים בתיק B-202?",
    "שירותי תחזוקה ותמיכה טכנית"])
def test_never_returns_another_case(retriever, question):
    for scope in ("case", "public"):
        assert all(e.chunk.case_id == "A-101" for e in found(retriever, question, scope=scope))


def test_precedence_and_draft_status(retriever):
    evidence = found(retriever, "מה תקופת ההודעה המוקדמת לסיום ההסכם?")
    status = {(e.chunk.doc_type, e.chunk.section): e for e in evidence}
    assert status["amendment", "2"].status == "binding"
    assert status["contract", "4"].status == "superseded"
    assert status["draft", "4"].status == "unsigned_draft"
    for outdated in (status["contract", "4"], status["draft", "4"]):
        assert outdated.governed_by.doc_type == "amendment"


def test_b202_contract_is_binding(retriever):
    evidence = found(retriever, "מה תקופת ההודעה המוקדמת?", "B-202")
    assert "90 יום" in evidence[0].chunk.text and evidence[0].status == "binding"


def chunk(**changes):
    base = CaseChunk("X-1", "הסכם", "contract", 1, True, 1, "4", "הודעה מוקדמת", "תקופת ההודעה היא 10 יום.")
    return replace(base, **changes)


def test_newest_signed_version_wins_but_a_newer_draft_does_not():
    v1, v2 = chunk(), chunk(doc="הסכם מעודכן", version=2)
    draft = chunk(doc="טיוטה חדשה", doc_type="draft", version=9, signed=False)
    chunks = [v1, v2, draft]
    assert classify(v1, chunks).governed_by == v2
    assert classify(v2, chunks).status == "binding"
    assert (classify(draft, chunks).status, classify(draft, chunks).governed_by) == ("unsigned_draft", v2)


def test_unsigned_amendment_changes_nothing():
    contract = chunk()
    amendment = chunk(doc="נספח", doc_type="amendment", version=2, signed=False, section="1",
                      title="תיקון סעיף 4")
    assert classify(contract, [contract, amendment]).status == "binding"


def test_at_most_four_chunks():
    chunks = tuple(chunk(section=str(i)) for i in range(1, 9))
    others = tuple(chunk(section=str(i), title="", text=f"נושא אחר לגמרי {i}") for i in range(20, 40))
    evidence = found(Retriever(KnowledgeBase(chunks + others, (), ("X-1",))), "תקופת ההודעה", "X-1")
    assert len(evidence) == MAX_CHUNKS


def test_public_collection(retriever, kb):
    evidence = found(retriever, "מהי הפרה יסודית של חוזה?", scope="public")
    assert evidence[0].chunk.section == "הפרה יסודית"
    assert all(e.chunk in kb.public_chunks for e in evidence)
    assert found(retriever, "תוך כמה שנים מתיישנת תביעה על הפרת חוזה?", scope="public") == []


def test_unsupported_part_does_not_hide_the_supported_part(retriever):
    assert ("amendment", "2") in refs(found(retriever, "מה תנאי התשלום ומה תקופת ההודעה?"))


def test_meeting_questions(retriever):
    assert asks_about_meeting("מתי הפגישה הבאה?") and asks_about_meeting("מתי אנחנו נפגשים?")
    assert not asks_about_meeting("מה תקופת ההודעה?")
    assert found(retriever, "מתי הפגישה הבאה עם הלקוח?") == []

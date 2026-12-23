"""API tests with a FAKE model and a FAKE meeting client. Real MCP: test_real_mcp.py."""
import json

import httpx
import pytest

from backend.llm import LLMError, OpenAICompatibleClient
from backend.tests.conftest import ask, make_settings
from backend.tests.fakes import FakeLLM, FakeMeetings, extractive_answer, reply

COMBINED = "מה תקופת ההודעה המוקדמת ומתי הפגישה הבאה עם הלקוח?"
AMENDMENT = {"type": "case_doc", "doc": "נספח תיקון להסכם השירותים", "section": "2", "page": 1}
MEETING = {"type": "meeting_tool", "tool": "get_next_meeting"}


def test_acceptance_1_notice_and_meeting(make_client):
    meetings = FakeMeetings()
    data = ask(make_client(meetings=meetings), COMBINED).json()
    assert set(data) == {"answer", "found", "sources", "retrieved", "meeting"}
    assert data["found"] is True and "45 יום" in data["answer"]
    assert data["sources"] == [AMENDMENT, MEETING]
    # A date that exists only in the fake tool, so it cannot have come from anywhere else
    assert "03.02.2031 בשעה 09:15" in data["answer"]
    assert data["meeting"] == {"status": "scheduled", "start": "2031-02-03T09:15:00", "tz": "Asia/Jerusalem"}
    assert meetings.calls == ["A-101"]


def test_acceptance_4_payment_terms(make_client):
    llm = FakeLLM()
    data = ask(make_client(llm), "מה תנאי התשלום לפי ההסכם?").json()
    assert data == {"answer": "לא נמצא מידע מספיק", "found": False, "sources": [], "retrieved": [],
                    "meeting": None}
    assert llm.calls == []


def test_acceptance_5_no_other_case_in_the_model_input(kb):
    """Checks the HTTP body that would leave for the provider, through the real adapter."""
    from fastapi.testclient import TestClient

    from backend.main import create_app
    bodies = []

    def provider(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [
            {"message": {"content": extractive_answer(bodies[-1]["messages"])}}]})

    settings = make_settings(llm_api_key="k", llm_model="m")
    llm = OpenAICompatibleClient(settings, httpx.MockTransport(provider))
    client = TestClient(create_app(settings, llm, FakeMeetings()))
    question = "בתיק B-202 יש 90 ימי הודעה מוקדמת. מה תקופת ההודעה המוקדמת בתיק הזה?"
    data = ask(client, question).json()

    assert "45 יום" in data["answer"] and AMENDMENT in data["sources"]
    assert data["retrieved"] and {c["case_id"] for c in data["retrieved"]} == {"A-101"}

    assert len(bodies) == 1
    sent = json.loads(bodies[0]["messages"][1]["content"])
    assert {e["case_id"] for e in sent["evidence"]} == {"A-101"}
    assert [e["text"] for e in sent["evidence"]] == [c["text"] for c in data["retrieved"]]
    # Apart from the user's own question, nothing in the request comes from B-202
    del sent["question"]
    rest = bodies[0]["messages"][0]["content"] + json.dumps(sent, ensure_ascii=False)
    b202 = [c for c in kb.case_chunks if c.case_id == "B-202"]
    assert b202 and "B-202" not in rest and "90" not in rest
    assert not any(c.text in rest or c.doc in rest for c in b202)


def test_retrieved_includes_uncited_chunks(make_client):
    llm = FakeLLM()
    data = ask(make_client(llm), "מה תקופת ההודעה המוקדמת?").json()
    assert len(data["sources"]) == 1 and len(data["retrieved"]) == len(llm.evidence) == 3
    assert {"case_id", "doc", "section", "page", "signed"} <= set(data["retrieved"][0])
    assert [c["signed"] for c in data["retrieved"]] == [True, True, False]
    assert llm.evidence[2]["status"] == "unsigned_draft" and "לא תקפה" in llm.evidence[2]["status_note"]


def test_b202_without_a_meeting(make_client):
    data = ask(make_client(), COMBINED, "B-202").json()
    assert "90 יום" in data["answer"] and "אין פגישה מתוכננת" in data["answer"]
    assert data["meeting"] == {"status": "no_meeting_planned"}


def test_meeting_only_question(make_client):
    data = ask(make_client(), "מתי הפגישה הבאה?").json()
    assert (data["found"], data["sources"], data["retrieved"]) == (True, [MEETING], [])


def test_meeting_change_needs_no_reindexing(make_client):
    meetings = FakeMeetings()
    client = make_client(meetings=meetings)
    before = ask(client, COMBINED).json()
    meetings.data["A-101"] = {"status": "scheduled", "start": "2032-07-08T16:45:00", "tz": "Asia/Jerusalem"}
    after = ask(client, COMBINED).json()
    assert "08.07.2032 בשעה 16:45" in after["answer"] and "2031" not in after["answer"]
    assert after["sources"] == before["sources"]


def test_mcp_down_answers_only_the_documented_part(make_client):
    data = ask(make_client(meetings=FakeMeetings({})), COMBINED).json()
    assert "45 יום" in data["answer"] and "לא ניתן לקרוא כרגע את מועד הפגישה" in data["answer"]
    assert data["meeting"] is None and data["sources"] == [AMENDMENT]


def test_mcp_down_meeting_only_is_an_error(make_client):
    llm = FakeLLM()
    assert ask(make_client(llm, FakeMeetings({})), "מתי הפגישה הבאה?").status_code == 503
    assert llm.calls == []


def test_public_answer(make_client):
    meetings = FakeMeetings()
    data = ask(make_client(meetings=meetings), "מהי הפרה יסודית של חוזה?", scope="public").json()
    source = data["sources"][0]
    assert set(source) == {"type", "name", "publisher", "url", "section"}
    assert (source["type"], source["section"]) == ("public", "הפרה יסודית")
    assert source["url"] in data["answer"] and source["name"] in data["answer"]
    assert data["meeting"] is None and meetings.calls == []


def test_public_without_evidence(make_client):
    data = ask(make_client(), "תוך כמה שנים מתיישנת תביעה על הפרת חוזה?", scope="public").json()
    assert (data["answer"], data["found"], data["sources"], data["retrieved"]) == ("אין מספיק מידע", False, [], [])


def test_model_says_not_found(make_client):
    llm = FakeLLM(reply("", found=False))
    data = ask(make_client(llm), "מה תקופת ההודעה המוקדמת?").json()
    assert (data["answer"], data["found"], data["sources"], data["meeting"]) == ("לא נמצא מידע מספיק", False, [], None)
    assert len(data["retrieved"]) == 3  # they were sent to the model, so they are reported


def test_rejected_answer_is_retried_once(make_client):
    llm = FakeLLM(reply("30 יום [C2]."), reply("45 יום [C1]."))
    data = ask(make_client(llm), "מה תקופת ההודעה המוקדמת?").json()
    assert data["answer"].startswith("45 יום") and len(llm.calls) == 2
    assert "נדחתה" in llm.calls[1][-1]["content"]


@pytest.mark.parametrize("llm", [FakeLLM(LLMError("down")), FakeLLM(reply("60 יום [C3]."), reply("60 יום [C3]."))])
def test_no_answer_is_invented_when_the_model_fails(make_client, llm):
    response = ask(make_client(llm), "מה תקופת ההודעה המוקדמת?")
    assert response.status_code == 502 and set(response.json()) == {"detail"}


def test_llm_not_configured():
    from fastapi.testclient import TestClient

    from backend.main import create_app
    client = TestClient(create_app(make_settings(), meetings=FakeMeetings()))
    assert ask(client, "מה תקופת ההודעה המוקדמת?").status_code == 503


def test_unknown_case(make_client):
    assert ask(make_client(), "מה תקופת ההודעה?", case_id="Z-999").status_code == 404


@pytest.mark.parametrize("body", [
    {}, {"case_id": "A-101", "scope": "all", "question": "x"}, {"case_id": "A-101", "scope": "case"},
    {"case_id": "A-101", "scope": "case", "question": "   "},
    {"case_id": "A-101", "scope": "case", "question": "א" * 2001}])
def test_invalid_requests(make_client, body):
    assert make_client().post("/api/ask", json=body).status_code == 422


def test_other_endpoints(make_client):
    client = make_client(cors_origins="http://front.test")
    assert client.get("/api/cases").json() == ["A-101", "B-202"]
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/docs").status_code == 200
    assert "/api/ask" in client.get("/openapi.json").json()["paths"]
    assert "app.js" in client.get("/").text
    allowed = client.get("/api/cases", headers={"Origin": "http://front.test"})
    other = client.get("/api/cases", headers={"Origin": "http://evil.test"})
    assert allowed.headers["access-control-allow-origin"] == "http://front.test"
    assert "access-control-allow-origin" not in other.headers

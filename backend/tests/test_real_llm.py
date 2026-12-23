"""Calls the REAL provider from backend/.env, with the real MCP server. Skipped without a key."""
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.tests.conftest import ask

settings = Settings()
pytestmark = [pytest.mark.real_llm,
              pytest.mark.skipif(not settings.llm_configured, reason="no LLM configured in backend/.env")]


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(settings))


@pytest.mark.parametrize("case_id, days, section", [("A-101", "45", "2"), ("B-202", "90", "4")])
def test_notice_and_meeting(client, case_id, days, section):
    data = ask(client, "מה תקופת ההודעה המוקדמת ומתי הפגישה הבאה עם הלקוח?", case_id).json()
    assert days in data["answer"]
    assert any(s.get("section") == section for s in data["sources"])
    assert {"type": "meeting_tool", "tool": "get_next_meeting"} in data["sources"]


def test_public(client):
    data = ask(client, "מהי הפרה יסודית של חוזה?", scope="public").json()
    assert data["found"] and data["sources"][0]["url"].startswith("https://")

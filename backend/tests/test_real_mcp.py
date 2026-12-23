"""Runs Salman's REAL server.py over MCP, from a temporary copy, so his files never change."""
import json
import shutil
import sys

import pytest

from backend.config import ROOT
from backend.mcp_client import McpMeetingClient, MeetingToolError, parse_meeting
from backend.tests.conftest import ask, make_settings

pytestmark = pytest.mark.real_mcp


@pytest.fixture
def server(tmp_path):
    for name in ("server.py", "meetings.json"):
        shutil.copy(ROOT / "mcp_server" / name, tmp_path)
    return tmp_path


def client_for(server, **settings):
    return McpMeetingClient(make_settings(mcp_args=json.dumps([str(server / "server.py")]), **settings))


def test_default_configuration_reads_the_project_server():
    raw = json.loads((ROOT / "mcp_server" / "meetings.json").read_text(encoding="utf-8-sig"))["A-101"]
    meeting = McpMeetingClient(make_settings()).get_next_meeting("A-101")
    assert (meeting.start, meeting.tz) == (raw["start"], raw["tz"])


def test_no_meeting_and_unknown_case(server):
    client = client_for(server)
    assert client.get_next_meeting("B-202").status == "no_meeting_planned"
    with pytest.raises(MeetingToolError, match="X-999"):
        client.get_next_meeting("X-999")


def test_meeting_update_through_the_api(server, make_client):
    api = make_client(meetings=client_for(server))
    question = "מה תקופת ההודעה המוקדמת ומתי הפגישה הבאה?"
    before = ask(api, question).json()
    path = server / "meetings.json"
    meetings = json.loads(path.read_text(encoding="utf-8-sig"))
    meetings["A-101"]["start"] = "2030-05-14T11:30:00"
    path.write_text(json.dumps(meetings), encoding="utf-8")
    after = ask(api, question).json()
    assert before["meeting"]["start"] != after["meeting"]["start"] == "2030-05-14T11:30:00"
    assert "14.05.2030 בשעה 11:30" in after["answer"] and before["sources"] == after["sources"]


def test_server_that_cannot_start():
    with pytest.raises(MeetingToolError):
        McpMeetingClient(make_settings(mcp_command="no-such-program")).get_next_meeting("A-101")


def test_timeout(tmp_path):
    script = tmp_path / "silent.py"
    script.write_text("import time; time.sleep(30)")
    client = McpMeetingClient(make_settings(
        mcp_command=sys.executable, mcp_args=json.dumps([str(script)]), mcp_timeout_seconds=1))
    with pytest.raises(MeetingToolError, match="timed out"):
        client.get_next_meeting("A-101")


def test_http_transport_unreachable():
    client = McpMeetingClient(make_settings(mcp_transport="http", mcp_url="http://127.0.0.1:9/mcp",
                                            mcp_timeout_seconds=5))
    with pytest.raises(MeetingToolError):
        client.get_next_meeting("A-101")


@pytest.mark.parametrize("payload", [
    None, {}, {"status": "maybe"}, {"status": "scheduled"},
    {"status": "scheduled", "start": "מחר", "tz": "Asia/Jerusalem"},
    {"status": "scheduled", "start": "2030-05-12", "tz": "Asia/Jerusalem"},
    {"status": "scheduled", "start": "2030-05-12T10:00:00", "tz": "Mars/Base"}])
def test_invalid_responses(payload):
    with pytest.raises(MeetingToolError):
        parse_meeting(payload)

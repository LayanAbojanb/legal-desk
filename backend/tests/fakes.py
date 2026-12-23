"""Test doubles. Nothing here is used by the application itself."""
import json

from backend.mcp_client import MeetingToolError, parse_meeting


def extractive_answer(messages: list[dict]) -> str:
    """Stands in for the model: quotes the first binding chunk it was actually sent.

    It knows no expected answers, so '45' can only appear if retrieval put the amendment first.
    """
    data = json.loads(messages[1]["content"])
    parts = []
    binding = [e for e in data["evidence"] if e.get("status", "binding") == "binding"]
    if binding:
        parts.append(f"{binding[0]['text']} [{binding[0]['id']}]")
    meeting = data.get("meeting", {})
    if "פגיש" in data["question"] and meeting.get("status") in ("scheduled", "no_meeting_planned"):
        prefix = "הפגישה הבאה: " if meeting["status"] == "scheduled" else ""
        parts.append(f"{prefix}{meeting['display']} [M]")
    return json.dumps({"found": bool(parts), "answer": "\n".join(parts)}, ensure_ascii=False)


class FakeLLM:
    """Records the exact model input. Pass outputs to script specific (also bad) replies."""

    def __init__(self, *outputs: str | Exception):
        self.outputs = list(outputs)
        self.calls: list[list[dict]] = []

    def complete(self, messages):
        self.calls.append(messages)
        if not self.outputs:
            return extractive_answer(messages)
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output

    @property
    def evidence(self) -> list[dict]:
        return json.loads(self.calls[0][1]["content"])["evidence"]


class FakeMeetings:
    def __init__(self, data: dict | None = None):
        self.data = data if data is not None else {
            "A-101": {"status": "scheduled", "start": "2031-02-03T09:15:00", "tz": "Asia/Jerusalem"},
            "B-202": {"status": "no_meeting_planned"}}
        self.calls: list[str] = []

    def get_next_meeting(self, case_id):
        self.calls.append(case_id)
        if case_id not in self.data:
            raise MeetingToolError(f"unknown case {case_id}")
        return parse_meeting(self.data[case_id])


def reply(answer: str, found: bool = True) -> str:
    return json.dumps({"found": found, "answer": answer}, ensure_ascii=False)

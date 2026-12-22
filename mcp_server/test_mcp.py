"""בדיקות לחלק ה-MCP בלבד, בלי Backend ובלי מפתח API.

הרצה מתיקיית ה-repo:  python3 -m unittest mcp_server.test_mcp -v
"""
import asyncio
import json
import unittest

from mcp import Client

from mcp_server.client import SERVER, MeetingToolError, get_next_meeting
from mcp_server.server import MEETINGS_FILE


class MeetingToolTest(unittest.TestCase):
    def test_only_one_tool(self):
        async def names():
            async with Client(SERVER) as client:
                return [tool.name for tool in (await client.list_tools()).tools]
        self.assertEqual(asyncio.run(names()), ["get_next_meeting"])

    def test_scheduled(self):
        self.assertEqual(get_next_meeting("A-101"), {
            "status": "scheduled", "start": "2030-05-12T10:00:00", "tz": "Asia/Jerusalem"})

    def test_no_meeting(self):
        self.assertEqual(get_next_meeting("B-202"), {"status": "no_meeting_planned"})

    def test_unknown_case(self):
        with self.assertRaisesRegex(MeetingToolError, "תיק לא קיים: X-999"):
            get_next_meeting("X-999")

    def test_changed_meeting(self):
        backup = MEETINGS_FILE.read_bytes()
        try:
            meetings = json.loads(backup)
            meetings["A-101"]["start"] = "2030-05-14T11:30:00"
            MEETINGS_FILE.write_text(json.dumps(meetings), encoding="utf-8")
            self.assertEqual(get_next_meeting("A-101")["start"], "2030-05-14T11:30:00")
        finally:
            MEETINGS_FILE.write_bytes(backup)


if __name__ == "__main__":
    unittest.main()

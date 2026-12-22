"""לקוח MCP עבור ה-Backend.

    from mcp_server.client import MeetingToolError, get_next_meeting

    meeting = get_next_meeting("A-101")
    # {"status": "scheduled", "start": "2030-05-12T10:00:00", "tz": "Asia/Jerusalem"}

הפונקציה סינכרונית: קוראים לה מ-endpoint שמוגדר ב-def רגיל.
מתוך async def:  await asyncio.to_thread(get_next_meeting, case_id)
"""
import asyncio
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

SERVER = StdioServerParameters(
    command=sys.executable,
    args=[str(Path(__file__).resolve().parent / "server.py")],
)
TIMEOUT_SECONDS = 20


class MeetingToolError(Exception):
    """כלי ה-MCP החזיר שגיאה, למשל כשהתיק לא קיים."""


async def _call(case_id):
    async with Client(SERVER) as client:
        return await client.call_tool("get_next_meeting", {"case_id": case_id})


def get_next_meeting(case_id: str) -> dict:
    """קורא לכלי דרך MCP ומחזיר את התשובה לפי plan.md, סעיף 5."""
    result = asyncio.run(asyncio.wait_for(_call(case_id), TIMEOUT_SECONDS))
    if result.is_error:
        raise MeetingToolError(" ".join(c.text for c in result.content if c.type == "text"))
    return result.structured_content


if __name__ == "__main__":
    for case in sys.argv[1:] or ["A-101", "B-202"]:
        try:
            print(case, get_next_meeting(case))
        except MeetingToolError as error:
            print(case, "שגיאה:", error)

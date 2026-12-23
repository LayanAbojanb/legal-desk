"""שרת MCP של Legal Desk, עם כלי קריאה אחד: get_next_meeting(case_id).

החוזה מוגדר ב-plan.md, סעיף 5. ה-Backend מפעיל את השרת דרך client.py,
ולכן אין צורך להריץ אותו ידנית.
"""
import json
from datetime import datetime
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

MEETINGS_FILE = Path(__file__).resolve().parent / "meetings.json"

mcp = MCPServer("legal-desk-meetings")


@mcp.tool()
def get_next_meeting(case_id: str) -> dict[str, str]:
    """מחזיר את מועד הפגישה הבאה בתיק עם אזור זמן, או no_meeting_planned אם אין פגישה."""
    # הקובץ נקרא מחדש בכל קריאה, כדי ששינוי מועד יופיע מיד בתשובה הבאה (F8, בדיקה 2)
    try:
        meetings = json.loads(MEETINGS_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ToolError(f"לא ניתן לקרוא את meetings.json: {error}") from error

    if case_id not in meetings:
        raise ToolError(f"תיק לא קיים: {case_id}")

    meeting = meetings[case_id]
    if meeting is None:
        return {"status": "no_meeting_planned"}

    try:
        datetime.fromisoformat(meeting["start"])
        return {"status": "scheduled", "start": meeting["start"], "tz": meeting["tz"]}
    except (KeyError, TypeError, ValueError) as error:
        raise ToolError(f"נתוני הפגישה של תיק {case_id} לא תקינים: {error}") from error


if __name__ == "__main__":
    mcp.run()  # stdio

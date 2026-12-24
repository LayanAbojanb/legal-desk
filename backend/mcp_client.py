"""MCP client for get_next_meeting(case_id). Contract: plan.md, section 5.

Every call opens a session and asks the server again. Nothing is cached (F5, F8).
"""
import asyncio
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from mcp import Client, StdioServerParameters
from pydantic import TypeAdapter, ValidationError

from backend.config import Settings
from backend.schemas import Meeting, NoMeeting, ScheduledMeeting

TOOL = "get_next_meeting"
_meeting = TypeAdapter(Meeting)


class MeetingToolError(Exception):
    """The meeting could not be read, so nothing may be said about its date."""


class MeetingClient(Protocol):
    def get_next_meeting(self, case_id: str) -> ScheduledMeeting | NoMeeting: ...


def parse_meeting(payload: object) -> ScheduledMeeting | NoMeeting:
    try:
        meeting = _meeting.validate_python(payload)
        if isinstance(meeting, ScheduledMeeting):
            if "T" not in meeting.start:
                raise ValueError("start has no time")
            datetime.fromisoformat(meeting.start)
            ZoneInfo(meeting.tz)
    except (ValidationError, ValueError, KeyError, OSError) as error:
        raise MeetingToolError(f"invalid {TOOL} response ({type(error).__name__})") from error
    return meeting


class McpMeetingClient:
    def __init__(self, settings: Settings):
        self._timeout = settings.mcp_timeout_seconds
        if settings.mcp_transport == "http":
            if not settings.mcp_url:
                raise ValueError("MCP_URL is required when MCP_TRANSPORT=http")
            self._server: str | StdioServerParameters = settings.mcp_url
        else:
            self._server = StdioServerParameters(
                command=settings.mcp_command, args=settings.mcp_arg_list)

    async def _call(self, case_id: str):
        async with Client(self._server, cache=None) as client:
            return await client.call_tool(TOOL, {"case_id": case_id})

    def get_next_meeting(self, case_id: str) -> ScheduledMeeting | NoMeeting:
        """Synchronous: call it from a worker thread, never from a running event loop."""
        try:
            result = asyncio.run(asyncio.wait_for(self._call(case_id), self._timeout))
        except TimeoutError as error:
            raise MeetingToolError(f"MCP server timed out after {self._timeout:g}s") from error
        except Exception as error:  # the SDK raises transport-specific errors and exception groups
            raise MeetingToolError(f"MCP server unavailable ({type(error).__name__})") from error
        if result.is_error:
            text = " ".join(c.text for c in result.content if c.type == "text")
            raise MeetingToolError(f"MCP tool returned an error: {text}")
        return parse_meeting(result.structured_content)

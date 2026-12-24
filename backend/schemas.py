"""API contract from plan.md, section 6."""
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AskRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {
        "case_id": "A-101", "scope": "case",
        "question": "מה תקופת ההודעה ומתי הפגישה הבאה?"}})

    case_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    scope: Literal["case", "public"]
    question: Question


class CaseDocSource(BaseModel):
    type: Literal["case_doc"] = "case_doc"
    doc: str
    section: str
    page: int


class MeetingToolSource(BaseModel):
    type: Literal["meeting_tool"] = "meeting_tool"
    tool: Literal["get_next_meeting"] = "get_next_meeting"


class PublicSource(BaseModel):
    type: Literal["public"] = "public"
    name: str
    publisher: str
    url: str
    section: str


Source = Annotated[Union[CaseDocSource, MeetingToolSource, PublicSource], Field(discriminator="type")]


class RetrievedCaseChunk(BaseModel):
    case_id: str
    doc: str
    section: str
    page: int
    signed: bool
    text: str


class RetrievedPublicChunk(BaseModel):
    case_id: str
    doc: str = Field(description="Public source name")
    section: str
    url: str
    text: str


class ScheduledMeeting(BaseModel):
    status: Literal["scheduled"]
    start: str = Field(description="ISO 8601, exactly as returned by the MCP tool")
    tz: str


class NoMeeting(BaseModel):
    status: Literal["no_meeting_planned"]


Meeting = Annotated[Union[ScheduledMeeting, NoMeeting], Field(discriminator="status")]


class AskResponse(BaseModel):
    answer: str
    found: bool
    sources: list[Source]
    retrieved: list[RetrievedCaseChunk | RetrievedPublicChunk] = Field(
        description="Every chunk sent to the model, including chunks the answer does not cite")
    meeting: Meeting | None = Field(
        description="MCP result. null for public scope, when nothing was found, or when the tool failed")


class ErrorResponse(BaseModel):
    detail: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    cases: list[str]
    case_chunks: int
    public_chunks: int
    llm_configured: bool
    mcp_transport: str

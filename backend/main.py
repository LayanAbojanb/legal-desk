"""FastAPI application. Run from the repository root:

    python -m uvicorn backend.main:app --port 8000
"""
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import Settings, get_settings
from backend.indexer import build_knowledge_base
from backend.llm import LLMClient, LLMError, LLMNotConfigured, OpenAICompatibleClient
from backend.mcp_client import McpMeetingClient, MeetingClient, MeetingToolError
from backend.schemas import AskRequest, AskResponse, ErrorResponse, HealthResponse
from backend.service import LegalDeskService, UnknownCase

logger = logging.getLogger("backend")


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


def create_app(settings: Settings | None = None, llm: LLMClient | None = None,
               meetings: MeetingClient | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # The index is built once, at startup. It contains no meeting data.
    service = LegalDeskService(
        build_knowledge_base(settings.kb_dir),
        llm or OpenAICompatibleClient(settings),
        meetings or McpMeetingClient(settings))

    app = FastAPI(title="Legal Desk API", version="1.0.0",
                  description="שאלות על תיק, עם מקור לכל תשובה. החוזה: plan.md, סעיף 6.")
    if settings.cors_origin_list:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                           allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

    @app.exception_handler(UnknownCase)
    async def unknown_case(_: Request, __: UnknownCase):
        return _error(404, "התיק לא קיים")

    @app.exception_handler(MeetingToolError)
    async def meeting_failed(_: Request, __: MeetingToolError):
        return _error(503, "לא ניתן לקרוא כרגע את מועד הפגישה מכלי ה-MCP")

    @app.exception_handler(LLMNotConfigured)
    async def llm_not_configured(_: Request, __: LLMNotConfigured):
        logger.error("LLM is not configured: set LLM_API_KEY and LLM_MODEL in backend/.env")
        return _error(503, "מודל השפה לא הוגדר בשרת")

    @app.exception_handler(LLMError)
    async def llm_failed(_: Request, error: LLMError):
        logger.error("LLM failure: %s", error)
        return _error(502, "לא התקבלה תשובה תקינה ממודל השפה")

    # Plain def: FastAPI runs it in a worker thread, so the blocking MCP and LLM calls are safe
    @app.post("/api/ask", response_model=AskResponse, tags=["legal-desk"], responses={
        404: {"model": ErrorResponse, "description": "Unknown case_id"},
        502: {"model": ErrorResponse, "description": "The LLM failed or gave an unsupported answer"},
        503: {"model": ErrorResponse, "description": "The LLM is not configured, or MCP is unavailable"}})
    def ask(request: AskRequest) -> AskResponse:
        return service.ask(request)

    @app.get("/api/cases", response_model=list[str], tags=["legal-desk"])
    def cases() -> list[str]:
        return list(service.kb.case_ids)

    @app.get("/api/health", response_model=HealthResponse, tags=["operations"])
    def health() -> HealthResponse:
        return HealthResponse(
            cases=list(service.kb.case_ids), case_chunks=len(service.kb.case_chunks),
            public_chunks=len(service.kb.public_chunks), llm_configured=settings.llm_configured,
            mcp_transport=settings.mcp_transport)

    # Last, so it cannot hide the API. frontend/app.js calls /api on the same origin.
    if settings.frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
    return app


app = create_app()

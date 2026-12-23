"""One question, start to finish: retrieval, MCP, model, validation."""
import logging

from backend.indexer import CaseChunk, KnowledgeBase
from backend.llm import LLMClient, LLMError
from backend.mcp_client import MeetingClient, MeetingToolError
from backend.prompt import NOT_FOUND, build_messages
from backend.retrieval import Evidence, Retriever, asks_about_meeting
from backend.schemas import AskRequest, AskResponse, RetrievedCaseChunk, RetrievedPublicChunk
from backend.validation import CheckedAnswer, InvalidAnswer, check_answer

logger = logging.getLogger(__name__)
MEETING_UNAVAILABLE = "לא ניתן לקרוא כרגע את מועד הפגישה מכלי ה-MCP."
MAX_ATTEMPTS = 2


class UnknownCase(Exception):
    pass


def _retrieved(evidence: Evidence) -> RetrievedCaseChunk | RetrievedPublicChunk:
    c = evidence.chunk
    if isinstance(c, CaseChunk):
        return RetrievedCaseChunk(case_id=c.case_id, doc=c.doc, section=c.section, page=c.page,
                                  signed=c.signed, text=c.text)
    return RetrievedPublicChunk(case_id=c.case_id, doc=c.name, section=c.section, url=c.url, text=c.text)


class LegalDeskService:
    def __init__(self, kb: KnowledgeBase, llm: LLMClient, meetings: MeetingClient):
        self.kb = kb
        self._retriever = Retriever(kb)
        self._llm = llm
        self._meetings = meetings

    def ask(self, request: AskRequest) -> AskResponse:
        if request.case_id not in self.kb.case_ids:
            raise UnknownCase(request.case_id)
        scope, case_id = request.scope, request.case_id
        evidence = self._retriever.retrieve(case_id, scope, request.question)
        meeting_asked = scope == "case" and asks_about_meeting(request.question)
        # Only identifiers and counts are logged, never the question or document text
        logger.info("ask case=%s scope=%s chunks=%d meeting_asked=%s",
                    case_id, scope, len(evidence), meeting_asked)

        if not evidence and not meeting_asked:
            return AskResponse(answer=NOT_FOUND[scope], found=False, sources=[], retrieved=[], meeting=None)

        meeting = None
        if scope == "case":
            try:
                meeting = self._meetings.get_next_meeting(case_id)
            except MeetingToolError as error:
                logger.warning("meeting tool failed for case=%s: %s", case_id, error)
                if not evidence:
                    raise  # the question was only about the meeting: there is nothing to answer with

        messages = build_messages(scope, case_id, request.question, evidence, meeting)
        checked = self._ask_model(messages, scope, case_id, evidence, meeting, meeting_asked)
        answer = checked.answer
        if meeting_asked and meeting is None:
            answer = f"{answer}\n{MEETING_UNAVAILABLE}"
        return AskResponse(answer=answer, found=checked.found, sources=checked.sources,
                           retrieved=[_retrieved(e) for e in evidence],
                           meeting=meeting if checked.found else None)

    def _ask_model(self, messages, scope, case_id, evidence, meeting, meeting_asked) -> CheckedAnswer:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            raw = self._llm.complete(messages)
            try:
                return check_answer(raw, scope, case_id, evidence, meeting, meeting_asked)
            except InvalidAnswer as error:
                logger.warning("model answer rejected (attempt %d of %d)", attempt, MAX_ATTEMPTS)
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"התשובה נדחתה: {error}. תקן והחזר JSON לפי הכללים."}]
        raise LLMError("the model did not produce an answer supported by the evidence")

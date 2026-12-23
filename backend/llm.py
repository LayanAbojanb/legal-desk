"""Adapter for any OpenAI-compatible Chat Completions API."""
from typing import Protocol

import httpx

from backend.config import Settings


ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "answer": {"type": "string"},
    },
    "required": ["found", "answer"],
    "additionalProperties": False,
}


class LLMError(Exception):
    """The provider did not give a usable response. Never replaced by a made-up answer."""


class LLMNotConfigured(LLMError):
    pass


class LLMClient(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


class OpenAICompatibleClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self._settings = settings
        self._transport = transport  # replaced in tests

    def _payload(self, messages: list[dict[str, str]]) -> dict:
        s = self._settings
        payload: dict = {"model": s.llm_model, "messages": messages}
        if s.llm_temperature is not None:
            payload["temperature"] = s.llm_temperature
        if s.llm_response_format == "json_schema":
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "legal_desk_answer", "strict": True, "schema": ANSWER_SCHEMA}}
        elif s.llm_response_format == "json_object":
            payload["response_format"] = {"type": "json_object"}
        return payload

    def complete(self, messages: list[dict[str, str]]) -> str:
        s = self._settings
        if not s.llm_configured:
            raise LLMNotConfigured("LLM_MODEL / LLM_API_KEY are not set")
        key = s.llm_api_key.get_secret_value()
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        try:
            with httpx.Client(timeout=s.llm_timeout_seconds, transport=self._transport) as client:
                response = client.post(f"{s.llm_base_url.rstrip('/')}/chat/completions",
                                       json=self._payload(messages), headers=headers)
        except httpx.HTTPError as error:
            raise LLMError(f"LLM request failed ({type(error).__name__})") from error
        if response.is_error:
            # The body is not logged: some providers echo part of the key or the prompt
            raise LLMError(f"LLM provider returned HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMError("LLM provider returned an unexpected response") from error
        if not isinstance(content, str) or not content.strip():
            raise LLMError("LLM provider returned an empty answer")
        return content

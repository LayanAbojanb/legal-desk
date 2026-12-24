"""The real HTTP adapter against a mocked transport. No provider is contacted."""
import json

import httpx
import pytest

from backend.llm import LLMError, LLMNotConfigured, OpenAICompatibleClient
from backend.tests.conftest import make_settings

MESSAGES = [{"role": "user", "content": "שלום"}]


def client(handler, **settings):
    values = {"llm_api_key": "secret-key", "llm_model": "m", "llm_base_url": "https://llm.test/v1/"} | settings
    return OpenAICompatibleClient(make_settings(**values), httpx.MockTransport(handler))


def test_request_format():
    seen = {}

    def handler(request):
        seen.update(url=str(request.url), auth=request.headers["authorization"], body=json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    assert client(handler).complete(MESSAGES) == "{}"
    assert seen["url"] == "https://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer secret-key"
    assert seen["body"]["messages"] == MESSAGES
    assert seen["body"]["response_format"]["json_schema"]["strict"] is True
    assert "temperature" not in seen["body"]


@pytest.mark.parametrize("response", [
    httpx.Response(401, json={"error": "bad key secret-key"}), httpx.Response(500, text="oops"),
    httpx.Response(200, text="not json"), httpx.Response(200, json={"choices": []}),
    httpx.Response(200, json={"choices": [{"message": {"content": None}}]})])
def test_provider_errors_do_not_leak_the_key(response):
    with pytest.raises(LLMError) as error:
        client(lambda _: response).complete(MESSAGES)
    assert "secret-key" not in str(error.value)


def test_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)
    with pytest.raises(LLMError, match="ReadTimeout"):
        client(handler).complete(MESSAGES)


@pytest.mark.parametrize("settings", [
    {"llm_api_key": ""}, {"llm_model": ""}, {"llm_api_key": "your-api-key-here"}])
def test_missing_configuration(settings):
    with pytest.raises(LLMNotConfigured):
        client(lambda _: pytest.fail("must not be called"), **settings).complete(MESSAGES)


def test_local_provider_needs_no_key():
    assert make_settings(llm_model="m", llm_base_url="http://localhost:11434/v1").llm_configured

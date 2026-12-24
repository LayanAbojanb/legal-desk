import pytest
from fastapi.testclient import TestClient

from backend.config import ROOT, Settings
from backend.indexer import build_knowledge_base
from backend.main import create_app
from backend.retrieval import Retriever
from backend.tests.fakes import FakeLLM, FakeMeetings


def make_settings(**values) -> Settings:
    """Ignores the developer's own .env, so tests never reach a paid provider by accident."""
    return Settings(_env_file=None, **values)


@pytest.fixture(scope="session")
def kb():
    return build_knowledge_base(ROOT / "kb")


@pytest.fixture(scope="session")
def retriever(kb):
    return Retriever(kb)


@pytest.fixture
def make_client():
    def make(llm=None, meetings=None, **settings) -> TestClient:
        return TestClient(create_app(make_settings(**settings), llm or FakeLLM(), meetings or FakeMeetings()))
    return make


def ask(client, question, case_id="A-101", scope="case"):
    return client.post("/api/ask", json={"case_id": case_id, "scope": scope, "question": question})

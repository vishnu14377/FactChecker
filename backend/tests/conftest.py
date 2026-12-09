"""Shared fixtures for the backend tests.

The environment is set before `server` is imported so that:
- the tests use a throwaway SQLite file instead of ./factproof.db,
- empty provider keys keep a developer's backend/.env from enabling real API calls
  (load_dotenv never overrides variables that are already set).
External services are never called: search and Gemini are replaced with fakes.
"""
import os
import shutil
import tempfile
from types import SimpleNamespace

import pytest

_DB_DIR = tempfile.mkdtemp(prefix="factproof-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_DB_DIR, 'test.db')}"
os.environ["GEMINI_API_KEY"] = ""
os.environ["SERPAPI_API_KEY"] = ""
os.environ["BRAVE_API_KEY"] = ""
os.environ["ENVIRONMENT"] = "test"
os.environ["CORS_ORIGINS"] = "http://localhost:3000"
os.environ["MAX_TEXT_LENGTH"] = "10000"

import database  # noqa: E402
import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def temporary_database():
    yield
    database.engine.dispose()
    shutil.rmtree(_DB_DIR, ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    with TestClient(server.app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_rate_limits():
    server.limiter.reset()
    yield


@pytest.fixture
def service():
    return server.FactCheckingService()


def make_result(url, title="Example source", snippet="Example snippet.", source="Example"):
    return server.SearchResult(title=title, url=url, snippet=snippet, source=source)


class FakeSearch:
    """Stand-in for SearchAPIIntegration that records queries and returns canned results."""

    def __init__(self):
        self.queries = []

    async def search_serpapi(self, query, num_results=5):
        self.queries.append(("serpapi", query))
        if "debunked" in query or "incorrect" in query:
            return [make_result("https://example.com/contra-serp")]
        return [make_result("https://example.com/support-serp-1"),
                make_result("https://example.com/support-shared")]

    async def search_brave(self, query, num_results=5):
        self.queries.append(("brave", query))
        if "debunked" in query or "incorrect" in query:
            return []
        return [make_result("https://example.com/support-shared"),
                make_result("https://example.com/support-brave")]


class FakeGemini:
    """Mimics `genai.Client(...).aio.models.generate_content` and records the calls."""

    def __init__(self, reply_text=None, error=None):
        self.reply_text = reply_text
        self.error = error
        self.calls = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate_content))

    async def _generate_content(self, *, model, contents, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.error is not None:
            raise self.error
        return SimpleNamespace(text=self.reply_text)


@pytest.fixture
def fake_search(monkeypatch):
    fake = FakeSearch()
    monkeypatch.setattr(server.fact_checker, "search_api", fake)
    return fake


@pytest.fixture
def fake_gemini(monkeypatch):
    fake = FakeGemini(reply_text='{"status": "verified", "confidence": 0.9, "explanation": "Matches the sources."}')
    monkeypatch.setattr(server.fact_checker, "gemini_client", fake)
    return fake

"""HTTP API tests with FastAPI's TestClient. Search and Gemini are faked (see conftest.py)."""
import pytest

import server
from database import APIUsage, SessionLocal

CLAIM_TEXT = (
    "The Golden Gate Bridge opened to traffic in 1937 after four years of construction work. "
    "It was the longest suspension bridge main span in the world until 1964, according to records."
)


def test_health_reports_configuration_and_database(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["environment"] == "test"
    assert body["services"] == {"gemini_ai": False, "serpapi": False, "brave_search": False, "database": True}
    assert body["database"]["status"] == "connected"


def test_fact_check_happy_path_saves_and_returns_verdicts(client, fake_search, fake_gemini):
    response = client.post("/api/fact-check", json={"text": CLAIM_TEXT, "title": "Bridge facts"})

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Bridge facts"
    assert body["status"] == "completed"
    assert body["facts_analyzed"] == len(body["facts"]) >= 1
    fact = body["facts"][0]
    assert fact["status"] == "verified"
    assert fact["confidence"] == 0.9
    assert fact["explanation"] == "Matches the sources."
    assert {e["url"] for e in fact["evidence"]} == {
        "https://example.com/support-serp-1",
        "https://example.com/support-shared",
        "https://example.com/support-brave",
    }
    assert [e["url"] for e in fact["contradictory_evidence"]] == ["https://example.com/contra-serp"]
    assert fact["sources_count"] == 4
    assert body["overall_confidence"] == pytest.approx(0.9)
    assert len(fake_gemini.calls) == body["facts_analyzed"]

    saved = client.get(f"/api/fact-check/{body['id']}")
    assert saved.status_code == 200
    saved_body = saved.json()
    assert saved_body["facts"] == body["facts"]
    assert saved_body["overall_confidence"] == pytest.approx(body["overall_confidence"])


def test_fact_check_without_checkable_claims_returns_empty_result(client, fake_search, fake_gemini):
    response = client.post("/api/fact-check", json={"text": "I really like sunny days and long walks. It is lovely."})

    assert response.status_code == 200
    assert response.json()["facts"] == []
    assert fake_search.queries == []
    assert fake_gemini.calls == []


def test_input_limit_is_10000_characters(client, fake_search, fake_gemini):
    sentence = "Sales rose 5% in 2020. "
    at_limit = (sentence * (10000 // len(sentence) + 1))[:9999] + "."
    assert len(at_limit) == server.MAX_TEXT_LENGTH == 10000

    accepted = client.post("/api/fact-check", json={"text": at_limit})
    rejected = client.post("/api/fact-check", json={"text": at_limit + "x"})

    assert accepted.status_code == 200
    assert 1 <= accepted.json()["facts_analyzed"] <= 8
    assert rejected.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"text": "too short"},
        {"text": "no sentence ending punctuation in this text at all"},
        {"text": CLAIM_TEXT, "title": "t" * 501},
        {"title": "missing text"},
    ],
    ids=["too-short", "no-sentence", "long-title", "missing-text"],
)
def test_invalid_input_is_rejected_with_422(client, fake_search, fake_gemini, payload):
    assert client.post("/api/fact-check", json=payload).status_code == 422
    assert fake_search.queries == []


def test_get_unknown_fact_check_returns_404(client):
    assert client.get("/api/fact-check/does-not-exist").status_code == 404


def test_history_lists_saved_checks_with_previews_and_pagination(client, fake_search, fake_gemini):
    long_text = CLAIM_TEXT + " " + "Filler sentence without much content here. " * 10
    ids = {
        client.post("/api/fact-check", json={"text": long_text, "title": f"History {i}"}).json()["id"]
        for i in range(3)
    }

    everything = client.get("/api/fact-checks", params={"limit": 50}).json()
    first_page = client.get("/api/fact-checks", params={"limit": 2, "skip": 0}).json()
    second_page = client.get("/api/fact-checks", params={"limit": 2, "skip": 2}).json()

    listed = {item["id"]: item for item in everything["results"]}
    assert ids <= listed.keys()
    for fact_check_id in ids:
        preview = listed[fact_check_id]["original_text"]
        assert preview == long_text[:200] + "..."
    assert everything["total"] >= 3
    assert len(first_page["results"]) == 2 and first_page["has_more"] is True
    first_ids = {item["id"] for item in first_page["results"]}
    second_ids = {item["id"] for item in second_page["results"]}
    assert first_ids.isdisjoint(second_ids)


def test_history_limit_is_capped_at_50(client):
    assert client.get("/api/fact-checks", params={"limit": 500}).json()["limit"] == 50


def test_usage_rows_store_no_client_identifiers(client):
    client.get("/api/health", headers={"User-Agent": "pytest-agent"})

    columns = set(APIUsage.__table__.columns.keys())
    assert "user_ip" not in columns and "user_agent" not in columns
    with SessionLocal() as db:
        row = db.query(APIUsage).filter(APIUsage.endpoint == "/api/health").first()
    assert row is not None
    assert row.method == "GET" and row.status_code == 200


def test_cors_allows_configured_origin_only(client):
    def preflight(origin):
        return client.options(
            "/api/fact-check",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )

    allowed = preflight("http://localhost:3000")
    blocked = preflight("https://attacker.example.com")

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert blocked.status_code == 400
    assert "access-control-allow-origin" not in blocked.headers


def test_cors_does_not_allow_credentials(client):
    # The API uses no cookies or auth headers, so browsers are never told to send credentials.
    preflight = client.options(
        "/api/fact-check",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    simple = client.get("/api/health", headers={"Origin": "http://localhost:3000"})

    assert "access-control-allow-credentials" not in preflight.headers
    assert "access-control-allow-credentials" not in simple.headers
    assert simple.headers["access-control-allow-origin"] == "http://localhost:3000"


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, ["http://localhost:3000"]),
        ("", ["http://localhost:3000"]),
        ("https://a.example.com, https://b.example.com ,", ["https://a.example.com", "https://b.example.com"]),
        ("*", ["*"]),
        ('["https://a.example.com", "https://b.example.com"]', ["https://a.example.com", "https://b.example.com"]),
        ("[not json", ["http://localhost:3000"]),
    ],
)
def test_parse_cors_origins(raw, expected):
    assert server.parse_cors_origins(raw) == expected


def test_rate_limit_returns_json_429(client):
    statuses = [client.get("/api/health").status_code for _ in range(11)]

    assert statuses[:10] == [200] * 10
    assert statuses[10] == 429
    assert client.get("/api/health").json()["error"] == "Rate limit exceeded"

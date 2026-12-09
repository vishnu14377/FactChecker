"""Verdict generation: Gemini response handling and the rule-based fallback."""
import asyncio

import pytest

import server
from conftest import FakeGemini, make_result

SUPPORT = [make_result(f"https://example.com/s{i}") for i in range(3)]
CONTRA = [make_result(f"https://example.com/c{i}") for i in range(3)]


def analyze(service, evidence=SUPPORT, contradictory=CONTRA[:1]):
    return asyncio.run(service.analyze_with_ai("Water boils at 100 C at sea level.", evidence, contradictory))


def test_parses_gemini_json_and_sends_configured_model_and_system_instruction(service):
    fake = FakeGemini(reply_text='Sure! {"status": "outdated", "confidence": 0.7, "explanation": "Figure changed."}')
    service.gemini_client = fake

    status, confidence, explanation = analyze(service)

    assert (status, confidence, explanation) == ("outdated", 0.7, "Figure changed.")
    call = fake.calls[0]
    assert call["model"] == server.GEMINI_MODEL == "gemini-2.0-flash"
    assert call["config"].system_instruction == server.GEMINI_SYSTEM_INSTRUCTION
    assert "Water boils at 100 C at sea level." in call["contents"]
    assert "https://example.com" not in call["contents"]  # titles and snippets only


@pytest.mark.parametrize(
    "reply, expected_status, expected_confidence",
    [
        ('{"status": "true-ish", "confidence": 0.6, "explanation": "x"}', "unverifiable", 0.6),
        ('{"status": "verified", "confidence": 7, "explanation": "x"}', "verified", 1.0),
        ('{"status": "inaccurate", "confidence": -2, "explanation": "x"}', "inaccurate", 0.0),
    ],
)
def test_rejects_unknown_labels_and_clamps_confidence(service, reply, expected_status, expected_confidence):
    service.gemini_client = FakeGemini(reply_text=reply)

    status, confidence, _ = analyze(service)

    assert status == expected_status
    assert confidence == expected_confidence


@pytest.mark.parametrize(
    "fake",
    [
        FakeGemini(reply_text="I cannot answer in JSON today."),
        FakeGemini(reply_text='{"status": "verified", "confidence": "high"}'),
        FakeGemini(reply_text=None),
        FakeGemini(error=RuntimeError("quota exceeded")),
    ],
    ids=["no-json", "bad-confidence", "empty-reply", "api-error"],
)
def test_falls_back_to_rules_when_gemini_output_is_unusable(service, fake):
    service.gemini_client = fake

    assert analyze(service) == service._fallback_analysis("claim", SUPPORT, CONTRA[:1])


def test_uses_rules_when_no_gemini_key_is_configured(service):
    assert service.gemini_client is None  # conftest leaves GEMINI_API_KEY empty

    assert analyze(service) == ("verified", 0.75, "Strong supporting evidence from 3 sources")


@pytest.mark.parametrize(
    "evidence, contradictory, expected_status, expected_confidence",
    [
        ([], [], "unverifiable", 0.2),
        (SUPPORT, CONTRA[:1], "verified", 0.75),
        (SUPPORT[:1], CONTRA, "inaccurate", 0.65),
        (SUPPORT[:1], CONTRA[:1], "unverifiable", 0.4),
        ([], CONTRA[:1], "unverifiable", 0.3),
    ],
)
def test_fallback_rules(service, evidence, contradictory, expected_status, expected_confidence):
    status, confidence, _ = service._fallback_analysis("claim", evidence, contradictory)

    assert (status, confidence) == (expected_status, expected_confidence)


def test_search_evidence_splits_support_and_contradiction_and_deduplicates(service, fake_search):
    service.search_api = fake_search

    supporting, contradictory = asyncio.run(service.search_evidence("The bridge opened in 1932."))

    assert [r.url for r in supporting] == [
        "https://example.com/support-serp-1",
        "https://example.com/support-shared",
        "https://example.com/support-brave",
    ]
    assert [r.url for r in contradictory] == ["https://example.com/contra-serp"]
    assert len(fake_search.queries) == 8  # 4 queries x 2 providers

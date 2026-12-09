"""Claim extraction: text splitting plus the regex and keyword heuristics."""
from types import SimpleNamespace

FILLER = "We hope you enjoy reading this little note about our weekend plans and ideas. "


def test_extracts_chunks_with_dates_and_percentages(service):
    text = (
        "The Eiffel Tower was completed in 1889 and is about 330 metres tall today. "
        + FILLER * 3
        + "According to the report, global sales grew by 12% between 2019 and 2021 overall. "
        + FILLER * 3
    )

    claims = service.extract_factual_claims(text)

    assert claims, "expected at least one claim"
    assert any("1889" in claim for claim in claims)
    assert any("12%" in claim for claim in claims)
    assert all(len(claim) <= 300 for claim in claims)


def test_returns_nothing_for_text_without_checkable_content(service):
    assert service.extract_factual_claims("I really like sunny days and long walks by the lake. It is lovely.") == []


def test_caps_the_number_of_claims_at_eight(service):
    text = " ".join(
        f"In {1900 + i} the town library opened branch number {i} for local readers." for i in range(40)
    )

    assert len(service.extract_factual_claims(text)) == 8


def test_filters_short_chunks_and_removes_exact_duplicates(service, monkeypatch):
    chunks = [
        "Founded in 1998, the company now employs 500 people.",
        "Founded in 1998, the company now employs 500 people.",
        "Too short 2020.",
        "This sentence is long enough but has nothing specific in it at all.",
        "The university research team published its study last spring in a journal.",
    ]
    monkeypatch.setattr(service, "text_splitter", SimpleNamespace(split_text=lambda _text: chunks))

    claims = service.extract_factual_claims("ignored")

    assert claims == [
        "Founded in 1998, the company now employs 500 people.",
        "The university research team published its study last spring in a journal.",
    ]

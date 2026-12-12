"""Regression for the 2026-11-07 live response that inserted omission marks."""
import json
from pathlib import Path

import pytest

from careerpilot.answer_evaluation import load_answer_dataset, FixedContextRetriever
from careerpilot.documents import TextDocument, chunk_document
from careerpilot.grounding import prepare_evidence, validate_selection
from careerpilot.vector_store import SearchHit


@pytest.fixture
def passages():
    dataset = load_answer_dataset(Path(__file__).resolve().parents[1] / "evals/answers-v1.json")
    case = next(c for c in dataset.cases if c.id == "supported-two-sources")
    documents = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in dataset.documents}
    hits = FixedContextRetriever(case, documents).hits
    return prepare_evidence(hits, tuple(case.selected_document_ids))[0]


def response(entries):
    return json.dumps({"status": "answered", "evidence": [
        {"source_id": source, "quote": quote} for source, quote in entries]})


@pytest.mark.parametrize("omission", ["...", "…"], ids=["observed-three-dots", "unicode-ellipsis"])
def test_joined_noncontiguous_quotes_fail_closed(passages, omission):
    # The three-dot version reproduces the actual recorded model response.
    raw = response([
        ("S1", "Use the Room persistence library to store structured application data offline in a local SQLite database"
         + omission + "Room is useful for a notes app that keeps records available when the phone has no internet."),
        ("S2", "Retrofit is an HTTP client library used to call remote REST APIs"
         + omission + "Retrofit handles network communication"),
    ])
    result = validate_selection(raw, passages)
    assert result.status == "insufficient_evidence"
    assert result.reason == "invalid_model_response"
    assert result.citations == ()


def test_two_contiguous_source_quotes_keep_independent_offsets(passages):
    quotes = [
        "Use the Room persistence library to store structured application data offline in a local SQLite database.",
        "Retrofit is an HTTP client library used to call remote REST APIs.",
    ]
    result = validate_selection(response(list(zip(["S1", "S2"], quotes))), passages)
    assert result.status == "answered"
    assert len(result.citations) == 2
    for citation, passage, quote in zip(result.citations, passages, quotes, strict=True):
        chunk = passage.hit.chunk
        assert citation.quote == quote
        assert citation.document_id == chunk.document_id
        start = chunk.start_char + chunk.text.index(quote)
        assert (citation.start_char, citation.end_char) == (start, start + len(quote))


def test_separated_spans_work_as_separate_entries_from_same_source(passages):
    quotes = [
        "Use the Room persistence library to store structured application data offline in a local SQLite database.",
        "Room is useful for a notes app that keeps records available when the phone has no internet.",
    ]
    result = validate_selection(response([("S1", quote) for quote in quotes]), passages)
    assert result.status == "answered"
    first, second = result.citations
    assert first.document_id == second.document_id == "android-room"
    assert first.end_char < second.start_char
    assert [c.quote for c in result.citations] == quotes


@pytest.mark.parametrize("literal", ["...", "…"], ids=["source-three-dots", "source-unicode-ellipsis"])
def test_literal_source_ellipsis_is_not_blanket_rejected(literal):
    doc = TextDocument("literal", "literal.txt", f"The UI displays Loading{literal} while data is fetched.")
    passages, _ = prepare_evidence([SearchHit(chunk_document(doc)[0], 0.8)], ("literal",))
    result = validate_selection(response([("S1", doc.text)]), passages)
    assert result.status == "answered"
    assert result.citations[0].quote == doc.text

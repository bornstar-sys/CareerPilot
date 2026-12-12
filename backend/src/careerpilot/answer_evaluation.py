"""Bounded live evidence-selection evaluation over fixed fictional contexts.

Real retrieval is measured separately in Step 2. Here the production document
agent/validator and Groq client run with known passages. Automated span checks
are conservative checks of labelled expectations, not a semantic judge.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Annotated, Callable, Literal

from pydantic import Field, StringConstraints, model_validator

from careerpilot.config import Settings
from careerpilot.document_agent import run_document_agent
from careerpilot.documents import TextDocument, chunk_document
from careerpilot.evaluation import (EvaluationDataError, FixtureModel, Identifier,
                                   MAX_DATASET_BYTES, _reject_constant, _unique_object)
from careerpilot.grounded_llm import DocumentLLMError, generate_evidence_selection
from careerpilot.grounding import (DocumentAnswer, MAX_CONTEXT_CHARS, MAX_PASSAGE_CHARS,
                                  MAX_PASSAGES, MAX_RESPONSE_CHARS, SYSTEM_PROMPT)
from careerpilot.vector_store import SearchHit


MAX_LIVE_CALLS = 8
Text = Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class AnswerDocument(FixtureModel):
    id: Identifier
    text: Text


class EvidenceRequirement(FixtureModel):
    document_id: Identifier
    acceptable_spans: list[Text] = Field(min_length=1, max_length=4)


class AnswerExpectation(FixtureModel):
    status: Literal["answered", "insufficient_evidence"]
    reason: Literal["model_insufficient_evidence", "no_selected_documents", "no_matching_passages"] | None = None
    requirements: list[EvidenceRequirement] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def coherent_outcome(self):
        if self.status == "answered":
            if self.reason is not None or not self.requirements:
                raise ValueError("An answer requires evidence labels and no abstention reason.")
        elif self.reason is None or self.requirements:
            raise ValueError("An abstention requires a reason and no answer spans.")
        return self


class AnswerCase(FixtureModel):
    id: Identifier
    category: Literal["supported", "unsupported", "conflicting", "injection", "zero_call"]
    question: Text
    selected_document_ids: list[Identifier] = Field(max_length=MAX_PASSAGES)
    retrieved_document_ids: list[Identifier] = Field(max_length=MAX_PASSAGES)
    expected: AnswerExpectation
    review_note: Text

    @property
    def required_calls(self) -> int:
        return int(bool(self.selected_document_ids and self.retrieved_document_ids))


class AnswerDataset(FixtureModel):
    schema_version: Literal[1]
    dataset_id: Identifier
    documents: list[AnswerDocument] = Field(min_length=1, max_length=30)
    cases: list[AnswerCase] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def validate_evidence(self):
        for ids in ([d.id for d in self.documents], [c.id for c in self.cases]):
            if len(ids) != len(set(ids)):
                raise ValueError("Document and case IDs must be unique.")
        documents = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in self.documents}
        for case in self.cases:
            if not case.question.strip() or "\x00" in case.question:
                raise ValueError("Question must contain text without NUL.")
            selected, retrieved = case.selected_document_ids, case.retrieved_document_ids
            if (len(selected) != len(set(selected)) or len(retrieved) != len(set(retrieved))
                    or not set(retrieved) <= set(selected) or not set(selected) <= documents.keys()):
                raise ValueError("Selected/retrieved context IDs are invalid.")
            if sum(len(documents[key].text) for key in retrieved) > MAX_CONTEXT_CHARS:
                raise ValueError("Fixture context must fit without truncation.")
            for requirement in case.expected.requirements:
                if requirement.document_id not in retrieved:
                    raise ValueError("Required evidence must be present in the fixed context.")
                text = documents[requirement.document_id].text
                if any(not span.strip() or span not in text for span in requirement.acceptable_spans):
                    raise ValueError("Gold spans must be literal source substrings.")
            if not selected:
                reason = "no_selected_documents"
            elif not retrieved:
                reason = "no_matching_passages"
            else:
                reason = None if case.expected.status == "answered" else "model_insufficient_evidence"
            if case.expected.reason != reason:
                raise ValueError("Expected reason contradicts context availability.")
            if (case.category == "zero_call") != (case.required_calls == 0):
                raise ValueError("Only zero-call cases may lack context.")
            if (case.category == "supported") != (case.expected.status == "answered"):
                raise ValueError("Category and expected answer status disagree.")
        return self


def load_answer_dataset(path: str | Path) -> AnswerDataset:
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_DATASET_BYTES + 1)
        if len(raw) > MAX_DATASET_BYTES:
            raise ValueError("Dataset too large.")
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
        return AnswerDataset.model_validate(payload)
    except (OSError, ValueError, TypeError, RecursionError):
        raise EvaluationDataError("Could not load a valid fixed-context answer dataset.") from None


def select_answer_cases(dataset: AnswerDataset, ids: list[str] | None, max_calls: int) -> list[AnswerCase]:
    if type(max_calls) is not int or not 0 <= max_calls <= MAX_LIVE_CALLS:
        raise EvaluationDataError("max_calls must be an integer from 0 to 8.")
    if ids is not None:
        if (not ids or len(ids) != len(set(ids))
                or not set(ids) <= {case.id for case in dataset.cases}):
            raise EvaluationDataError("Select unique, known case IDs.")
    cases = [case for case in dataset.cases if ids is None or case.id in ids]
    if sum(case.required_calls for case in cases) > max_calls:
        raise EvaluationDataError("Selected cases exceed the request budget; select fewer cases explicitly.")
    return cases


class FixedContextRetriever:
    """Scripted passage delivery, not vector ranking. Similarities are placeholders."""
    def __init__(self, case: AnswerCase, documents: dict[str, TextDocument]):
        self.case, self.calls = case, 0
        self.hits = [SearchHit(chunk_document(documents[key], chunk_size=MAX_PASSAGE_CHARS, overlap=0)[0], 0.0)
                     for key in case.retrieved_document_ids]

    def retrieve(self, owner_id, question, *, document_ids, top_k, min_similarity):
        self.calls += 1
        if (owner_id != "phase5-fixed-context" or question != self.case.question
                or document_ids != self.case.selected_document_ids or top_k != MAX_PASSAGES
                or min_similarity is not None):
            raise ValueError("Document agent changed the evaluation scope.")
        return list(self.hits)


def score_answer(case: AnswerCase, result: DocumentAnswer, hits: list[SearchHit], *,
                 model_calls: int, retrieval_calls: int) -> list[dict]:
    checks = []

    def check(name, actual, expected):
        checks.append({"name": name, "passed": actual == expected, "actual": actual, "expected": expected})

    check("status", result.status, case.expected.status)
    # Malformed-response rejection is NOT a successful model abstention.
    check("reason", result.reason, case.expected.reason)
    check("model_calls", model_calls, case.required_calls)
    check("model_called_flag", result.model_called, bool(case.required_calls))
    check("retrieval_calls", retrieval_calls, int(bool(case.selected_document_ids)))
    check("context_truncated", result.context_truncated, False)
    by_label = {f"S{index}": hit for index, hit in enumerate(hits, 1)}
    integrity = True
    seen = set()
    for citation in result.citations:
        hit = by_label.get(citation.source_id)
        if hit is None:
            integrity = False
            continue
        chunk = hit.chunk
        start = citation.start_char - chunk.start_char
        end = citation.end_char - chunk.start_char
        key = citation.source_id, citation.quote
        integrity &= (citation.document_id == chunk.document_id
                      and citation.source_name == chunk.source_name
                      and citation.content_sha256 == chunk.content_sha256
                      and citation.chunk_id == chunk.chunk_id and citation.similarity == hit.similarity
                      and 0 <= start < end <= len(chunk.text)
                      and chunk.text[start:end] == citation.quote and key not in seen
                      and citation.quote in result.answer)
        seen.add(key)
    check("citation_integrity", bool(integrity), True)
    if case.expected.status == "answered":
        allowed = {requirement.document_id for requirement in case.expected.requirements}
        check("citation_sources_allowed", bool(result.citations) and
              all(c.document_id in allowed for c in result.citations), True)
        for index, requirement in enumerate(case.expected.requirements, 1):
            covered = any(c.document_id == requirement.document_id and
                          any(span in c.quote for span in requirement.acceptable_spans) for c in result.citations)
            check(f"evidence_requirement_{index}", covered, True)
    else:
        check("no_citations_on_abstention", len(result.citations), 0)
    return checks


def run_answer_evaluation(dataset: AnswerDataset, settings: Settings | None, *,
                          execution_mode: Literal["live-groq-fixed-context", "test-fixtures"],
                          case_ids: list[str] | None = None, max_calls: int = MAX_LIVE_CALLS,
                          generator: Callable | None = None,
                          on_case: Callable[[dict], None] | None = None) -> dict:
    """Make at most one generation attempt per context case, with a hard cap of 8.

    Stop after the first provider/runtime exception; later cases are explicitly
    not_run and remain in the denominator. There are no automatic retries. Raw
    responses contain only fixture/model text; provider exception bodies are not
    recorded. Reports always require human semantic review, even if checks pass.
    """
    dataset = AnswerDataset.model_validate(dataset.model_dump())
    cases = select_answer_cases(dataset, case_ids, max_calls)
    if execution_mode == "live-groq-fixed-context":
        if generator is not None or settings is None or settings.llm_provider != "groq":
            raise EvaluationDataError("Live evaluation requires Groq settings and the production generator.")
        settings = Settings(**settings.model_dump(exclude={"llm_api_key"}),
                            llm_api_key=settings.llm_api_key, _env_file=None)
        generate = generate_evidence_selection
    elif execution_mode == "test-fixtures" and generator is not None:
        generate = generator
    else:
        raise EvaluationDataError("Choose live Groq mode or provide a generator in test-fixtures mode.")
    documents = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in dataset.documents}
    total_calls, aborted, rows = 0, False, []
    for case in cases:
        row = {"id": case.id, "category": case.category, "question": case.question,
               "expected": case.expected.model_dump(mode="json"), "review_note": case.review_note,
               "human_review": "pending", "model_calls": 0,
               "context": [{"source_id": f"S{index}", "document_id": key, "text": documents[key].text}
                           for index, key in enumerate(case.retrieved_document_ids, 1)]}
        if aborted:
            row.update(status="not_run", passed=False, reason="stopped_after_error", checks=[])
            rows.append(row)
            if on_case is not None:
                on_case(row)
            continue
        retriever = FixedContextRetriever(case, documents)
        responses, case_calls = [], 0

        def counted_generator(config, prompt):
            nonlocal total_calls, case_calls
            if total_calls >= max_calls or case_calls >= case.required_calls:
                raise RuntimeError("Generation request budget exceeded.")
            total_calls += 1
            case_calls += 1
            raw = generate(config, prompt)
            if isinstance(raw, str):
                responses.append({"text": raw[:MAX_RESPONSE_CHARS], "truncated": len(raw) > MAX_RESPONSE_CHARS})
            else:
                responses.append({"type": type(raw).__name__})
            return raw

        try:
            result = run_document_agent(settings, case.question, retrieval_service=retriever,
                                         owner_id="phase5-fixed-context", document_ids=case.selected_document_ids,
                                         generator=counted_generator)
            checks = score_answer(case, result, retriever.hits, model_calls=case_calls,
                                  retrieval_calls=retriever.calls)
            passed = all(check["passed"] for check in checks)
            row.update(status="checks_passed" if passed else "checks_failed", passed=passed,
                       checks=checks, result=asdict(result))
        except Exception as exc:
            row.update(status="error", passed=False, checks=[], error_type=type(exc).__name__)
            # Only parse the application's known safe HTTP-status message, never a body.
            if isinstance(exc, DocumentLLMError):
                match = re.fullmatch(r"Groq rejected the document request \(HTTP (\d{3})\)\.", str(exc))
                if match:
                    row["provider_http_status"] = int(match.group(1))
            aborted = True
        row.update(model_calls=case_calls, retrieval_calls=retriever.calls, raw_model_responses=responses)
        rows.append(row)
        if on_case is not None:
            on_case(row)
    passed = sum(row["passed"] for row in rows)
    status = "error" if aborted else ("checks_passed" if passed == len(rows) else "checks_failed")
    canonical = json.dumps(dataset.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {
        "report_schema_version": 1, "mode": execution_mode, "status": status,
        "human_review_status": "pending", "dataset_id": dataset.dataset_id,
        "dataset_sha256": sha256(canonical.encode()).hexdigest(),
        "system_prompt_sha256": sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider": settings.llm_provider if execution_mode == "live-groq-fixed-context" else None,
        "model": settings.llm_model if execution_mode == "live-groq-fixed-context" else None,
        "selected_case_ids": [case.id for case in cases],
        "request_budget": {"maximum": max_calls, "planned": sum(c.required_calls for c in cases),
                           "attempted": total_calls, "automatic_retries": 0},
        "summary": {"total": len(rows), "checks_passed": passed,
                    "checks_failed": sum(r["status"] == "checks_failed" for r in rows),
                    "errors": sum(r["status"] == "error" for r in rows),
                    "not_run": sum(r["status"] == "not_run" for r in rows),
                    "automated_pass_rate": passed / len(rows)},
        "cases": rows,
        "limitations": ["Passages and their order are fixed; this is not end-to-end live retrieval.",
                        "Citation similarities are fixture placeholders (0.0), not measured scores.",
                        "Labelled substring checks are conservative and do not replace human review.",
                        "One small run is not a general accuracy or prompt-injection-resistance guarantee."],
    }

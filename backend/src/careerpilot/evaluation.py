"""Sequential offline contract evaluation with scripted external dependencies.

This is not a live model benchmark. Production comparison, planning, memory,
execution and grounding code runs; generation and document retrieval are fixtures.
No dotenv files, real profiles, embedding models or PostgreSQL stores are opened.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from unittest.mock import Mock, patch

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from careerpilot.agent import run_agent
from careerpilot.config import Settings
from careerpilot.document_agent import run_document_agent
from careerpilot.documents import TextDocument, chunk_document
from careerpilot.grounding import MAX_PASSAGES
from careerpilot.memory import MemoryStore, UserProfile
from careerpilot.tools import CompareSkillsInput, compare_skills
from careerpilot.vector_store import SearchHit


MAX_DATASET_BYTES = 1_048_576
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,79}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=12000)]
Count = Annotated[int, Field(ge=0, le=50)]


class EvaluationDataError(ValueError):
    """A bounded, safe-to-display dataset error."""


class FixtureModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class ComparisonExpected(FixtureModel):
    matched_skills: list[str]
    missing_skills: list[str]
    matched_count: Count
    required_count: Count

    @model_validator(mode="after")
    def coherent_counts(self):
        if (self.matched_count != len(self.matched_skills)
                or self.required_count != len(self.matched_skills) + len(self.missing_skills)):
            raise ValueError("Gold skill lists and counts disagree.")
        return self


class Case(FixtureModel):
    id: Identifier
    description: Text


class ComparisonCase(Case):
    kind: Literal["comparison"]
    inputs: CompareSkillsInput
    expected: ComparisonExpected


class AgentExpected(FixtureModel):
    error: Literal["ExecutionError", "PlanningError"] | None = None
    status: Literal["compared", "needs_input"] | None = None
    current_skills_source: Literal["supplied", "memory", "none"] | None = None
    used_saved_goal: bool = False
    tool_result: ComparisonExpected | None = None
    planner_calls: Annotated[int, Field(ge=0, le=1)]
    answer_calls: Annotated[int, Field(ge=0, le=1)]
    tool_calls: Annotated[int, Field(ge=0, le=1)]

    @model_validator(mode="after")
    def coherent_outcome(self):
        if self.error is not None:
            if self.status is not None or self.tool_result is not None:
                raise ValueError("An error cannot have a successful result.")
        elif self.status is None or self.current_skills_source is None:
            raise ValueError("A successful agent case requires status and input source.")
        if (self.status == "compared") != (self.tool_result is not None):
            raise ValueError("Compared status requires a gold tool result.")
        return self


class AgentCase(Case):
    kind: Literal["agent"]
    request: Text
    profiles: list[UserProfile] = Field(default_factory=list, max_length=10)
    user_id: str | None = None
    supplied_skills: CompareSkillsInput | None = None
    required_skills: list[str] | None = None
    planner_reply: str = Field(default="", max_length=12000)
    expected: AgentExpected

    @model_validator(mode="after")
    def coherent_inputs(self):
        ids = [p.user_id for p in self.profiles]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate profile fixture IDs.")
        if self.user_id is None and (self.profiles or self.required_skills is not None):
            raise ValueError("Memory cases require a user ID.")
        if self.user_id is not None:
            UserProfile(user_id=self.user_id)
        if self.required_skills is not None:
            CompareSkillsInput(current_skills=[], required_skills=self.required_skills)
        if self.required_skills is not None and self.supplied_skills is not None:
            raise ValueError("Choose supplied skills or memory requirements.")
        return self


class DocumentFixture(FixtureModel):
    id: Identifier
    text: Annotated[str, StringConstraints(min_length=1, max_length=10000)]


class HitFixture(FixtureModel):
    document_id: Identifier
    chunk_index: Annotated[int, Field(ge=0)] = 0
    similarity: Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)] = 0.8


class CitationExpected(FixtureModel):
    source_id: str
    document_id: Identifier
    quote: Text
    start_char: Annotated[int, Field(ge=0)]
    end_char: Annotated[int, Field(ge=1)]


class DocumentExpected(FixtureModel):
    error: Literal["ValueError"] | None = None
    status: Literal["answered", "insufficient_evidence"] | None = None
    reason: Literal["no_selected_documents", "no_matching_passages",
                    "model_insufficient_evidence", "invalid_model_response"] | None = None
    citations: list[CitationExpected] = Field(default_factory=list, max_length=4)
    model_calls: Annotated[int, Field(ge=0, le=1)]
    retrieval_calls: Annotated[int, Field(ge=0, le=1)]
    context_truncated: bool = False

    @model_validator(mode="after")
    def coherent_outcome(self):
        if self.error is not None:
            if self.status is not None or self.citations or self.reason is not None:
                raise ValueError("An error cannot have a document answer.")
        elif self.status == "answered":
            if not self.citations or self.reason is not None:
                raise ValueError("Answered cases require gold citations and no abstention reason.")
        elif self.status != "insufficient_evidence" or self.citations or self.reason is None:
            raise ValueError("Abstention cases require a reason and no citations.")
        return self


class DocumentCase(Case):
    kind: Literal["document"]
    question: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    document_ids: list[Identifier] = Field(max_length=100)
    hits: list[HitFixture] = Field(max_length=4)
    model_reply: str = Field(default="", max_length=12000)
    expected: DocumentExpected


EvaluationCase = Annotated[ComparisonCase | AgentCase | DocumentCase, Field(discriminator="kind")]


class EvaluationDataset(FixtureModel):
    schema_version: Literal[1]
    dataset_id: Identifier
    documents: list[DocumentFixture] = Field(default_factory=list, max_length=30)
    cases: list[EvaluationCase] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_references(self):
        for ids in ([c.id for c in self.cases], [d.id for d in self.documents]):
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate case or document IDs.")
        documents = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in self.documents}
        chunks = {key: chunk_document(doc) for key, doc in documents.items()}
        for case in self.cases:
            if not isinstance(case, DocumentCase):
                continue
            if any(key not in documents for key in case.document_ids):
                raise ValueError("Selected document is not defined.")
            for hit in case.hits:
                if hit.document_id not in chunks or hit.chunk_index >= len(chunks[hit.document_id]):
                    raise ValueError("Hit references an unknown document or chunk.")
            for citation in case.expected.citations:
                if (citation.document_id not in case.document_ids
                        or documents[citation.document_id].text[citation.start_char:citation.end_char]
                        != citation.quote):
                    raise ValueError("Gold citation must match the selected normalized source.")
        return self


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON keys.")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Nonstandard JSON constant.")


def load_dataset(path: str | Path) -> EvaluationDataset:
    """Validate the complete suite before any case runs; never echo raw input."""
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_DATASET_BYTES + 1)
        if len(raw) > MAX_DATASET_BYTES:
            raise ValueError("Dataset too large.")
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
        return EvaluationDataset.model_validate(payload)
    except (OSError, ValueError, TypeError, RecursionError):
        raise EvaluationDataError("Could not load a valid evaluation dataset; check the file and schema.") from None


def _settings() -> Settings:
    # Supply every setting explicitly so process environment cannot select a provider.
    return Settings(app_env="test", llm_provider="mock", llm_model="",
                    llm_api_key=None, llm_timeout_seconds=30, _env_file=None)


def _check(checks: list[dict], name: str, actual, expected) -> None:
    checks.append({"name": name, "passed": actual == expected,
                   "expected": expected, "actual": actual})


def _agent_case(case: AgentCase, checks: list[dict]) -> None:
    expected = case.expected
    with TemporaryDirectory(prefix="careerpilot-eval-") as folder:
        store = MemoryStore(Path(folder) / "profiles.sqlite3")
        for profile in case.profiles:
            store.save_profile(profile)
        tracked = set(p.user_id for p in case.profiles)
        if case.user_id is not None:
            tracked.add(case.user_id)
        before = {key: store.get_profile(key) for key in tracked}
        database_before = store.database_path.read_bytes()
        kwargs = {"supplied_skills": case.supplied_skills}
        if case.user_id is not None:
            kwargs.update(memory_store=store, user_id=case.user_id, required_skills=case.required_skills)
        result, error = None, None
        with patch("careerpilot.planner.generate_text", return_value=case.planner_reply) as planner, \
                patch("careerpilot.agent.generate_text", return_value="Scripted advice; not evaluated.") as answer, \
                patch("careerpilot.execution.compare_skills", wraps=compare_skills) as tool:
            try:
                result = run_agent(_settings(), case.request, **kwargs)
            except Exception as exc:
                error = type(exc).__name__
            _check(checks, "error", error, expected.error)
            _check(checks, "result_present", result is not None, expected.error is None)
            _check(checks, "planner_calls", planner.call_count, expected.planner_calls)
            _check(checks, "answer_calls", answer.call_count, expected.answer_calls)
            _check(checks, "tool_calls", tool.call_count, expected.tool_calls)
        if result is not None:
            _check(checks, "status", result.execution.status, expected.status)
            _check(checks, "current_skills_source", result.current_skills_source, expected.current_skills_source)
            _check(checks, "used_saved_goal", result.used_saved_goal, expected.used_saved_goal)
            gold = expected.tool_result.model_dump() if expected.tool_result is not None else None
            _check(checks, "tool_result", result.execution.tool_result, gold)
            if result.execution.status == "needs_input":
                _check(checks, "clarification_present", bool(result.answer.strip()), True)
        _check(checks, "memory_file_unchanged", store.database_path.read_bytes() == database_before, True)
        reopened = MemoryStore(store.database_path)
        _check(checks, "profiles_unchanged", {key: reopened.get_profile(key) for key in tracked} == before, True)


def _document_case(case: DocumentCase, documents: dict[str, TextDocument], checks: list[dict]) -> None:
    hits = [SearchHit(chunk_document(documents[h.document_id])[h.chunk_index], h.similarity) for h in case.hits]
    retriever = Mock()
    retriever.retrieve.return_value = hits
    generator = Mock(return_value=case.model_reply)
    result, error = None, None
    try:
        result = run_document_agent(_settings(), case.question, retrieval_service=retriever,
                                    owner_id="evaluation-user", document_ids=case.document_ids,
                                    generator=generator)
    except Exception as exc:
        error = type(exc).__name__
    expected = case.expected
    _check(checks, "error", error, expected.error)
    _check(checks, "result_present", result is not None, expected.error is None)
    _check(checks, "retrieval_calls", retriever.retrieve.call_count, expected.retrieval_calls)
    _check(checks, "model_calls", generator.call_count, expected.model_calls)
    if retriever.retrieve.call_count:
        scope_ok = retriever.retrieve.call_args.args == ("evaluation-user", case.question) and \
            retriever.retrieve.call_args.kwargs == {
                "document_ids": list(dict.fromkeys(case.document_ids)), "top_k": MAX_PASSAGES,
                "min_similarity": None}
        _check(checks, "scope_forwarded", scope_ok, True)
    if result is None:
        return
    _check(checks, "status", result.status, expected.status)
    _check(checks, "reason", result.reason, expected.reason)
    _check(checks, "model_called", result.model_called, bool(expected.model_calls))
    _check(checks, "context_truncated", result.context_truncated, expected.context_truncated)
    observed = [{key: getattr(c, key) for key in CitationExpected.model_fields} for c in result.citations]
    _check(checks, "citations", observed, [c.model_dump() for c in expected.citations])
    integrity = True
    for citation in result.citations:
        doc = documents.get(citation.document_id)
        hit = next((h for h in hits if h.chunk.chunk_id == citation.chunk_id), None)
        integrity &= (doc is not None and hit is not None
                      and citation.document_id in case.document_ids
                      and citation.source_name == doc.source_name
                      and citation.content_sha256 == doc.content_sha256
                      and hit.chunk.start_char <= citation.start_char < citation.end_char <= hit.chunk.end_char
                      and doc.text[citation.start_char:citation.end_char] == citation.quote
                      and citation.similarity == hit.similarity
                      and citation.quote in result.answer)
    _check(checks, "citation_integrity", bool(integrity), True)


def run_evaluation(dataset: EvaluationDataset) -> dict:
    """Run all cases, preserving failures in the denominator; sequential only.

    Patches are confined to this offline harness. Do not run it concurrently
    with application requests in the same process. A failed check never stops
    later cases, and unexpected exceptions are reported by type, not message.
    """
    dataset = EvaluationDataset.model_validate(dataset.model_dump())
    canonical = json.dumps(dataset.model_dump(mode="json"), sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    documents = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in dataset.documents}
    results = []
    for case in dataset.cases:
        checks = []
        try:
            if isinstance(case, ComparisonCase):
                _check(checks, "tool_result", compare_skills(case.inputs), case.expected.model_dump())
            elif isinstance(case, AgentCase):
                _agent_case(case, checks)
            else:
                _document_case(case, documents, checks)
        except Exception as exc:
            _check(checks, "unexpected_error", type(exc).__name__, None)
        results.append({"id": case.id, "kind": case.kind,
                        "passed": bool(checks) and all(c["passed"] for c in checks), "checks": checks})

    def summary(rows):
        passed = sum(row["passed"] for row in rows)
        return {"total": len(rows), "passed": passed, "failed": len(rows) - passed,
                "pass_rate": passed / len(rows)}

    return {
        "report_schema_version": 1, "mode": "offline-scripted-contracts",
        "dataset_id": dataset.dataset_id, "dataset_sha256": sha256(canonical.encode()).hexdigest(),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "python_version": platform.python_version(),
        "limitations": ["Generation and document retrieval are scripted; no external requests are made.",
                        "Pass rate is contract compliance, not live model accuracy or retrieval quality.",
                        "Advice quality, semantic relevance and mock interview scoring are not evaluated."],
        "summary": summary(results),
        "by_kind": {kind: summary([r for r in results if r["kind"] == kind])
                    for kind in sorted({r["kind"] for r in results})},
        "cases": results,
    }

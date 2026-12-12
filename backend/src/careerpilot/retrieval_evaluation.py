"""Labelled source retrieval evaluation; no LLM calls or profile-memory access.

The CLI uses real local embeddings and PostgreSQL. Offline tests inject a test
service and must label their reports test-fixtures. Ranking is over chunks;
recall counts distinct labelled documents within those top-k chunks.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import math
from pathlib import Path
import platform
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field, StringConstraints, model_validator

from careerpilot.documents import TextDocument, chunk_document
from careerpilot.evaluation import (EvaluationDataError, FixtureModel, Identifier,
                                   MAX_DATASET_BYTES, _reject_constant, _unique_object)
from careerpilot.retrieval import RetrievalService
from careerpilot.vector_store import SearchHit


Rate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class RetrievalDocument(FixtureModel):
    id: Identifier
    text: Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class RetrievalQuestion(FixtureModel):
    id: Identifier
    question: Annotated[str, StringConstraints(min_length=1, max_length=2000)]
    relevant_document_ids: list[Identifier] = Field(max_length=20)
    rationale: Annotated[str, StringConstraints(min_length=1, max_length=1000)]


class RetrievalGates(FixtureModel):
    min_mean_recall: Rate
    min_hit_rate: Rate
    min_mrr: Rate


class RetrievalDataset(FixtureModel):
    schema_version: Literal[1]
    dataset_id: Identifier
    chunk_size: Annotated[int, Field(ge=100, le=1000)] = 700
    overlap: Annotated[int, Field(ge=0, le=200)] = 100
    documents: list[RetrievalDocument] = Field(min_length=2, max_length=30)
    questions: list[RetrievalQuestion] = Field(min_length=1, max_length=100)
    gates: RetrievalGates

    @model_validator(mode="after")
    def validate_labels(self):
        if self.overlap >= self.chunk_size:
            raise ValueError("Overlap must be smaller than chunk size.")
        for ids in ([d.id for d in self.documents], [q.id for q in self.questions]):
            if len(ids) != len(set(ids)):
                raise ValueError("Document and question IDs must be unique.")
        ids = {d.id for d in self.documents}
        for doc in self.documents:
            TextDocument(doc.id, doc.id + ".txt", doc.text)
        for question in self.questions:
            labels = question.relevant_document_ids
            if (not question.question.strip() or "\x00" in question.question
                    or len(labels) != len(set(labels)) or not set(labels) <= ids):
                raise ValueError("Invalid question or relevant-source labels.")
        if not any(q.relevant_document_ids for q in self.questions):
            raise ValueError("At least one answerable question is required.")
        return self


def load_retrieval_dataset(path: str | Path) -> RetrievalDataset:
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_DATASET_BYTES + 1)
        if len(raw) > MAX_DATASET_BYTES:
            raise ValueError("Dataset too large.")
        payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
        return RetrievalDataset.model_validate(payload)
    except (OSError, ValueError, TypeError, RecursionError):
        raise EvaluationDataError("Could not load a valid labelled retrieval dataset.") from None


def ranking_metrics(ranked_document_ids: list[str], relevant_document_ids: list[str], *, k: int) -> dict:
    """Recall is distinct relevant sources in top-k CHUNKS; RR uses chunk rank.

    Repeated chunks from one relevant document never inflate recall. Negative
    controls have no relevant sources, so all quality metrics are undefined.
    They are reported separately, never averaged as successes or zeros.
    """
    if type(k) is not int or not 1 <= k <= 20:
        raise ValueError("k must be an integer from 1 to 20.")
    for values in (ranked_document_ids, relevant_document_ids):
        if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
            raise ValueError("Document IDs must be lists of nonblank strings.")
    relevant = set(relevant_document_ids)
    ranked = ranked_document_ids[:k]
    found = set(ranked) & relevant
    if not relevant:
        return {"recall_at_k": None, "hit_at_k": None, "reciprocal_rank_at_k": None}
    first_rank = next((index for index, key in enumerate(ranked, 1) if key in relevant), None)
    return {"recall_at_k": len(found) / len(relevant), "hit_at_k": float(bool(found)),
            "reciprocal_rank_at_k": 1 / first_rank if first_rank else 0.0}


def _validate_hits(hits, documents: dict[str, TextDocument], dataset: RetrievalDataset,
                   selected: list[str], k: int, min_similarity: float | None) -> None:
    if not isinstance(hits, list) or len(hits) > k:
        raise ValueError("Retriever returned an invalid number of hits.")
    chunks = {chunk.chunk_id: chunk for doc in documents.values()
              for chunk in chunk_document(doc, chunk_size=dataset.chunk_size, overlap=dataset.overlap)}
    seen = set()
    previous = math.inf
    for hit in hits:
        if not isinstance(hit, SearchHit):
            raise ValueError("Retriever returned an invalid hit.")
        chunk, similarity = hit.chunk, hit.similarity
        if (chunk.document_id not in selected or chunk.chunk_id not in chunks
                or chunks[chunk.chunk_id] != chunk or chunk.chunk_id in seen):
            raise ValueError("Returned source is duplicated, out of scope or inconsistent.")
        if (isinstance(similarity, bool) or not isinstance(similarity, (int, float))
                or not math.isfinite(similarity) or not -1 <= similarity <= 1
                or similarity > previous
                or (min_similarity is not None and similarity < min_similarity)):
            raise ValueError("Returned similarities are invalid or incorrectly ordered.")
        seen.add(chunk.chunk_id)
        previous = similarity


def _versions() -> dict:
    result = {"python": platform.python_version()}
    for package in ("fastembed", "onnxruntime", "tokenizers", "psycopg"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = None
    return result


def run_retrieval_evaluation(dataset: RetrievalDataset, service: RetrievalService, *,
                             execution_mode: Literal["local-bge-pgvector", "test-fixtures"],
                             top_k: int = 3, min_similarity: float | None = None) -> dict:
    """Index/query an isolated corpus and clean up only attempted fixture writes.

    Each run creates fresh owners; there is no caller-selected owner or keep-data
    flag. Cleanup is attempted after indexing/query failures too. Registry rows
    shared with other documents are retained. Exceptions are recorded by type.
    """
    dataset = RetrievalDataset.model_validate(dataset.model_dump())
    ranking_metrics([], [], k=top_k)
    if execution_mode not in {"local-bge-pgvector", "test-fixtures"}:
        raise ValueError("Specify the actual execution mode.")
    if min_similarity is not None and (isinstance(min_similarity, bool)
            or not isinstance(min_similarity, (int, float)) or not math.isfinite(min_similarity)
            or not -1 <= min_similarity <= 1):
        raise ValueError("Similarity threshold must be finite and within [-1, 1].")

    token = uuid4().hex
    owner, other, empty = (f"phase5-eval-{token}-{suffix}" for suffix in ("main", "other", "empty"))
    documents = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in dataset.documents}
    ids = list(documents)
    # Same logical ID under another owner, but different source bytes.
    decoy = TextDocument(ids[0], "owner_control.txt",
                         "This source belongs only to the second evaluation owner. Marker violet-orbit.")
    store = service.store
    attempts, scope_checks, rows, errors, cleanup_errors = [], [], [], [], []
    spaces, inventory, stage = [], [], "initialize"

    def retrieve(who, question, selected, expected_docs, *, threshold=min_similarity):
        hits = service.retrieve(who, question, document_ids=selected, top_k=top_k,
                                min_similarity=threshold)
        _validate_hits(hits, expected_docs, dataset, selected, top_k, threshold)
        return hits

    def scope_check(name, fn):
        try:
            passed = bool(fn())
            scope_checks.append({"name": name, "passed": passed})
        except Exception as exc:
            scope_checks.append({"name": name, "passed": False, "error_type": type(exc).__name__})
            errors.append({"stage": "scope", "id": name, "error_type": type(exc).__name__})

    try:
        store.initialize()
        stage = "owner-preflight"
        # Check all owners before any writes; an unlikely collision must not delete data.
        if any(store.list_documents(who) for who in (owner, other, empty)):
            raise ValueError("Evaluation owner already exists.")
        stage = "index"
        for who, doc in [(owner, d) for d in documents.values()] + [(other, decoy)]:
            # Record before the call so cleanup also covers a write-then-error failure.
            attempts.append((who, doc.document_id))
            service.index_document(who, doc, chunk_size=dataset.chunk_size, overlap=dataset.overlap)
        stage = "inventory"
        inventory = store.list_documents(owner)
        expected_counts = {key: len(chunk_document(doc, chunk_size=dataset.chunk_size, overlap=dataset.overlap))
                           for key, doc in documents.items()}
        if (len(inventory) != len(ids) or {d.document_id for d in inventory} != set(ids)
                or any(d.content_sha256 != documents[d.document_id].content_sha256
                       or d.source_name != documents[d.document_id].source_name
                       or d.chunk_count != expected_counts[d.document_id] for d in inventory)):
            raise ValueError("Indexed corpus differs from dataset.")
        spaces = sorted({d.space_id for d in inventory})
        if len(spaces) != 1:
            raise ValueError("Corpus must use a single embedding space.")
        stage = "query"
        for question in dataset.questions:
            labels = question.relevant_document_ids
            row = {"id": question.id, "question": question.question,
                   "relevant_document_ids": labels, "negative_control": not labels}
            try:
                hits = retrieve(owner, question.question, ids, documents)
                row.update(status="ok", returned_count=len(hits),
                           max_similarity=max((h.similarity for h in hits), default=None),
                           hits=[{"document_id": h.chunk.document_id, "chunk_id": h.chunk.chunk_id,
                                  "start_char": h.chunk.start_char, "end_char": h.chunk.end_char,
                                  "content_sha256": h.chunk.content_sha256,
                                  "similarity": h.similarity} for h in hits])
                ranked = [h.chunk.document_id for h in hits]
            except Exception as exc:
                row.update(status="error", error_type=type(exc).__name__, hits=[],
                           returned_count=0, max_similarity=None)
                errors.append({"stage": "query", "id": question.id, "error_type": type(exc).__name__})
                ranked = []
            row["metrics"] = ranking_metrics(ranked, labels, k=top_k)
            rows.append(row)

        stage = "scope"
        # Scope controls use NO similarity threshold: a low score must not hide a filter leak.
        scope_check("selected_document_only", lambda: bool(retrieve(
            owner, dataset.questions[0].question, [ids[-1]], documents, threshold=None)))
        scope_check("other_owner_same_document_id", lambda: bool(retrieve(
            other, "Which source has marker violet-orbit?", [ids[0]], {ids[0]: decoy}, threshold=None)))
        scope_check("absent_owner_empty", lambda: not retrieve(
            empty, dataset.questions[0].question, ids, documents, threshold=None))
        scope_check("empty_selection_empty", lambda: not retrieve(
            owner, dataset.questions[0].question, [], documents, threshold=None))
        scope_check("unknown_document_empty", lambda: not retrieve(
            owner, dataset.questions[0].question, ["missing-" + token], documents, threshold=None))
    except Exception as exc:
        errors.append({"stage": stage, "error_type": type(exc).__name__})
    finally:
        for who, doc_id in reversed(attempts):
            try:
                store.delete_document(who, doc_id)
            except Exception as exc:
                cleanup_errors.append({"owner_id": who, "document_id": doc_id,
                                       "error_type": type(exc).__name__})
        for who in sorted({who for who, _ in attempts}):
            try:
                remaining = store.list_documents(who)
                if remaining:
                    cleanup_errors.append({"owner_id": who, "remaining_document_ids": [d.document_id for d in remaining]})
            except Exception as exc:
                cleanup_errors.append({"owner_id": who, "error_type": type(exc).__name__})

    answerable = [q for q in dataset.questions if q.relevant_document_ids]
    answered_rows = [r for r in rows if not r["negative_control"]]
    complete = len(rows) == len(dataset.questions)
    # Every labelled answerable question remains in the denominator, including errors.
    metrics = {name: sum(r["metrics"][key] for r in answered_rows) / len(answerable)
               for name, key in (("mean_recall_at_k", "recall_at_k"), ("hit_rate_at_k", "hit_at_k"),
                                 ("mrr_at_k", "reciprocal_rank_at_k"))} if complete else None
    gates = []
    if metrics is not None:
        for key, minimum in (("mean_recall_at_k", dataset.gates.min_mean_recall),
                             ("hit_rate_at_k", dataset.gates.min_hit_rate), ("mrr_at_k", dataset.gates.min_mrr)):
            gates.append({"metric": key, "actual": metrics[key], "minimum": minimum,
                          "passed": metrics[key] >= minimum})
    status = "error" if errors or cleanup_errors or not complete else (
        "passed" if all(g["passed"] for g in gates) and all(s["passed"] for s in scope_checks) else "failed")
    canonical = json.dumps(dataset.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {
        "report_schema_version": 1, "runner_version": "retrieval-eval-v1", "mode": execution_mode,
        "status": status, "dataset_id": dataset.dataset_id,
        "dataset_sha256": sha256(canonical.encode()).hexdigest(),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "runtime": _versions(),
        "embedding_space_ids": spaces,
        "configuration": {"top_k_chunks": top_k, "min_similarity": min_similarity,
                          "chunk_size": dataset.chunk_size, "overlap": dataset.overlap},
        "corpus": {"documents": len(documents), "indexed_chunks": sum(d.chunk_count for d in inventory)},
        "summary": {"answerable_questions": len(answerable),
                    "negative_controls": len(dataset.questions) - len(answerable),
                    "completed_questions": len(rows), "metrics": metrics, "quality_gates": gates},
        "scope_checks": scope_checks, "questions": rows, "errors": errors,
        "cleanup": {"status": "failed" if cleanup_errors else ("complete" if attempts else "not_needed"),
                    "attempted_documents": len(attempts), "errors": cleanup_errors},
        "limitations": ["Labels score source retrieval, not answer correctness or exact evidence coverage.",
                        "Negative controls are excluded from quality averages; similarity is not confidence.",
                        "Development gates on a small fictional corpus are not production accuracy guarantees.",
                        "No LLM calls, interview scoring or profile-memory operations occur."],
    }

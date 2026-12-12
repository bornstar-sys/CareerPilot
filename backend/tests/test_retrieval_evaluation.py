"""Metric arithmetic, isolation, failure accounting and real-CLI wiring."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from careerpilot.documents import TextDocument, chunk_document
from careerpilot.evaluation import EvaluationDataError
from careerpilot import retrieval_evaluation as module
from careerpilot.vector_store import SearchHit, StoredDocument


BACKEND = Path(__file__).resolve().parents[1]
DATASET = BACKEND / "evals/retrieval-v1.json"
SPACE = "a" * 64


@pytest.fixture
def dataset():
    return module.load_retrieval_dataset(DATASET)


class FixtureStore:
    def __init__(self):
        self.docs = {}
        self.deleted = []

    def initialize(self):
        pass

    def list_documents(self, owner):
        return [StoredDocument(key, doc.source_name, doc.content_sha256, SPACE, len(chunks))
                for (who, key), (doc, chunks) in self.docs.items() if who == owner]

    def delete_document(self, owner, doc_id):
        self.deleted.append((owner, doc_id))
        return self.docs.pop((owner, doc_id), None) is not None


class FixtureService:
    """Scripted hits for testing this harness, NOT a retrieval quality result."""
    def __init__(self, dataset):
        self.store = FixtureStore()
        self.labels = {q.question: q.relevant_document_ids for q in dataset.questions}

    def index_document(self, owner, document, *, chunk_size, overlap):
        chunks = chunk_document(document, chunk_size=chunk_size, overlap=overlap)
        self.store.docs[owner, document.document_id] = (document, chunks)
        return len(chunks)

    def retrieve(self, owner, question, *, document_ids, top_k, min_similarity):
        preferred = self.labels.get(question, [])
        candidates = [chunk for (who, key), (_, chunks) in self.store.docs.items()
                      if who == owner and key in document_ids for chunk in chunks]
        candidates.sort(key=lambda chunk: (chunk.document_id not in preferred, chunk.document_id, chunk.index))
        hits = [SearchHit(chunk, 0.95 - index * 0.05) for index, chunk in enumerate(candidates)]
        return [h for h in hits if min_similarity is None or h.similarity >= min_similarity][:top_k]


def run(dataset, service, **kwargs):
    return module.run_retrieval_evaluation(dataset, service, execution_mode="test-fixtures", **kwargs)


@pytest.mark.parametrize("ranked,relevant,k,recall,hit,rr", [
    (["a", "b"], ["a", "b"], 3, 1, 1, 1),
    (["noise", "a", "a", "b"], ["a", "b"], 3, 0.5, 1, 0.5),
    (["noise", "a", "a", "b"], ["a", "b"], 4, 1, 1, 0.5),
    (["noise", "other", "a"], ["a"], 3, 1, 1, 1 / 3),
    (["noise", "a"], ["a"], 1, 0, 0, 0),
    ([], ["a"], 3, 0, 0, 0),
    (["a"], [], 3, None, None, None),
    ([], [], 3, None, None, None),
], ids=["all-found", "duplicate-chunks", "chunk-rank", "rank-three", "cutoff", "no-hits", "negative-hits", "negative-empty"])
def test_metric_arithmetic(ranked, relevant, k, recall, hit, rr):
    assert module.ranking_metrics(ranked, relevant, k=k) == {
        "recall_at_k": recall, "hit_at_k": hit, "reciprocal_rank_at_k": rr}


@pytest.mark.parametrize("k", [0, 21, True, 1.5])
def test_invalid_k(k):
    with pytest.raises(ValueError):
        module.ranking_metrics([], [], k=k)


def test_fixture_pipeline_and_cleanup_preserve_other_data(dataset):
    service = FixtureService(dataset)
    keep = TextDocument("keep", "keep.txt", "Unrelated saved document.")
    service.index_document("real-user", keep, chunk_size=700, overlap=100)
    report = run(dataset, service)
    assert report["status"] == "passed"
    assert report["mode"] == "test-fixtures"
    assert report["summary"]["metrics"] == {"mean_recall_at_k": 1, "hit_rate_at_k": 1, "mrr_at_k": 1}
    assert report["summary"]["answerable_questions"] == 13
    assert report["summary"]["negative_controls"] == 3
    assert len(report["scope_checks"]) == 5
    assert all(check["passed"] for check in report["scope_checks"])
    assert report["cleanup"] == {"status": "complete", "attempted_documents": 9, "errors": []}
    assert list(service.store.docs) == [("real-user", "keep")]
    assert len(service.store.deleted) == 9
    negatives = [q for q in report["questions"] if q["negative_control"]]
    assert all(q["returned_count"] == 3 and q["metrics"]["recall_at_k"] is None for q in negatives)


def test_query_error_stays_in_denominator_and_does_not_stop_later_questions(dataset):
    service = FixtureService(dataset)
    original = service.retrieve

    def broken(owner, question, **kwargs):
        if question == dataset.questions[1].question:
            raise RuntimeError("private-database-password")
        return original(owner, question, **kwargs)

    service.retrieve = broken
    report = run(dataset, service)
    assert report["status"] == "error"
    assert report["summary"]["completed_questions"] == 16
    assert report["summary"]["metrics"]["hit_rate_at_k"] == pytest.approx(12 / 13)
    assert report["questions"][1]["metrics"]["recall_at_k"] == 0
    assert report["questions"][-1]["status"] == "ok"
    assert report["cleanup"]["status"] == "complete"
    assert "private-database-password" not in json.dumps(report)


def test_wrong_ranking_fails_quality_gate_without_infrastructure_error(dataset):
    service = FixtureService(dataset)
    for q in dataset.questions:
        service.labels[q.question] = [d.id for d in dataset.documents if d.id not in q.relevant_document_ids]
    report = run(dataset, service)
    assert report["status"] == "failed"
    assert report["summary"]["metrics"]["mean_recall_at_k"] == 0
    assert not report["errors"]
    assert not service.store.docs


def test_partial_index_write_failure_is_cleaned_up(dataset):
    service = FixtureService(dataset)
    original = service.index_document
    calls = 0

    def write_then_fail(*args, **kwargs):
        nonlocal calls
        calls += 1
        original(*args, **kwargs)
        if calls == 2:
            raise RuntimeError("private detail")

    service.index_document = write_then_fail
    report = run(dataset, service)
    assert report["status"] == "error"
    assert report["errors"] == [{"stage": "index", "error_type": "RuntimeError"}]
    assert report["summary"]["metrics"] is None
    assert report["cleanup"]["attempted_documents"] == 2
    assert not service.store.docs


def test_owner_collision_does_not_overwrite_or_delete(dataset, monkeypatch):
    monkeypatch.setattr(module, "uuid4", lambda: SimpleNamespace(hex="collision"))
    service = FixtureService(dataset)
    keep = TextDocument("keep", "keep.txt", "Preexisting data.")
    service.index_document("phase5-eval-collision-main", keep, chunk_size=700, overlap=100)
    before = dict(service.store.docs)
    report = run(dataset, service)
    assert report["status"] == "error"
    assert report["errors"][0]["stage"] == "owner-preflight"
    assert report["cleanup"]["status"] == "not_needed"
    assert service.store.docs == before
    assert not service.store.deleted


def test_cleanup_failure_is_not_hidden_and_other_deletes_continue(dataset):
    service = FixtureService(dataset)
    original = service.store.delete_document
    calls = 0

    def fail_one(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("private cleanup detail")
        return original(*args)

    service.store.delete_document = fail_one
    report = run(dataset, service)
    assert calls == 9
    assert report["status"] == "error"
    assert report["cleanup"]["status"] == "failed"
    assert report["cleanup"]["errors"][0]["owner_id"].startswith("phase5-eval-")
    assert len(service.store.docs) == 1
    assert "private cleanup detail" not in json.dumps(report)


@pytest.mark.parametrize("corruption", ["hash", "offset", "duplicate", "nan", "order", "other-owner"])
def test_bad_sources_fail_validation_and_are_cleaned(dataset, corruption):
    service = FixtureService(dataset)
    original = service.retrieve

    def corrupt(owner, question, **kwargs):
        hits = original(owner, question, **kwargs)
        if owner.endswith("-main") and len(hits) >= 2:
            first = hits[0]
            if corruption == "hash":
                hits[0] = replace(first, chunk=replace(first.chunk, content_sha256="0" * 64))
            elif corruption == "offset":
                hits[0] = replace(first, chunk=replace(first.chunk, end_char=2))
            elif corruption == "duplicate":
                hits[1] = first
            elif corruption == "nan":
                hits[0] = replace(first, similarity=float("nan"))
            elif corruption == "order":
                hits.reverse()
            elif corruption == "other-owner":
                foreign = TextDocument(first.chunk.document_id, "foreign.txt", "Other owner's private content.")
                hits[0] = SearchHit(chunk_document(foreign)[0], 0.99)
        return hits

    service.retrieve = corrupt
    report = run(dataset, service)
    assert report["status"] == "error"
    assert report["questions"][0]["status"] == "error"
    assert report["cleanup"]["status"] == "complete"
    assert not service.store.docs


def test_scope_checks_ignore_quality_cutoff(dataset):
    report = run(dataset, FixtureService(dataset), min_similarity=1.0)
    assert report["status"] == "failed"
    assert report["summary"]["metrics"]["hit_rate_at_k"] == 0
    assert all(check["passed"] for check in report["scope_checks"])


@pytest.mark.parametrize("mutation", ["unknown-label", "duplicate-question", "no-positives", "empty-corpus", "bad-overlap", "bad-gate"])
def test_dataset_validation(tmp_path, dataset, mutation):
    payload = dataset.model_dump(mode="json")
    if mutation == "unknown-label":
        payload["questions"][0]["relevant_document_ids"] = ["missing"]
    elif mutation == "duplicate-question":
        payload["questions"].append(payload["questions"][0])
    elif mutation == "no-positives":
        for question in payload["questions"]:
            question["relevant_document_ids"] = []
    elif mutation == "empty-corpus":
        payload["documents"] = []
    elif mutation == "bad-overlap":
        payload["chunk_size"], payload["overlap"] = 100, 100
    elif mutation == "bad-gate":
        payload["gates"]["min_mrr"] = 2.0
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(EvaluationDataError):
        module.load_retrieval_dataset(path)


def test_dataset_hash_and_fresh_owner_ids(dataset):
    service = FixtureService(dataset)
    first = run(dataset, service)
    old_owners = {owner for owner, _ in service.store.deleted}
    service.store.deleted.clear()
    second = run(dataset, service)
    assert first["dataset_sha256"] == second["dataset_sha256"]
    assert not old_owners & {owner for owner, _ in service.store.deleted}


def load_cli():
    spec = importlib.util.spec_from_file_location("evaluate_retrieval_cli", BACKEND / "scripts/evaluate_retrieval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("error", 2)])
def test_cli_modes_exit_codes_and_report(tmp_path, monkeypatch, dataset, status, code):
    cli = load_cli()
    report = run(dataset, FixtureService(dataset))
    report["status"] = status
    settings = object()
    monkeypatch.setattr(cli, "load_database_settings", Mock(return_value=settings))
    store, embedder = object(), object()
    store_factory = Mock(return_value=store)
    embedder_factory = Mock(return_value=embedder)
    runner = Mock(return_value=report)
    monkeypatch.setattr(cli, "PostgresVectorStore", store_factory)
    monkeypatch.setattr(cli, "LocalEmbedder", embedder_factory)
    monkeypatch.setattr(cli, "run_retrieval_evaluation", runner)
    path = tmp_path / "report.json"
    assert cli.main(["--output", str(path)]) == code
    assert json.loads(path.read_text())["status"] == status
    store_factory.assert_called_once_with(settings)
    embedder_factory.assert_called_once_with(cache_dir=None, local_files_only=True)
    assert runner.call_args.kwargs == {"execution_mode": "local-bge-pgvector", "top_k": 3, "min_similarity": None}
    assert runner.call_args.args[1].store is store
    assert runner.call_args.args[1].embedder is embedder


def test_existing_report_stops_before_database_setup(tmp_path, monkeypatch):
    cli = load_cli()
    db = Mock(side_effect=AssertionError("Should not read configuration"))
    monkeypatch.setattr(cli, "load_database_settings", db)
    path = tmp_path / "existing.json"
    path.write_text("keep me")
    assert cli.main(["--output", str(path)]) == 2
    assert path.read_text() == "keep me"
    db.assert_not_called()


def test_configuration_failure_is_sanitized(monkeypatch, capsys):
    cli = load_cli()
    monkeypatch.setattr(cli, "load_database_settings", Mock(side_effect=ValueError("private-password")))
    assert cli.main([]) == 2
    assert "private-password" not in str(capsys.readouterr())


def test_nonfinite_threshold_rejected_before_database(monkeypatch):
    cli = load_cli()
    db = Mock()
    monkeypatch.setattr(cli, "load_database_settings", db)
    with pytest.raises(SystemExit) as error:
        cli.main(["--min-similarity", "nan"])
    assert error.value.code == 2
    db.assert_not_called()

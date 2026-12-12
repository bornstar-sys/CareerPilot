"""Opt-in real pgvector harness checks with synthetic embeddings, never downloads.

These test orchestration/SQL/cleanup, not BGE semantic retrieval quality.
"""
from hashlib import sha256
import os
from pathlib import Path
from uuid import uuid4

import pytest

from careerpilot.database import load_database_settings
from careerpilot.documents import TextDocument
from careerpilot.embeddings import DIMENSIONS, LocalEmbedder, QUERY_PREFIX
from careerpilot.retrieval import RetrievalService
from careerpilot.retrieval_evaluation import load_retrieval_dataset, run_retrieval_evaluation
from careerpilot.vector_store import PostgresVectorStore


pytestmark = pytest.mark.skipif(os.environ.get("CAREERPILOT_RUN_DB_TESTS") != "1",
                              reason="Set CAREERPILOT_RUN_DB_TESTS=1 for local PostgreSQL tests.")


class BasisBackend:
    max_tokens = 512
    space_id = sha256(b"careerpilot-retrieval-eval-synthetic-v1").hexdigest()

    def __init__(self, dataset):
        index = {d.id: i for i, d in enumerate(dataset.documents)}
        self.coordinates = {d.text: [index[d.id]] for d in dataset.documents}
        self.coordinates.update({QUERY_PREFIX + q.question: [index[key] for key in q.relevant_document_ids]
                                 for q in dataset.questions})

    def count_tokens(self, text):
        return len(text.split()) + 2

    def embed(self, texts):
        for text in texts:
            values = [0.0] * DIMENSIONS
            for index in self.coordinates.get(text, []) or [DIMENSIONS - 1]:
                values[index] = 1.0
            yield values


class TrackingStore(PostgresVectorStore):
    def __init__(self, settings):
        super().__init__(settings)
        self.attempted = []
        self.fail_after_second_write = False

    def replace_document(self, owner, document, embedded, **kwargs):
        self.attempted.append((owner, document.document_id))
        count = super().replace_document(owner, document, embedded, **kwargs)
        if self.fail_after_second_write and len(self.attempted) == 2:
            raise RuntimeError("Injected failure after committed write")
        return count


@pytest.fixture
def setup():
    backend = Path(__file__).resolve().parents[1]
    dataset = load_retrieval_dataset(backend / "evals/retrieval-v1.json")
    default = backend.parent / "infra/postgres/.env"
    store = TrackingStore(load_database_settings(os.environ.get("CAREERPILOT_DB_ENV", str(default))))
    store.initialize()
    service = RetrievalService(store, LocalEmbedder(backend=BasisBackend(dataset)))
    try:
        yield dataset, service
    finally:
        # Test teardown also covers evaluator regressions, scoped to recorded writes.
        for owner, doc_id in store.attempted:
            store.delete_document(owner, doc_id)


def test_real_database_harness_preserves_other_owner_and_removes_fixtures(setup):
    dataset, service = setup
    unrelated = "test-outside-eval-" + uuid4().hex
    service.index_document(unrelated, TextDocument("keep", "keep.txt", "Unrelated synthetic test data."))
    before = service.store.list_documents(unrelated)
    report = run_retrieval_evaluation(dataset, service, execution_mode="test-fixtures")
    assert report["status"] == "passed", report["errors"]
    assert report["cleanup"]["status"] == "complete"
    assert service.store.list_documents(unrelated) == before
    for owner, _ in service.store.attempted:
        if owner != unrelated:
            assert service.store.list_documents(owner) == []


def test_real_database_partial_run_cleanup(setup):
    dataset, service = setup
    service.store.fail_after_second_write = True
    report = run_retrieval_evaluation(dataset, service, execution_mode="test-fixtures")
    assert report["status"] == "error"
    assert report["errors"] == [{"stage": "index", "error_type": "RuntimeError"}]
    assert report["cleanup"]["status"] == "complete"
    assert report["cleanup"]["attempted_documents"] == 2
    for owner, _ in service.store.attempted:
        assert service.store.list_documents(owner) == []

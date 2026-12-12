"""Check the evaluator's ability to find failures, not only its happy path."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

import careerpilot.agent as agent_module
import careerpilot.evaluation as evaluation
from careerpilot.memory import UserProfile


BACKEND = Path(__file__).resolve().parents[1]
DATASET = BACKEND / "evals" / "contracts-v1.json"


@pytest.fixture
def dataset():
    return evaluation.load_dataset(DATASET)


def subset(dataset, *ids):
    payload = dataset.model_dump()
    payload["cases"] = [case for case in payload["cases"] if case["id"] in ids]
    return evaluation.EvaluationDataset.model_validate(payload)


def failed_names(report):
    return {check["name"] for case in report["cases"] for check in case["checks"] if not check["passed"]}


def test_shipped_suite_runs_without_network_models_or_real_database(dataset, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("External dependency was used")
    monkeypatch.setenv("CAREERPILOT_LLM_PROVIDER", "invalid-environment-provider")
    monkeypatch.setenv("CAREERPILOT_LLM_TIMEOUT_SECONDS", "invalid-environment-timeout")
    with patch("socket.socket.connect", forbidden), \
            patch("careerpilot.llm.Groq", forbidden), \
            patch("groq.Groq", forbidden), \
            patch("careerpilot.embeddings.LocalEmbedder._get_backend", forbidden), \
            patch("careerpilot.vector_store.PostgresVectorStore.__init__", forbidden):
        report = evaluation.run_evaluation(dataset)
    assert report["summary"] == dict(total=26, passed=26, failed=0, pass_rate=1.0)
    assert {key: value["total"] for key, value in report["by_kind"].items()} == {
        "agent": 8, "comparison": 6, "document": 12}
    assert report["mode"] == "offline-scripted-contracts"
    assert report["limitations"]


def test_wrong_tool_result_fails_and_later_cases_still_run(dataset):
    suite = subset(dataset, "partial-match", "empty-selection")
    with patch.object(evaluation, "compare_skills", return_value={"matched_skills": ["invented"]}):
        report = evaluation.run_evaluation(suite)
    assert report["summary"] == dict(total=2, passed=1, failed=1, pass_rate=0.5)
    assert report["cases"][1]["passed"]
    assert "tool_result" in failed_names(report)


def test_unexpected_exception_is_failure_without_message_leak(dataset):
    with patch.object(evaluation, "compare_skills", side_effect=RuntimeError("private-token-123")):
        report = evaluation.run_evaluation(subset(dataset, "partial-match", "empty-selection"))
    assert report["summary"]["failed"] == 1
    assert report["cases"][1]["passed"]
    assert "private-token-123" not in json.dumps(report)
    assert "RuntimeError" in json.dumps(report)


@pytest.mark.parametrize("case_id,target", [
    ("unknown-current-skills", "run_agent"), ("empty-selection", "run_document_agent"),
])
def test_missing_result_cannot_pass_zero_call_case(dataset, case_id, target):
    with patch.object(evaluation, target, return_value=None):
        report = evaluation.run_evaluation(subset(dataset, case_id))
    assert "result_present" in failed_names(report)


def test_extra_generation_call_is_detected(dataset):
    original = evaluation.run_agent

    def extra_call(settings, request, **kwargs):
        agent_module.generate_text(settings, "Unexpected generation")
        return original(settings, request, **kwargs)

    with patch.object(evaluation, "run_agent", extra_call):
        report = evaluation.run_evaluation(subset(dataset, "saved-profile-reuse"))
    assert "answer_calls" in failed_names(report)


@pytest.mark.parametrize("written_id", ["alice", "unexpected-user"])
def test_profile_write_is_detected(dataset, written_id):
    original = evaluation.run_agent

    def writes_profile(settings, request, **kwargs):
        result = original(settings, request, **kwargs)
        kwargs["memory_store"].save_profile(UserProfile(user_id=written_id, current_skills=["Invented"]))
        return result

    with patch.object(evaluation, "run_agent", writes_profile):
        report = evaluation.run_evaluation(subset(dataset, "explicit-override"))
    assert "memory_file_unchanged" in failed_names(report)
    if written_id == "alice":
        assert "profiles_unchanged" in failed_names(report)


def test_wrong_citation_hash_fails_independent_integrity_check(dataset):
    original = evaluation.run_document_agent

    def forges_hash(*args, **kwargs):
        result = original(*args, **kwargs)
        return replace(result, citations=(replace(result.citations[0], content_sha256="0" * 64),))

    with patch.object(evaluation, "run_document_agent", forges_hash):
        report = evaluation.run_evaluation(subset(dataset, "exact-citation"))
    assert "citation_integrity" in failed_names(report)


def test_changed_quote_is_reported_against_gold(dataset):
    original = evaluation.run_document_agent

    def wrong_quote(*args, **kwargs):
        result = original(*args, **kwargs)
        return replace(result, citations=(replace(result.citations[0], quote="Altered quotation"),))

    with patch.object(evaluation, "run_document_agent", wrong_quote):
        report = evaluation.run_evaluation(subset(dataset, "exact-citation"))
    assert {"citations", "citation_integrity"} <= failed_names(report)


def test_runs_are_isolated_and_preserve_input_and_patch_targets(dataset):
    before = dataset.model_dump_json()
    generator = agent_module.generate_text
    first = evaluation.run_evaluation(dataset)
    second = evaluation.run_evaluation(dataset)
    assert first["cases"] == second["cases"]
    assert first["dataset_sha256"] == second["dataset_sha256"]
    assert dataset.model_dump_json() == before
    assert agent_module.generate_text is generator


def test_report_hash_is_canonical_and_changes_with_gold(tmp_path, dataset):
    source = dataset.model_dump(mode="json")
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(source, sort_keys=True), encoding="utf-8")
    first = evaluation.run_evaluation(evaluation.load_dataset(path))
    assert first["dataset_sha256"] == evaluation.run_evaluation(dataset)["dataset_sha256"]
    source["cases"][0]["expected"] = dict(matched_skills=[], missing_skills=["Kotlin", "Room", "REST API"], matched_count=0, required_count=3)
    path.write_text(json.dumps(source), encoding="utf-8")
    second = evaluation.run_evaluation(evaluation.load_dataset(path))
    assert second["dataset_sha256"] != first["dataset_sha256"]
    assert second["summary"]["failed"] == 1


@pytest.mark.parametrize("mutation", [
    "empty", "duplicate-id", "duplicate-document", "unknown-kind", "extra-key", "bad-version",
    "bad-reference", "bad-gold-quote", "bad-gold-count", "too-many-cases", "duplicate-profile",
], ids=lambda name: name)
def test_bad_dataset_rejected_before_execution(tmp_path, dataset, mutation):
    payload = dataset.model_dump(mode="json")
    if mutation == "empty":
        payload["cases"] = []
    elif mutation == "duplicate-id":
        payload["cases"].append(payload["cases"][0])
    elif mutation == "duplicate-document":
        payload["documents"].append(payload["documents"][0])
    elif mutation == "unknown-kind":
        payload["cases"][0]["kind"] = "live"
    elif mutation == "extra-key":
        payload["paid_fallback"] = True
    elif mutation == "bad-version":
        payload["schema_version"] = 2
    elif mutation == "bad-reference":
        payload["cases"][-1]["hits"][0]["document_id"] = "missing"
    elif mutation == "bad-gold-quote":
        payload["cases"][-1]["expected"]["citations"][0]["quote"] = "invented"
    elif mutation == "bad-gold-count":
        payload["cases"][0]["expected"]["matched_count"] = 25
    elif mutation == "too-many-cases":
        payload["cases"] = payload["cases"] * 4
    elif mutation == "duplicate-profile":
        payload["cases"][6]["profiles"] *= 2
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(evaluation.EvaluationDataError, match="valid evaluation dataset"):
        evaluation.load_dataset(path)


@pytest.mark.parametrize("raw", [b'{"schema_version":1,"schema_version":1}', b'{"x":NaN}', b'\xff', b'[]'],
                         ids=["duplicate-key", "nan", "invalid-utf8", "not-object"])
def test_bad_json_is_controlled(tmp_path, raw):
    path = tmp_path / "bad.json"
    path.write_bytes(raw)
    with pytest.raises(evaluation.EvaluationDataError):
        evaluation.load_dataset(path)


def test_large_or_missing_file_is_controlled(tmp_path):
    path = tmp_path / "large.json"
    with pytest.raises(evaluation.EvaluationDataError):
        evaluation.load_dataset(path)
    path.write_bytes(b" " * (evaluation.MAX_DATASET_BYTES + 1))
    with pytest.raises(evaluation.EvaluationDataError):
        evaluation.load_dataset(path)


def cli(tmp_path, *args):
    env = dict(os.environ, PYTHONPATH=str(BACKEND / "src"))
    return subprocess.run([sys.executable, str(BACKEND / "scripts" / "evaluate.py"), *map(str, args)],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)


def test_cli_from_other_directory_writes_report_and_refuses_overwrite(tmp_path):
    path = tmp_path / "reports" / "result.json"
    completed = cli(tmp_path, "--output", path)
    assert completed.returncode == 0, completed.stderr
    before = path.read_bytes()
    assert json.loads(before)["summary"]["passed"] == 26
    assert "not a live model benchmark" in completed.stdout
    again = cli(tmp_path, "--output", path)
    assert again.returncode == 2
    assert "already exists" in again.stderr
    assert path.read_bytes() == before


def test_cli_failed_gold_returns_one_and_saves_failure(tmp_path, dataset):
    payload = subset(dataset, "partial-match").model_dump(mode="json")
    payload["cases"][0]["expected"] = dict(matched_skills=[], missing_skills=["Kotlin", "Room", "REST API"], matched_count=0, required_count=3)
    path, output = tmp_path / "suite.json", tmp_path / "report.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    completed = cli(tmp_path, "--dataset", path, "--output", output)
    assert completed.returncode == 1
    assert "FAIL partial-match: tool_result" in completed.stdout
    assert json.loads(output.read_text())["summary"]["failed"] == 1


def test_cli_bad_input_returns_two_and_does_not_write_report(tmp_path):
    output = tmp_path / "report.json"
    completed = cli(tmp_path, "--dataset", tmp_path / "absent.json", "--output", output)
    assert completed.returncode == 2
    assert not output.exists()
    assert "Traceback" not in completed.stderr

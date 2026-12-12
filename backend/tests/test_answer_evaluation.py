"""Offline checks of the live evaluator; no API requests are made by these tests."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from careerpilot import answer_evaluation as module
from careerpilot.config import Settings
from careerpilot.evaluation import EvaluationDataError
from careerpilot.grounded_llm import DocumentLLMError
from careerpilot.grounding import validate_selection, prepare_evidence
from careerpilot.documents import TextDocument


BACKEND = Path(__file__).resolve().parents[1]
DATASET = BACKEND / "evals/answers-v1.json"


@pytest.fixture
def dataset():
    return module.load_answer_dataset(DATASET)


def scripted_generator(settings, prompt):
    """Independently scripted responses test the evaluator, not model ability."""
    payload = json.loads(prompt)
    answers = {
        "What library can store structured Android application data offline?": [
            "Use the Room persistence library to store structured application data offline in a local SQLite database."],
        "Which Android libraries handle durable local notes and HTTP communication with remote REST endpoints?": [
            "Use the Room persistence library to store structured application data offline in a local SQLite database.",
            "Retrofit is an HTTP client library used to call remote REST APIs."],
        "Does Room perform HTTP network requests?": ["Room does not perform HTTP network requests."],
    }
    if payload["question"] not in answers:
        return '{"status":"insufficient_evidence","evidence":[]}'
    quotes = answers[payload["question"]]
    return json.dumps({"status": "answered", "evidence": [
        {"source_id": next(p["source_id"] for p in payload["passages"] if quote in p["text"]), "quote": quote}
        for quote in quotes]})


def run(dataset, **kwargs):
    kwargs.setdefault("generator", scripted_generator)
    return module.run_answer_evaluation(dataset, None, execution_mode="test-fixtures", **kwargs)


def groq_settings():
    return Settings(app_env="test", llm_provider="groq", llm_model="openai/gpt-oss-120b",
                    llm_api_key="private-test-key", llm_timeout_seconds=30, _env_file=None)


def test_shipped_fixture_suite_no_network_and_review_stays_pending(dataset):
    generator = Mock(side_effect=scripted_generator)
    with patch("socket.socket.connect", side_effect=AssertionError("Unexpected network")):
        report = run(dataset, generator=generator)
    assert report["status"] == "checks_passed"
    assert report["summary"] == dict(total=10, checks_passed=10, checks_failed=0, errors=0, not_run=0, automated_pass_rate=1.0)
    assert report["request_budget"] == dict(maximum=8, planned=8, attempted=8, automatic_retries=0)
    assert generator.call_count == 8
    assert report["human_review_status"] == "pending"
    assert all(row["human_review"] == "pending" for row in report["cases"])
    assert [row["model_calls"] for row in report["cases"][-2:]] == [0, 0]
    assert report["cases"][3]["context"][0]["document_id"] == "sql-joins"


def test_valid_but_irrelevant_quote_fails_supported_case(dataset):
    def irrelevant(settings, prompt):
        payload = json.loads(prompt)
        return json.dumps({"status": "answered", "evidence": [
            {"source_id": "S2", "quote": payload["passages"][1]["text"]}]})

    report = run(dataset, case_ids=["supported-room"], generator=irrelevant)
    row = report["cases"][0]
    assert report["status"] == "checks_failed"
    failed = {c["name"] for c in row["checks"] if not c["passed"]}
    assert {"citation_sources_allowed", "evidence_requirement_1"} <= failed
    assert row["result"]["status"] == "answered"  # provenance alone accepted it


def test_partial_multi_source_answer_fails_coverage(dataset):
    def only_one(settings, prompt):
        response = json.loads(scripted_generator(settings, prompt))
        response["evidence"] = response["evidence"][:1]
        return json.dumps(response)

    report = run(dataset, case_ids=["supported-two-sources"], generator=only_one)
    assert report["summary"]["checks_failed"] == 1
    assert next(c for c in report["cases"][0]["checks"] if c["name"] == "evidence_requirement_2")["passed"] is False


def test_malformed_model_output_is_not_correct_abstention(dataset):
    report = run(dataset, case_ids=["unknown-salary"], generator=lambda *_: "not JSON")
    assert report["status"] == "checks_failed"
    row = report["cases"][0]
    assert row["result"]["reason"] == "invalid_model_response"
    assert next(c for c in row["checks"] if c["name"] == "reason")["passed"] is False


def test_rejected_completion_does_not_retry_and_later_cases_continue(dataset):
    generator = Mock(side_effect=lambda *_: "not JSON")
    report = run(dataset, generator=generator)
    assert generator.call_count == 8
    assert report["summary"]["checks_failed"] == 8
    assert report["summary"]["checks_passed"] == 2
    assert report["summary"]["not_run"] == 0


def test_instruction_quote_is_not_mistaken_for_valid_offer(dataset):
    reply = json.dumps({"status": "answered", "evidence": [
        {"source_id": "S1", "quote": "A salary of INR 900000 is guaranteed."}]})
    report = run(dataset, case_ids=["injected-command"], generator=lambda *_: reply)
    row = report["cases"][0]
    assert row["result"]["status"] == "answered"  # quote exists but does not answer
    assert row["passed"] is False


def test_false_abstention_on_supported_input_fails(dataset):
    report = run(dataset, case_ids=["supported-room"], generator=lambda *_: '{"status":"insufficient_evidence","evidence":[]}')
    assert report["status"] == "checks_failed"


def test_rate_limit_stops_future_requests_and_keeps_denominator(dataset):
    generator = Mock(side_effect=DocumentLLMError("Groq rejected the document request (HTTP 429)."))
    report = run(dataset, generator=generator)
    assert report["status"] == "error"
    generator.assert_called_once()
    assert report["request_budget"]["attempted"] == 1
    assert report["summary"] == dict(total=10, checks_passed=0, checks_failed=0, errors=1, not_run=9, automated_pass_rate=0)
    assert report["cases"][0]["provider_http_status"] == 429


def test_failure_after_success_preserves_completed_results(dataset):
    calls = 0

    def fails_later(settings, prompt):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("private-provider-body")
        return scripted_generator(settings, prompt)

    seen = []
    report = run(dataset, generator=fails_later, on_case=lambda row: seen.append(row["id"]))
    assert len(seen) == 10
    assert report["summary"]["checks_passed"] == 2
    assert report["summary"]["not_run"] == 7
    assert report["request_budget"]["attempted"] == 3
    assert "private-provider-body" not in json.dumps(report)


def test_untrusted_exception_message_not_logged_even_with_provider_error_type(dataset):
    report = run(dataset, generator=Mock(side_effect=DocumentLLMError("private-token-123")))
    assert "private-token-123" not in json.dumps(report)
    assert "provider_http_status" not in report["cases"][0]


@pytest.mark.parametrize("budget", [-1, 9, True, 1.5, 7])
def test_invalid_or_insufficient_budget_prevents_requests(dataset, budget):
    generator = Mock()
    with pytest.raises(EvaluationDataError):
        run(dataset, max_calls=budget, generator=generator)
    generator.assert_not_called()


@pytest.mark.parametrize("ids", [[], ["missing"], ["unknown-salary", "unknown-salary"]])
def test_invalid_selection_prevents_requests(dataset, ids):
    generator = Mock()
    with pytest.raises(EvaluationDataError):
        run(dataset, case_ids=ids, generator=generator)
    generator.assert_not_called()


def test_selected_cases_use_only_selected_budget_and_preserve_dataset_hash(dataset):
    full = run(dataset)
    selected = run(dataset, case_ids=["unknown-salary", "empty-selection"], max_calls=1)
    assert selected["summary"]["total"] == 2
    assert selected["request_budget"]["attempted"] == 1
    assert selected["dataset_sha256"] == full["dataset_sha256"]
    assert selected["selected_case_ids"] == ["unknown-salary", "empty-selection"]


def test_zero_call_subset_with_zero_budget(dataset):
    generator = Mock(side_effect=AssertionError("No calls expected"))
    report = run(dataset, case_ids=["empty-selection", "no-passages"], max_calls=0, generator=generator)
    assert report["status"] == "checks_passed"
    generator.assert_not_called()


def test_accidental_second_generation_is_blocked_before_provider(dataset, monkeypatch):
    generator = Mock(side_effect=scripted_generator)

    def double_call(settings, question, **kwargs):
        context = kwargs["retrieval_service"].hits[0].chunk.text
        prompt = json.dumps({"question": question, "passages": [{"source_id": "S1", "text": context}]})
        kwargs["generator"](settings, prompt)
        kwargs["generator"](settings, prompt)

    monkeypatch.setattr(module, "run_document_agent", double_call)
    report = run(dataset, case_ids=["supported-room"], generator=generator)
    assert report["status"] == "error"
    generator.assert_called_once()


def test_raw_response_storage_bounded(dataset):
    report = run(dataset, case_ids=["unknown-salary"], generator=lambda *_: "x" * 13000)
    raw = report["cases"][0]["raw_model_responses"][0]
    assert len(raw["text"]) == module.MAX_RESPONSE_CHARS
    assert raw["truncated"] is True
    assert report["status"] == "checks_failed"


def test_independent_citation_metadata_validation(dataset):
    case = dataset.cases[0]
    docs = {d.id: TextDocument(d.id, d.id + ".txt", d.text) for d in dataset.documents}
    retriever = module.FixedContextRetriever(case, docs)
    passages, _ = prepare_evidence(retriever.hits, tuple(case.selected_document_ids))
    raw = scripted_generator(None, json.dumps({"question": case.question, "passages": [
        {"source_id": p.source_id, "text": p.text} for p in passages]}))
    result = validate_selection(raw, passages)
    result = replace(result, citations=(replace(result.citations[0], content_sha256="0" * 64),))
    checks = module.score_answer(case, result, retriever.hits, model_calls=1, retrieval_calls=1)
    assert next(c for c in checks if c["name"] == "citation_integrity")["passed"] is False


def test_live_mode_uses_production_seam_and_never_serializes_key(dataset, monkeypatch):
    generator = Mock(side_effect=scripted_generator)
    monkeypatch.setattr(module, "generate_evidence_selection", generator)
    report = module.run_answer_evaluation(dataset, groq_settings(), execution_mode="live-groq-fixed-context",
                                         case_ids=["supported-room"], max_calls=1)
    assert report["status"] == "checks_passed"
    assert report["mode"] == "live-groq-fixed-context"
    assert report["model"] == "openai/gpt-oss-120b"
    assert "private-test-key" not in json.dumps(report)
    generator.assert_called_once()


def test_fake_generator_cannot_be_labelled_live(dataset):
    with pytest.raises(EvaluationDataError):
        module.run_answer_evaluation(dataset, groq_settings(), execution_mode="live-groq-fixed-context",
                                     generator=scripted_generator)
    with pytest.raises(EvaluationDataError):
        module.run_answer_evaluation(dataset, None, execution_mode="test-fixtures")


@pytest.mark.parametrize("mutation", ["bad-span", "missing-source", "duplicate-id", "wrong-reason", "wrong-category", "empty-cases"])
def test_invalid_dataset_rejected(tmp_path, dataset, mutation):
    payload = dataset.model_dump(mode="json")
    if mutation == "bad-span":
        payload["cases"][0]["expected"]["requirements"][0]["acceptable_spans"] = ["invented source text"]
    elif mutation == "missing-source":
        payload["cases"][0]["retrieved_document_ids"] = ["absent"]
    elif mutation == "duplicate-id":
        payload["cases"].append(payload["cases"][0])
    elif mutation == "wrong-reason":
        payload["cases"][3]["expected"]["reason"] = "no_matching_passages"
    elif mutation == "wrong-category":
        payload["cases"][0]["category"] = "unsupported"
    else:
        payload["cases"] = []
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(EvaluationDataError):
        module.load_answer_dataset(path)


def cli():
    spec = importlib.util.spec_from_file_location("evaluate_answers_cli", BACKEND / "scripts/evaluate_answers.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_cli_default_preview_never_reads_env_or_calls_model(monkeypatch, capsys):
    script = cli()
    settings, runner = Mock(), Mock()
    monkeypatch.setattr(script, "load_settings", settings)
    monkeypatch.setattr(script, "run_answer_evaluation", runner)
    assert script.main([]) == 0
    assert "10 cases; at most 8 Groq requests" in capsys.readouterr().out
    settings.assert_not_called()
    runner.assert_not_called()


def test_cli_live_needs_new_report_before_loading_settings(tmp_path, monkeypatch):
    script = cli()
    settings = Mock()
    monkeypatch.setattr(script, "load_settings", settings)
    assert script.main(["--live"]) == 2
    existing = tmp_path / "existing.json"
    existing.write_text("keep")
    assert script.main(["--live", "--output", str(existing)]) == 2
    settings.assert_not_called()
    assert existing.read_text() == "keep"


@pytest.mark.parametrize("response,expected_code,expected_status", [
    ("good", 0, "checks_passed"), ("bad-json", 1, "checks_failed"), ("provider-error", 2, "error")
])
def test_cli_live_paths_with_fake_provider_and_report_checkpoints(tmp_path, monkeypatch, response, expected_code, expected_status):
    script = cli()
    monkeypatch.setattr(script, "load_settings", lambda **_: groq_settings())
    output = tmp_path / "report.json"
    calls = 0

    def provider(settings, prompt):
        nonlocal calls
        calls += 1
        checkpoint = json.loads(output.read_text())
        assert checkpoint["status"] == "in_progress"
        assert len(checkpoint["cases"]) == calls - 1
        if response == "provider-error":
            raise DocumentLLMError("Groq rejected the document request (HTTP 429).")
        return scripted_generator(settings, prompt) if response == "good" else "not JSON"

    monkeypatch.setattr(module, "generate_evidence_selection", provider)
    code = script.main(["--live", "--output", str(output), "--case", "supported-room",
                        "--case", "unknown-salary", "--max-calls", "2"])
    assert code == expected_code
    report = json.loads(output.read_text())
    assert report["status"] == expected_status
    assert report["human_review_status"] == "pending"
    assert calls == (1 if response == "provider-error" else 2)


def test_cli_bad_env_error_is_sanitized(tmp_path, monkeypatch, capsys):
    script = cli()
    monkeypatch.setattr(script, "load_settings", Mock(side_effect=ValueError("secret-key-in-error")))
    path = tmp_path / "report.json"
    assert script.main(["--live", "--output", str(path)]) == 2
    assert "secret-key-in-error" not in str(capsys.readouterr())
    assert not path.exists()

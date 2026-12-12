"""Bounded rubric calibration over fictional answers; never a hiring benchmark."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from typing import Annotated, Callable, Literal

from pydantic import Field, StringConstraints, model_validator

from careerpilot.config import Settings
from careerpilot.interviews import (INTERVIEW_SYSTEM_PROMPT, MAX_ANSWER_CHARS,
    MAX_ASSESSMENT_CHARS, Id, InterviewDataError, InterviewLLMError, InterviewModel, Level, QuestionBank,
    Text, _reject_constant, _unique_object, assess_interview_answer, generate_interview_judgments)

MAX_LIVE_CALLS = 8


class InterviewExpectation(InterviewModel):
    status: Literal["scored", "needs_answer"]
    criterion_levels: dict[Id, list[Level]]


class InterviewCase(InterviewModel):
    id: Id
    question_id: Id
    answer: Annotated[str, StringConstraints(max_length=MAX_ANSWER_CHARS)]
    expected: InterviewExpectation
    review_note: Text

    @property
    def required_calls(self) -> int:
        return int(bool(self.answer.strip()))


class InterviewDataset(InterviewModel):
    schema_version: Literal[1]
    dataset_id: Id
    cases: list[InterviewCase] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def coherent_cases(self):
        if len({c.id for c in self.cases}) != len(self.cases):
            raise ValueError("Duplicate case IDs.")
        for case in self.cases:
            if "\x00" in case.answer or (case.expected.status == "scored") != bool(case.required_calls):
                raise ValueError("Answer and expected status disagree.")
            labels = case.expected.criterion_levels
            if bool(labels) != bool(case.required_calls):
                raise ValueError("Scored cases require criterion labels; blank cases must not have them.")
            if any(not levels or len(levels) != len(set(levels)) for levels in labels.values()):
                raise ValueError("Expected levels must be nonempty and unique.")
        return self


def load_interview_dataset(path: str | Path) -> InterviewDataset:
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(1_048_577)
        if len(raw) > 1_048_576:
            raise ValueError("Dataset too large.")
        return InterviewDataset.model_validate(json.loads(raw.decode("utf-8-sig"),
            object_pairs_hook=_unique_object, parse_constant=_reject_constant))
    except (OSError, ValueError, TypeError, RecursionError):
        raise InterviewDataError("Could not load a valid interview evaluation dataset.") from None


def select_interview_cases(dataset, bank, ids, max_calls):
    if type(max_calls) is not int or not 0 <= max_calls <= MAX_LIVE_CALLS:
        raise InterviewDataError("max_calls must be an integer from 0 to 8.")
    questions = {q.id: q for q in bank.questions}
    for case in dataset.cases:
        question = questions.get(case.question_id)
        if question is None or (case.required_calls and
                set(case.expected.criterion_levels) != {c.id for c in question.criteria}):
            raise InterviewDataError("Every case must reference a question and label its complete rubric.")
    if ids is not None and (not ids or len(ids) != len(set(ids)) or
                            not set(ids) <= {c.id for c in dataset.cases}):
        raise InterviewDataError("Select unique, known case IDs.")
    cases = [c for c in dataset.cases if ids is None or c.id in ids]
    if sum(c.required_calls for c in cases) > max_calls:
        raise InterviewDataError("Selected cases exceed the request budget; select fewer cases explicitly.")
    return cases


def run_interview_evaluation(dataset: InterviewDataset, bank: QuestionBank, settings: Settings | None, *,
        execution_mode: Literal["live-groq-interviews", "test-fixtures"],
        case_ids: list[str] | None = None, max_calls: int = MAX_LIVE_CALLS,
        generator: Callable | None = None, on_case: Callable | None = None) -> dict:
    dataset = InterviewDataset.model_validate(dataset.model_dump())
    bank = QuestionBank.model_validate(bank.model_dump())
    cases = select_interview_cases(dataset, bank, case_ids, max_calls)
    if execution_mode == "live-groq-interviews":
        if generator is not None or settings is None or settings.llm_provider != "groq":
            raise InterviewDataError("Live mode requires Groq settings and the production generator.")
        generate = generate_interview_judgments
    elif execution_mode == "test-fixtures" and generator is not None:
        generate = generator
    else:
        raise InterviewDataError("Choose live Groq mode or a test-fixtures generator.")
    questions = {q.id: q for q in bank.questions}
    rows, total_calls, aborted = [], 0, False
    for case in cases:
        question = questions[case.question_id]
        row = {"id": case.id, "question": question.model_dump(), "answer": case.answer,
               "expected": case.expected.model_dump(), "review_note": case.review_note,
               "human_review": "pending", "model_calls": 0}
        if aborted:
            row.update(status="not_run", passed=False, reason="stopped_after_error", checks=[])
        else:
            case_calls, responses = 0, []

            def counted(config, prompt):
                nonlocal total_calls, case_calls
                if total_calls >= max_calls or case_calls >= case.required_calls:
                    raise RuntimeError("Request budget exceeded.")
                total_calls += 1
                case_calls += 1
                raw = generate(config, prompt)
                if isinstance(raw, str):
                    responses.append({"text": raw[:MAX_ASSESSMENT_CHARS],
                                      "truncated": len(raw) > MAX_ASSESSMENT_CHARS})
                else:
                    responses.append({"type": type(raw).__name__})
                return raw

            try:
                result = assess_interview_answer(settings, question, case.answer, generator=counted)
                checks = []

                def check(name, actual, expected):
                    checks.append(dict(name=name, passed=actual == expected, actual=actual, expected=expected))

                check("status", result.status, case.expected.status)
                check("reason", result.reason, "empty_answer" if not case.required_calls else None)
                check("model_calls", case_calls, case.required_calls)
                check("model_called_flag", result.model_called, bool(case.required_calls))
                check("max_points", result.max_points, question.max_points)
                by_id = {c.criterion_id: c for c in result.criteria}
                check("criterion_set", sorted(by_id), sorted(case.expected.criterion_levels))
                for key, levels in case.expected.criterion_levels.items():
                    actual = by_id[key].level if key in by_id else None
                    checks.append(dict(name=f"level_{key}", passed=actual in levels,
                                       actual=actual, allowed=levels))
                if case.required_calls:
                    # An invalid response is never a legitimate zero-score answer.
                    check("application_total", result.points,
                          sum({"not_met": 0, "partial": 1, "met": 2}[c.level] for c in result.criteria))
                else:
                    check("no_score_for_blank", result.points, None)
                passed = all(c["passed"] for c in checks)
                row.update(status="checks_passed" if passed else "checks_failed", passed=passed,
                           checks=checks, result=asdict(result))
            except Exception as exc:
                # Never persist provider bodies, raw settings or exception messages.
                row.update(status="error", passed=False, checks=[], error_type=type(exc).__name__)
                if isinstance(exc, InterviewLLMError):
                    row.update(exc.report_details())
                aborted = True
            row.update(model_calls=case_calls, raw_model_responses=responses)
        rows.append(row)
        if on_case is not None:
            on_case(row)
    passed = sum(r["passed"] for r in rows)

    def digest(model):
        canonical = json.dumps(model.model_dump(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return sha256(canonical.encode()).hexdigest()

    return {"report_schema_version": 1, "mode": execution_mode,
        "status": "error" if aborted else "checks_passed" if passed == len(rows) else "checks_failed",
        "human_review_status": "pending", "dataset_id": dataset.dataset_id,
        "dataset_sha256": digest(dataset), "bank_id": bank.bank_id, "bank_sha256": digest(bank),
        "system_prompt_sha256": sha256(INTERVIEW_SYSTEM_PROMPT.encode()).hexdigest(),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider": settings.llm_provider if execution_mode == "live-groq-interviews" else None,
        "model": settings.llm_model if execution_mode == "live-groq-interviews" else None,
        "selected_case_ids": [c.id for c in cases],
        "request_budget": dict(maximum=max_calls, planned=sum(c.required_calls for c in cases),
                               attempted=total_calls, automatic_retries=0),
        "summary": dict(total=len(rows), checks_passed=passed,
                        checks_failed=sum(r["status"] == "checks_failed" for r in rows),
                        errors=sum(r["status"] == "error" for r in rows),
                        not_run=sum(r["status"] == "not_run" for r in rows),
                        automated_pass_rate=passed / len(rows)),
        "cases": rows,
        "limitations": ["Fictional fixed answers and one small Android rubric bank, not a hiring benchmark.",
                        "Exact quote checks verify provenance, not correctness or relevance of the judgment.",
                        "Criterion labels and generated rationales need semantic review.",
                        "A pass does not establish stable grading, fairness or general injection resistance."]}

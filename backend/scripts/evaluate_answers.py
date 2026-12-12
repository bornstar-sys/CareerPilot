"""Preview by default; --live makes bounded Groq calls against fixed fictional passages."""
import argparse
import json
from pathlib import Path
import sys

from careerpilot.answer_evaluation import (load_answer_dataset, run_answer_evaluation,
                                         select_answer_cases)
from careerpilot.config import load_settings
from careerpilot.evaluation import EvaluationDataError


def main(argv=None) -> int:
    backend = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=backend / "evals/answers-v1.json")
    parser.add_argument("--live", action="store_true", help="Explicitly enable actual Groq requests.")
    parser.add_argument("--env-file", type=Path, default=backend / ".env")
    parser.add_argument("--case", action="append", dest="case_ids", help="Select a case ID; repeat to select more.")
    parser.add_argument("--max-calls", type=int, default=8, help="Request budget 0-8; not a limit on selected case count.")
    parser.add_argument("--output", type=Path, help="Required for live runs; must be a new report filename.")
    args = parser.parse_args(argv)
    try:
        dataset = load_answer_dataset(args.dataset)
        cases = select_answer_cases(dataset, args.case_ids, args.max_calls)
        if args.output is not None and args.output.exists():
            raise EvaluationDataError("Output already exists; choose a new report filename.")
        if args.live and args.output is None:
            raise EvaluationDataError("Live evaluation requires --output so results can be reviewed.")
    except EvaluationDataError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    planned = sum(case.required_calls for case in cases)
    if not args.live:
        print(f"Preview only: {len(cases)} cases; at most {planned} Groq requests with --live.")
        for case in cases:
            print(f"  {case.id}: {case.category}; requests={case.required_calls}")
        print("No model requests made; no dotenv file read. --output is used only with --live.")
        return 0
    try:
        settings = load_settings(env_file=args.env_file)
        if settings.llm_provider != "groq":
            raise EvaluationDataError("Live answer evaluation requires the existing Groq configuration.")
    except EvaluationDataError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("Could not load valid LLM settings; check --env-file without sharing its contents.", file=sys.stderr)
        return 2
    try:
        # Reserve the report before spending requests. Exclusive creation prevents overwrite.
        args.output.parent.mkdir(parents=True, exist_ok=True)
        stream = args.output.open("x", encoding="utf-8", newline="\n")
    except OSError:
        print("Could not create a new report file; no model requests made.", file=sys.stderr)
        return 2
    print(f"Live Groq / fixed contexts: {len(cases)} cases, at most {planned} requests, no automatic retries.")
    report = None
    try:
        with stream:
            completed = []

            def checkpoint(case=None):
                if case is not None:
                    completed.append(case)
                    print(f"  {case['id']}: {case['status']} (requests={case['model_calls']})", flush=True)
                stream.seek(0)
                stream.truncate()
                stream.write(json.dumps({"status": "in_progress", "planned_requests": planned,
                                         "selected_case_ids": [c.id for c in cases],
                                         "cases": completed}, indent=2, ensure_ascii=False) + "\n")
                stream.flush()

            checkpoint()
            report = run_answer_evaluation(dataset, settings, execution_mode="live-groq-fixed-context",
                                            case_ids=args.case_ids, max_calls=args.max_calls, on_case=checkpoint)
            stream.seek(0)
            stream.truncate()
            stream.write(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    except (OSError, ValueError):
        print("Could not finish the evaluation report; inspect the file before running again.", file=sys.stderr)
        if report is not None:
            print(json.dumps(report, indent=2, ensure_ascii=True))
        return 2
    for case in report["cases"]:
        if case["status"] == "checks_failed":
            print(f"    {case['id']} failed checks: " + ", ".join(c["name"] for c in case["checks"] if not c["passed"]))
        elif case["status"] == "error":
            code = case.get("provider_http_status")
            print(f"    Error: {case['error_type']}" + (f" (HTTP {code})" if code else ""))
    summary = report["summary"]
    print(f"Automated checks: {summary['checks_passed']}/{summary['total']} passed; human review pending.")
    print(f"Requests attempted: {report['request_budget']['attempted']}/{args.max_calls}")
    print(f"Report: {args.output}")
    if summary["not_run"]:
        print("Stopped after an error. Do not rerun passed cases automatically; inspect the report first.")
    return {"checks_passed": 0, "checks_failed": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())

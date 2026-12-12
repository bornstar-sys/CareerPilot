"""Preview by default; --live calibrates interview scoring on fictional answers."""
import argparse
import json
from pathlib import Path
import sys

from careerpilot.interview_evaluation import (load_interview_dataset, run_interview_evaluation,
                                             select_interview_cases)
from careerpilot.interviews import InterviewDataError, load_question_bank
from careerpilot.config import load_settings


def main(argv=None) -> int:
    backend = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=backend / "evals/interviews-v2.json")
    parser.add_argument("--bank", type=Path, default=backend / "interviews/questions-v2.json")
    parser.add_argument("--live", action="store_true", help="Explicitly enable actual Groq requests.")
    parser.add_argument("--env-file", type=Path, default=backend / ".env")
    parser.add_argument("--case", action="append", dest="case_ids", help="Select a case ID; repeat to select more.")
    parser.add_argument("--max-calls", type=int, default=8, help="Request budget 0-8; not a limit on selected case count.")
    parser.add_argument("--output", type=Path, help="Required for live runs; must be a new report filename.")
    args = parser.parse_args(argv)
    try:
        bank = load_question_bank(args.bank)
        dataset = load_interview_dataset(args.dataset)
        cases = select_interview_cases(dataset, bank, args.case_ids, args.max_calls)
        if args.output is not None and args.output.exists():
            raise InterviewDataError("Output already exists; choose a new report filename.")
        if args.live and args.output is None:
            raise InterviewDataError("Live evaluation requires --output so results can be reviewed.")
    except InterviewDataError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    planned = sum(case.required_calls for case in cases)
    if not args.live:
        print(f"Preview only: {len(cases)} cases; at most {planned} Groq requests with --live.")
        for case in cases:
            print(f"  {case.id}: {case.question_id}; requests={case.required_calls}")
        print("No model requests made; no dotenv file read. --output is used only with --live.")
        return 0
    try:
        settings = load_settings(env_file=args.env_file)
        if settings.llm_provider != "groq":
            raise InterviewDataError("Live interview evaluation requires the existing Groq configuration.")
    except InterviewDataError as exc:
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
    print(f"Live Groq / fixed interview answers: {len(cases)} cases, at most {planned} requests, no automatic retries.")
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
            report = run_interview_evaluation(dataset, bank, settings, execution_mode="live-groq-interviews",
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
            detail = case.get("error_code", "unspecified")
            finish = case.get("finish_reason")
            print(f"    Error: {case['error_type']} [{detail}]" + (f" (HTTP {code})" if code else "")
                  + (f" (finish_reason={finish})" if finish else ""))
    summary = report["summary"]
    print(f"Automated checks: {summary['checks_passed']}/{summary['total']} passed; human review pending.")
    print(f"Requests attempted: {report['request_budget']['attempted']}/{args.max_calls}")
    print(f"Report: {args.output}")
    if summary["not_run"]:
        print("Stopped after an error. Do not rerun passed cases automatically; inspect the report first.")
    return {"checks_passed": 0, "checks_failed": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())

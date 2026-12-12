"""Run Phase 5 offline contracts. Exit 0=pass, 1=failed checks, 2=input/output error."""
import argparse
import json
from pathlib import Path
import sys

from careerpilot.evaluation import EvaluationDataError, load_dataset, run_evaluation


def main(argv=None) -> int:
    backend = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=backend / "evals" / "contracts-v1.json")
    parser.add_argument("--output", type=Path, help="Optional JSON report; existing files are not overwritten.")
    args = parser.parse_args(argv)
    try:
        dataset = load_dataset(args.dataset)
        if args.output is not None and args.output.exists():
            raise EvaluationDataError("Output already exists; choose a new report filename.")
        report = run_evaluation(dataset)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    except (EvaluationDataError, OSError) as exc:
        message = str(exc) if isinstance(exc, EvaluationDataError) else "Could not write the evaluation report."
        print(message, file=sys.stderr)
        return 2
    print("Offline scripted contracts (not a live model benchmark)")
    for kind, counts in report["by_kind"].items():
        print(f"  {kind}: {counts['passed']}/{counts['total']} passed")
    for case in report["cases"]:
        if not case["passed"]:
            names = ", ".join(check["name"] for check in case["checks"] if not check["passed"])
            print(f"  FAIL {case['id']}: {names}")
    counts = report["summary"]
    print(f"Total: {counts['passed']}/{counts['total']} passed; {counts['failed']} failed")
    if args.output is not None:
        print(f"Report: {args.output}")
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

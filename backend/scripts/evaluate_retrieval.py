"""Run real local retrieval evaluation; no Groq calls. Exit 0=pass, 1=gate failure, 2=error."""
import argparse
import json
import math
from pathlib import Path
import sys

from careerpilot.database import load_database_settings
from careerpilot.embeddings import LocalEmbedder
from careerpilot.evaluation import EvaluationDataError
from careerpilot.retrieval import RetrievalService
from careerpilot.retrieval_evaluation import load_retrieval_dataset, run_retrieval_evaluation
from careerpilot.vector_store import PostgresVectorStore


def main(argv=None) -> int:
    backend = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=backend / "evals" / "retrieval-v1.json")
    parser.add_argument("--db-env", type=Path, default=backend.parent / "infra/postgres/.env")
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--allow-download", action="store_true", help="Explicitly allow an embedding model download.")
    parser.add_argument("--top-k", type=int, default=3, choices=range(1, 21))
    parser.add_argument("--min-similarity", type=float, help="Optional experimental cutoff; no calibrated default.")
    parser.add_argument("--output", type=Path, help="Optional JSON report; must be a new filename.")
    args = parser.parse_args(argv)
    if args.min_similarity is not None and (not math.isfinite(args.min_similarity) or not -1 <= args.min_similarity <= 1):
        parser.error("--min-similarity must be finite and within [-1, 1]")
    try:
        dataset = load_retrieval_dataset(args.dataset)
        if args.output is not None and args.output.exists():
            raise EvaluationDataError("Output already exists; choose a new report filename.")
        settings = load_database_settings(args.db_env)
    except EvaluationDataError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("Could not load local database settings; check --db-env.", file=sys.stderr)
        return 2
    service = RetrievalService(PostgresVectorStore(settings), LocalEmbedder(
        cache_dir=args.cache_dir, local_files_only=not args.allow_download))
    print("Real local retrieval evaluation (no LLM calls)")
    report = run_retrieval_evaluation(dataset, service, execution_mode="local-bge-pgvector",
                                       top_k=args.top_k, min_similarity=args.min_similarity)
    print(f"Status: {report['status']}")
    metrics = report["summary"]["metrics"]
    if metrics is not None:
        for label, key in (("Mean Recall", "mean_recall_at_k"), ("Hit Rate", "hit_rate_at_k"), ("MRR", "mrr_at_k")):
            print(f"{label}@{args.top_k}: {metrics[key]:.3f}")
        for gate in report["summary"]["quality_gates"]:
            if not gate["passed"]:
                print(f"FAIL {gate['metric']}: {gate['actual']:.3f} < {gate['minimum']:.3f}")
    for check in report["scope_checks"]:
        print(f"Scope {check['name']}: {'PASS' if check['passed'] else 'FAIL'}")
    print(f"Negative controls: {report['summary']['negative_controls']} (reported separately)")
    print(f"Cleanup: {report['cleanup']['status']}")
    for error in report["errors"]:
        print(f"Error at {error['stage']}: {error['error_type']}", file=sys.stderr)
    if report["cleanup"]["errors"]:
        print("Some evaluation documents could not be cleaned up; inspect the report's cleanup entries.", file=sys.stderr)
    try:
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
            print(f"Report: {args.output}")
        elif report["status"] == "error":
            print(json.dumps({"errors": report["errors"], "cleanup": report["cleanup"]}, indent=2))
    except OSError:
        print("Could not write the report. Evaluation cleanup was already attempted.", file=sys.stderr)
        # Preserve actionable cleanup diagnostics even if the output path fails.
        print(json.dumps({"errors": report["errors"], "cleanup": report["cleanup"]}, indent=2))
        return 2
    return {"passed": 0, "failed": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())

# ADR 0007: start evaluation with versioned offline contracts

Status: Accepted; Phase 5 Step 1 verified on Windows (348 tests, 200 subtests,
26/26 evaluation cases). The 11 database tests were intentionally skipped.
Date: 2026-11-06

## Context

Phase 4 has 317 passing offline tests, separately verified local PostgreSQL
integration and a small live RAG demo. Exact-quote validation establishes
provenance, not semantic correctness. The project needs repeatable evaluation
without making every development run consume free-tier model requests.

## Decision

Add a strict JSON dataset with 26 fictional cases, a sequential Python harness,
and a CLI that optionally emits JSON. Run production comparison, planning
validation, execution, profile memory and grounding code. Script generation and
retrieval explicitly, using the existing dependency seams without changing the
production APIs or adding dependencies.

Store expected results independently from model replies. Compare full results
and call counts; check persisted memory and citation metadata. Record failures
instead of stopping at the first case, and include all cases in the denominator.
Reject malformed datasets before execution. Report expected/actual check values
but never raw unexpected exception messages. Never overwrite an existing report.

Use one fresh temporary profile database per agent case. Load no dotenv file,
make no network calls, and write reports only when requested. Name the report
mode `offline-scripted-contracts` and explain the limits in console output and
documentation, so a perfect score is not presented as live model accuracy.

## Consequences

- Developers get a repeatable scenario report in addition to pytest tests.
- Case IDs and a canonical dataset hash make fixture changes visible.
- Scorer tests deliberately corrupt results and verify failed exit codes.
- Process-wide mocks make this a sequential developer tool, not a concurrent
  service component.
- Real retrieval ranking, live LLM relevance/abstention, adversarial semantic
  behavior and mock interview scoring require later Phase 5 increments.
- No paid fallback, model-as-judge dependency, new authentication, profile
  migration or production agent behavior is introduced here.

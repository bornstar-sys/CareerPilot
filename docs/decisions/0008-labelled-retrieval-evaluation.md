# ADR 0008: evaluate real retrieval with labelled sources and isolated owners

Status: Verified on Windows, PostgreSQL and the real cached BGE model.
Observed Recall@3, Hit Rate@3 and MRR@3 were all 1.000 on the labelled corpus;
all scope checks passed and cleanup completed.
Date: 2026-11-06

## Context

Phase 5 Step 1's scripted contracts pass on Windows, but they cannot measure
whether a real embedding model ranks the correct sources. A small reproducible
retrieval baseline is needed before evaluating LLM evidence selection.

## Decision

Add eight fictional source documents, thirteen source-labelled questions and
three negative controls. Use the production local embedder, retrieval service
and PostgreSQL store. Report mean Recall@k, Hit Rate@k and MRR@k over chunk ranks,
counting distinct relevant documents for recall. Do not conflate source-level
retrieval with complete answer evidence. Exclude zero-label negative controls
from quality averages and retain their observed scores separately.

Declare development gates before the real run: recall >= 0.85, hit rate >= 1.0,
MRR >= 0.80 at default k=3. Do not silently change them to fit observed output.
Use no default similarity cutoff. An optional explicit cutoff is an experiment,
not a confidence estimate or established refusal policy.

Use fresh random evaluation owner IDs and fail before writes on collision.
Validate inventory, chunk provenance, ranked scores and five scope controls.
Record attempted writes before indexing and clean up only those pairs in a
finally block. Retain shared embedding-space registry entries. Surface cleanup
failures explicitly with affected fixture IDs rather than hiding them.

## Consequences

- The real run needs the existing PostgreSQL instance and cached BGE model but
  no LLM credentials, paid service or new dependency pins.
- Offline tests validate scoring, failure accounting, isolation and CLI wiring.
  Two opt-in SQL tests use synthetic vectors, separate from semantic quality.
- Real scores were subsequently verified on Windows. The workspace's offline
  test count is not presented as retrieval accuracy.
- Tiny authored data, source-level labels and initial gates limit generalization.
  Larger held-out data and human review remain necessary for stronger claims.
- IDs remain application scope keys; no authentication or production migration
  is introduced. Generated-answer evaluation and interviews are separate work.

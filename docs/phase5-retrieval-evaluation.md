# Phase 5 Step 2: real local retrieval evaluation

Prerequisite: Step 1 is installed and verified (348 tests, 200 subtests and
26/26 scripted cases). This increment evaluates actual local retrieval. It
does not call Groq, score interviews, or evaluate generated answers.

## Corpus and labels

`backend/evals/retrieval-v1.json` contains eight fictional study documents about
Room, Retrofit, Compose state, SQL joins, Git branches, testing, password storage
and CSS layout. Thirteen answerable questions have explicit relevant-source
labels and rationales; two questions require two source documents. Three
negative controls ask for facts absent from the corpus, such as a personal
interview date. These are development fixtures, not real job listings or user data.

The normal CLI uses the existing `LocalEmbedder`, `RetrievalService` and
`PostgresVectorStore`. It indexes the sources using the configured chunk size,
queries real vectors, verifies returned source metadata, and calculates metrics.
It uses the existing BGE cache by default and reads only the database settings
file. It does not load `backend/.env` or access profile memory.

## Windows verification

Extract the Step 2 ZIP and merge its contents into `D:\Projects\CareerPilot`,
replacing the included documentation files. It adds evaluator source, datasets,
scripts and tests without replacing production agent modules or dependency pins.

Keep Docker Desktop running. From the repository root, ensure PostgreSQL is up:

```powershell
cd D:\Projects\CareerPilot
docker compose --env-file infra/postgres/.env -f infra/postgres/compose.yaml up -d --wait --wait-timeout 120

cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Preparation result: **386 passed, 13 skipped, 200 subtests passed**. The default
suite adds 38 offline metric/runner/CLI tests to Step 1's 348. The 13 skipped
tests are the 11 existing database tests plus two new evaluator database tests.

Run the two new PostgreSQL integration checks:

```powershell
$previousDbTests = $env:CAREERPILOT_RUN_DB_TESTS
try {
    $env:CAREERPILOT_RUN_DB_TESTS = "1"
    .\.venv\Scripts\python.exe -m pytest tests/test_retrieval_evaluation_integration.py -q
} finally {
    $env:CAREERPILOT_RUN_DB_TESTS = $previousDbTests
}
```

These use synthetic embeddings with real PostgreSQL to verify the runner's
index/query/cleanup path, including cleanup after a partially committed run.
They are not semantic retrieval measurements. They were not run in the
preparation workspace, where neither PostgreSQL nor Docker is available.

Then run the actual cached BGE model and save its scores:

```powershell
$reportPath = "data/evaluations/retrieval-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_retrieval.py --output $reportPath
$retrievalExitCode = $LASTEXITCODE
Write-Output "Retrieval exit code: $retrievalExitCode"
```

No new dependency installation should be needed after Phase 4. If an explicit
`--cache-dir` was used previously, pass that same directory here. Model downloads
are disabled unless `--allow-download` is explicitly passed. The default cache
is the existing `%LOCALAPPDATA%\CareerPilot\models` directory on Windows.

Inspect question-level results when any gate fails:

```powershell
Get-Content $reportPath
```

The report contains fictional questions, labelled IDs and ranked hit metadata,
not database credentials. `backend/data/` is already ignored by Git. Existing
reports are never overwritten; choose a new filename for every run.

## Metrics

`k` defaults to 3 **chunk slots**, matching the retriever's `top_k` parameter.
For example, if the ranked document IDs are `[noise, room, room]` and the gold
sources are `[room, retrofit]`, Recall@3 is 0.5, Hit@3 is 1, and reciprocal rank
is 0.5. Two chunks from Room do not count as two different relevant sources.

| Report metric | Definition over answerable questions |
| --- | --- |
| Mean Recall@k | Average fraction of distinct labelled source documents found in the top-k chunks |
| Hit Rate@k | Fraction of questions with at least one labelled source in the top-k chunks |
| MRR@k | Average reciprocal rank of the first relevant chunk; zero if none is found |

Questions with retrieval errors remain in the denominator with zero scores, and
the run is marked `error`. Later questions still run. If indexing fails before
queries can complete, aggregate metrics are `null`, not a misleading zero or
success score.

The dataset declares initial development gates before observing the real run:

| Metric | Minimum |
| --- | ---: |
| Mean Recall@3 | 0.85 |
| Hit Rate@3 | 1.00 |
| MRR@3 | 0.80 |

These gates apply only to this small authored corpus. They are not production
accuracy guarantees. Inspect misses before changing labels, prompts, chunking
or thresholds. Do not lower a gate solely to turn a failing run green.

`--top-k` (1–20) and `--min-similarity` (finite, -1 through 1) enable explicit
experiments. The same declared minima are applied when k changes; record the
configuration and compare like-for-like runs. No similarity threshold is used
by default, and no threshold is claimed to be calibrated.

## Negative controls and scope checks

The three questions with no labelled source are excluded from Recall/Hit/MRR
averages. Their returned counts, top similarity and hit IDs are reported
separately. A vector search without a cutoff can return unrelated sources for
an unanswerable question; this is not evidence that the question is answered.
Their metric values are `null`. There is no LLM abstention decision in Step 2.

Five scope controls run without a similarity cutoff, so a cutoff cannot hide
bad filtering:

1. Querying with one selected document returns only that source.
2. A second owner with the same document ID retrieves its own different text.
3. An absent owner retrieves nothing.
4. An empty selected-document list retrieves nothing.
5. An unknown document ID retrieves nothing.

Every retrieved chunk must match the expected document version, hash, source
name, chunk ID, character offsets and text. Duplicate chunks, invalid scores,
incorrect ranking order or scope leaks are failures. These are application
filter checks; owner IDs still do not constitute authentication.

## Isolation and cleanup

Each run creates fresh random owner IDs prefixed `phase5-eval-`. It checks that
the owners are absent before writing. It indexes the eight corpus documents
and one different-text document under a second owner, using the existing schema.
No caller-selected owner IDs are accepted by the CLI.

The runner records each attempted write before indexing, then deletes only those
owner/document pairs in a `finally` block. It verifies the affected owners have
no documents left. Cleanup also runs after query/index failures. Shared embedding
space registry rows are retained, as other documents may refer to them. It never
drops tables, schemas, databases, or Docker volumes.

The report's `cleanup.status` must be `complete` for a run that attempted writes.
An initialization failure before writing has `not_needed`. A cleanup failure
marks the run `error` and records the exact evaluation owner/document IDs for
recovery. Do not delete unrelated owners or wipe the database to fix it. Abrupt
process termination or machine shutdown can interrupt cleanup; keep the report
and inspect the evaluation namespace before attempting manual recovery.

## Reports and exit codes

Reports include the normalized dataset SHA-256, runner version, Python and
embedding/database dependency versions, actual stored embedding-space IDs,
chunking/query parameters, per-question results, quality gates, scope checks,
error types and cleanup outcome. Unexpected exception messages are not printed.
Track the source revision alongside the report; it is not a code fingerprint.

| Code | Meaning |
| --- | --- |
| 0 | Queries completed, all declared quality gates and scope checks passed, cleanup succeeded |
| 1 | Evaluation completed, but a quality gate or scope check failed |
| 2 | Input/configuration/infrastructure/source-validation/cleanup/report error |

Offline tests label their injected service reports `test-fixtures`. Only the
normal CLI constructs the real local embedding and PostgreSQL path, labelled
`local-bge-pgvector`. Offline passes do not substitute for the Windows real run.

Windows verification is complete: 386 tests and 200 subtests passed, with 13
intentional skips; both new PostgreSQL tests passed separately. The real model
run reported Recall@3 = 1.000, Hit Rate@3 = 1.000 and MRR@3 = 1.000, all five
scope checks passed and cleanup completed. These scores apply only to the 13
labelled questions in this corpus.

The three negative controls each returned three unrelated documents. Their top
similarities were 0.4483783974760296 (salary), 0.45411890745162964 (interview date)
and 0.4913698737996901 (company policy). No calibrated refusal threshold follows
from these three observations. [Step 3](phase5-answer-evaluation.md) uses these
same fixed source orders to evaluate live model decisions. Mock interview
scoring remains subsequent Phase 5 work.

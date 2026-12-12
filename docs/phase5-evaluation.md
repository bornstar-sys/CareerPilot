# Phase 5 Step 1: offline evaluation

This increment starts Phase 5; it does not complete it. It gives CareerPilot a
versioned, repeatable dataset and a CLI report before live quality evaluation
and mock interview scoring are added. It builds on source snapshot `e7ab54f`.

## What runs

| Category | Cases | Production code exercised | Scripted dependencies |
| --- | ---: | --- | --- |
| comparison | 6 | Skill validation and comparison | None |
| agent | 8 | Planner parsing, verified executor, agent orchestration, SQLite profile storage | Planner reply and final advice |
| document | 12 | Document normalization/chunking, document agent, exact-quote and citation validation | Ranked search hits and evidence-selection reply |

Cases cover exact names, casing/whitespace, duplicate requirements, empty skills,
no synonym inference, source order, saved profiles, explicit overrides, unknown
versus empty skills, exact profile identity, missing requirements, invented plan
arguments, malformed plans, quote offsets/negation, empty/no-hit selections,
scripted abstention, forged labels, altered quotes, extra response fields,
duplicate JSON keys, out-of-scope hits, instruction-like text and second-source
citations. All data is fictional.

The runner checks outcome and call counts, verifies that profile database bytes
do not change during agent calls, reopens profiles to check persisted values,
and checks citation hashes, source names, offsets and quotes against documents.
Document scope forwarding is checked; actual PostgreSQL filtering is not
exercised by these fixtures.

## Run on Windows

Copy the package's `backend` and `docs` folders and `README.md` into the existing
`D:\Projects\CareerPilot` root, merging folders. The package contains only new
evaluation files and documentation updates, with no `.env`, virtual environment,
database, dependency or production-agent replacements.

Then use the existing interpreter, without reinstalling dependencies:

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/evaluate.py
```

Step 1 was verified in the preparation workspace and on Windows:
**348 passed, 11 skipped, 200 subtests passed** (Windows: 4.13s). The user also
confirmed all 26 evaluation cases passed. After installing Step 2, the default
suite grows to 386 passed and 13 skipped, with the same 200 subtests.
This comprises the existing 317 tests plus 31 evaluator tests. The 26 evaluation
cases are separate scenarios, not an additional 26 pytest test functions.
Database integration tests retain their existing opt-in behavior.

Expected evaluation console summary:

```text
Offline scripted contracts (not a live model benchmark)
  agent: 8/8 passed
  comparison: 6/6 passed
  document: 12/12 passed
Total: 26/26 passed; 0 failed
```

To save a report using a unique filename:

```powershell
$reportPath = "data/evaluations/contracts-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate.py --output $reportPath
$evaluationExitCode = $LASTEXITCODE
Write-Output "Evaluation exit code: $evaluationExitCode"
Get-Content $reportPath
```

`backend/data/` is already ignored. No new ignore rule is needed. An existing
report is never overwritten: choose a new filename. Without `--output`, no
report file is created. The default dataset is resolved relative to the script,
so an installed editable package also supports invocation from another folder.

| Exit code | Meaning |
| --- | --- |
| 0 | Every selected case passed |
| 1 | One or more cases failed; the report includes the failures |
| 2 | Invalid/unreadable dataset, an existing output, or a report write failure |

Dataset and argument errors happen before cases run. Report write failures can
occur after execution; do not treat a missing or partial report as a passing run.

## Dataset and report format

The versioned JSON input lives in `backend/evals/contracts-v1.json`. Each case
has a unique ID, description, discriminated kind, explicit inputs, and labelled
expected results. Expected answers are stored in the file, not calculated by
the production functions being evaluated. Model responses are separate fixtures.
Use `--dataset path/to/suite.json` to run another compatible suite.

The loader rejects duplicate IDs/JSON keys, unknown fields, unknown case kinds,
invalid references, nonstandard JSON constants, inconsistent gold counts or
source quotations, empty suites, more than 100 cases, and files over 1 MiB.
The strict schema lives in `careerpilot.evaluation`. A malformed fixture suite
fails as input rather than being counted as a passing evaluation.

Each report includes:

- `mode = offline-scripted-contracts` and explicit limitations.
- Dataset ID, normalized dataset SHA-256, Python version and UTC generation time.
- Total and per-category passed/failed counts and rates in the range 0–1.
- Every case ID, pass/fail status and expected/actual checks.

The dataset hash covers validated normalized content, including defaults, and
is independent of JSON indentation/key order. A report comparison must also
track the source revision and dependency environment externally; the report
does not claim to fingerprint the application code or all dependency versions.
Commit the dataset and code together. Do not change gold values just to hide a
failure: inspect the labelled expectation and actual application behavior first.

## Isolation and limits

No dotenv files are loaded and all Settings fields are explicit. Generation is
patched at the existing planner/agent seams; document generation is injected.
Temporary profile files are deleted after each agent case. Retrieval hits are
fixtures, so no model cache, PostgreSQL database or API key is needed.

The harness is sequential and uses process-wide mocks within bounded contexts.
Do not run it concurrently with application requests in the same Python process.
It is a developer CLI, not an endpoint for untrusted remote dataset uploads.
Reports contain fixture skill names and quotations: use fictional or sanitized
data and keep reports in the ignored data directory.

**26/26 passing means these scripted contracts passed.** It does not measure
Groq's planning choices, generated advice quality, semantic relevance, evidence
completeness, prompt-injection resistance, retrieval Recall@k/MRR, calibrated
confidence, latency, or user interview proficiency. For example, the unsupported
question case supplies an abstaining model reply; it checks how the application
handles that reply, not whether the live model chooses to abstain.

The [Step 2 evaluator](phase5-retrieval-evaluation.md) now implements actual
retrieval evaluation against labelled sources; its real Windows run passed.
[Step 3](phase5-answer-evaluation.md) adds bounded opt-in live LLM checks within
the existing free-tier restriction. Its final updated-prompt run passed 10/10
and assistant-assisted stored-output review. [Step 4](phase5-mock-interviews.md)
adds interviews with explicit rubrics and a calibration evaluator. Its offline
implementation is tested; Windows/live verification and Git closeout remain.
Phase 5 stays in progress until those pieces are verified.

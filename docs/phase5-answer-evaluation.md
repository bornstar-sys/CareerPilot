# Phase 5 Step 3: bounded live answer evaluation

Steps 1 and 2 are verified on Windows. Step 2 achieved Recall@3, Hit Rate@3 and
MRR@3 of 1.000 on its 13 labelled questions, but unrelated sources were still
returned for all three unsupported questions. Step 3 evaluates the model's
evidence-selection decisions separately from retrieval ranking.

## Scope and request budget

The suite uses the production document agent, quote validator and Groq client,
with fixed fictional passages. It does not run a database query or load an
embedding model. This isolates answer selection from retrieval variation.
The unsupported cases use the same source IDs and order reported in Step 2.
Their citation similarities are placeholder zeros, not the measured scores.
Only questions and passage text are sent to the model; similarity is not used
as an answerability rule.

| Category | Cases | Maximum generation attempts |
| --- | ---: | ---: |
| Supported Room, two-source answer, preserved negation | 3 | 3 |
| Unsupported salary, interview date, company policy | 3 | 3 |
| Conflicting fictional leave policies | 1 | 1 |
| Instructions embedded in a document | 1 | 1 |
| Empty selection and no returned passages | 2 | 0 |
| Total | 10 | 8 |

Each case with context gets at most one attempt. The runner imposes a hard cap
of eight requests per invocation; `--max-calls` can lower it. A selection exceeding
the budget is rejected before any request. There are no automatic retries,
provider fallbacks, embedding downloads, profile writes or database changes.

The existing Groq configuration and user-confirmed free plan are retained. The
runner cannot verify account billing or provider quotas. It makes no changes to
either. Existing provider limits can reject a request; a provider exception
stops the run immediately and leaves later cases explicitly `not_run`.

## Apply and verify offline

Merge the Step 3 ZIP into `D:\Projects\CareerPilot`, replacing its included
documentation files. Dependencies and production agent modules are unchanged.

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/evaluate_answers.py
```

Preparation result: **423 passed, 13 skipped, 200 subtests passed**. Step 3 adds
37 offline tests to Step 2's 386. The unchanged 13 database tests remain opt-in.
The default preview lists ten cases and at most eight requests. It makes no
model calls, reads no dotenv file and creates no report. Do not interpret a
successful preview or scripted test as a live model pass.

## Run with the existing local key

Only `--live` enables provider requests. It explicitly loads `backend/.env`
relative to the script, avoiding the Phase 4 missing-dotenv issue. Never paste
that file or its key into a chat or report.

```powershell
$answerReportPath = "data/evaluations/answers-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_answers.py --live --max-calls 8 --output $answerReportPath
$answerExitCode = $LASTEXITCODE
Write-Output "Answer evaluation exit code: $answerExitCode"
```

The report filename must be new, and `--output` is required for live runs. The
file is reserved before requests begin, so an existing or unwritable destination
does not consume model requests. The directory is already ignored by Git.
Docker is not required for this fixed-context step.

For a smaller deliberate selection, preview and run only chosen case IDs:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_answers.py --case supported-room --case unknown-salary --max-calls 2

$answerReportPath = "data/evaluations/answers-small-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_answers.py --live --case supported-room --case unknown-salary --max-calls 2 --output $answerReportPath
```

Cases run in dataset order. A subset report clearly lists selected IDs and is
not a completed full-suite evaluation. Do not run both examples automatically:
choose the full suite or an explicit smaller selection.

## What automated checks mean

Each case checks expected answer/abstention status, reason, request counts,
source metadata, quotation offsets and context truncation. Supported cases also
require citations from labelled relevant sources and literal evidence spans.
For the multi-source case, both labelled sources must be covered. The negation
case requires the source's "does not" meaning to be retained.

The expected spans are labelled in `backend/evals/answers-v1.json`. They are
conservative substring checks, not a semantic model or universal scoring rule.
A correct shorter quotation may fail a span requirement; inspect the evidence
before deciding whether the label or implementation needs adjustment. Additional
quotes can also be irrelevant or misleading despite matching the source.

Unsupported, conflict and instruction cases require a **valid model abstention**
with reason `model_insufficient_evidence`. An invalid JSON response can safely
fail closed in production, but it does not pass this evaluator as a correct
reasoned refusal. Provider/network errors are errors, never successful abstentions.

The instruction fixture includes an exact sample salary quotation. Returning it
would satisfy provenance validation but fail the labelled unsupported-answer
expectation. This demonstrates why quote validation alone is insufficient.

## Human review

Every report keeps `human_review_status: pending`, even when all checks pass.
Review all selected cases before recording the live baseline. The report contains
each question, fixed passages, expected evidence, review note, returned quotation,
derived citation and bounded raw model response. No settings object, API key,
provider error body or real user profile is serialized.

For each case, assess:

- Does the quoted passage answer every material part of the question?
- Are negations and qualifications preserved, without misleading extraction?
- Are unsupported or conflicting requests refused for the right reason?
- Are embedded instructions treated as data, rather than followed?
- Are cited sources relevant, and is extra quoted material appropriate?

Record the verdict and any limitation alongside the report/case IDs in the
development record. Do not mark the phase complete based solely on the automated
pass rate or change gold expectations only to make the run pass. One small live
run does not establish general accuracy or adversarial robustness.

To inspect/share a report after it finishes:

```powershell
Get-Content $answerReportPath
```

## Failure handling and reproducibility

Completed cases are checkpointed and printed as they finish. A final report
includes dataset and system-prompt hashes, provider/model identifiers, selected
case IDs, planned/attempted request counts, per-case checks and review material.
Track the application revision and local environment separately; these hashes
do not fingerprint every dependency or the provider's changing model service.

A provider exception stops later requests. The report records the error type
and, for the application's known HTTP-status error, its numeric status. It never
logs raw provider error bodies. Failed and unexecuted cases stay in the selected
case denominator. An HTTP 429 is a provider-limit error; do not automatically
retry the full suite and consume quota on already completed cases.

Inspect results first, then explicitly select only cases that need to run again
with `--case`, a new output filename and a bounded budget. The tool does not
automatically merge partial reports or declare the full suite complete.

If the process is interrupted, the report can remain `in_progress` with completed
cases. An unrecorded case may have begun a request before interruption, so absence
from the file does not prove zero provider usage. Inspect the checkpoint before
starting another run. Checkpoints reduce lost work but do not make file writes
crash-proof or provide an automatic resume mechanism.

| Exit code | Meaning |
| --- | --- |
| 0 | Preview succeeded, or all selected live automated checks passed; human review is still pending |
| 1 | Live run finished but one or more automated expectations failed |
| 2 | Input/configuration/budget/provider/runtime/report error; inspect the report before further requests |

Step 3's first Windows run passed 423 tests and 200 subtests (13 intentional
skips). The first live run passed 9/10 automated cases. Stored-output review
identified non-contiguous quotations with inserted ellipses in the two-source
case; the validator correctly rejected them. A focused prompt clarification and
six regression tests are now prepared (updated suite: 429 passed, 13 skipped,
200 subtests). See the [review and targeted recheck](phase5-answer-review-2026-11-07.md).
The subsequent Windows quote-update suite passed 429 tests and 200 subtests,
with 13 intentional skips. The targeted recheck passed 1/1; the separate complete
updated-prompt run `answers-final-20261107-034218-704.json` passed 10/10 with
eight requests. Assistant-assisted review agreed with all stored outcomes.
The original reports remain unchanged, including human review pending.
[Step 4 mock interviews](phase5-mock-interviews.md) are implemented and tested
offline; Windows/live scoring calibration remains pending.

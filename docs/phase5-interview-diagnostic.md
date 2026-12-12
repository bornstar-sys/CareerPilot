# Interview validation failure: one-request diagnostic

Updated: 2026-11-07 (India time).

## Observed evidence

The Step 4 Windows suite passed 514 tests and 200 subtests, with 13 intentional
database skips in 5.64s. Both previews worked. The live fictional calibration
report `interviews-20261107-104210-360.json` passed all eight cases using seven
requests with no retries. Assistant-assisted review of all 35 criterion
judgments agreed with the grades, evidence quotations and feedback. Dataset,
bank and prompt hashes matched the shipped files. Original report fields remain
unchanged, including human review pending.

The subsequent interactive test accepted blank input without a scoring request.
The first nonblank Room answer returned unscored/invalid_model_response and the
CLI stopped without advancing or assigning a numeric score. The raw response was
not saved, so its exact validation failure cannot be determined from the terminal
output. The remaining two questions and session-completion summary were not
reached. The successful calibration run does not erase this interactive failure.

The user's answer is preserved exactly in
`backend/evals/interview-room-observed.txt`: 623 characters, including the
original punctuation and adjacent sentences. This file contains only the
technical answer. It has no expected score and is not a new passing gold fixture.

## Purpose and scope

`scripts/diagnose_interview.py` captures one new scoring attempt with the existing
production generator and validator. It does not recover the previous response.
No scoring prompt, rubric, gold labels, provider options or validation rules
are changed. Do not infer that a later success explains or fixes the earlier
failure. Preserve and review the report whether its result is scored or unscored.

The default is a no-request preview. Only explicit --live writes a report and
loads the existing backend/.env. The output filename must be new and is reserved
before any provider call. The hard limit is one request, with no automatic retry.
Blank input needs zero requests. No database, profile or interview-session
state is accessed. The normal interactive CLI still does not save transcripts.

The diagnostic report explicitly includes the submitted answer, question,
rubric/reference answer and up to 16,000 characters of raw model text, with a
truncation flag. It records the validated result, bank/prompt hashes and provider
model. It excludes API keys, settings and exception messages/provider bodies.
Only exception types are recorded. Saving is opt-in through --live and --output.

## Run once on Windows

Merge this diagnostic package into the existing CareerPilot folder, after Step 4.
No dependency installation is needed.

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/diagnose_interview.py --answer-file evals/interview-room-observed.txt

$diagnosticReportPath = "data/evaluations/interview-diagnostic-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/diagnose_interview.py --answer-file evals/interview-room-observed.txt --live --output $diagnosticReportPath
Get-Content $diagnosticReportPath -Encoding UTF8
```

The preparation suite passes **532 tests, 13 skipped, 200 subtests** on
Linux/Python 3.13.17. Eighteen new offline tests cover zero-call preview, invalid
input, protected output paths, exact input preservation, raw-response capture,
invalid quotes, bounded output, sanitized errors and report-write failures.
The preview confirms 623 characters and at most one request. No live diagnostic
or database call has been made in the preparation workspace.

Exit codes: 0 for preview/scored/blank input, 1 for unscored output, 2 for errors.
A scored diagnostic is not an automated semantic pass. Human review stays
pending. A provider failure may leave no model text because the production client
rejects incomplete/error responses. A report-write failure stops further work.
An interrupted report is not a crash-proof request ledger; inspect it before
attempting another call. Do not rerun the full interview or calibration suite
just to obtain a passing sample.

Phase 5 remains in progress until the interactive failure is understood,
appropriate regression coverage is added, interactive completion is verified,
and documentation/Git closeout is finished.

## Windows test encoding correction

The first Windows diagnostic test run reported 527 passed and five failed, with
13 skipped and 200 subtests passed. All five failures were the parameterized
Unicode round-trip assertion in test_interview_diagnostic.py. The script wrote
UTF-8 correctly, but test reads omitted an encoding and decoded the report using
the host default, producing mojibake for accented characters. These were mocked
provider tests; no Groq requests were made by pytest.

Explicit UTF-8 reads and fixture writes correct the test portability bug. A
function-scoped fixture now simulates cp1252 for omitted Path.read_text encodings
so UTF-8 preparation hosts can catch this regression too. Before the correction,
the fixture reproduced all five reported failures. Afterward, the full preparation
suite passed 532 tests, 13 skipped and 200 subtests in 6.73s. Native Windows
verification of this correction remains pending.

This correction changes the diagnostic tests and this document only. The
production script, model prompt and validator are unchanged. The original
interactive model response remains unavailable, and no live diagnostic report
has yet been supplied. After Windows tests pass, run the one-request diagnostic
above once and inspect its report regardless of whether it scores successfully.
Use Get-Content with -Encoding UTF8 when displaying the report in PowerShell.

## Captured diagnostic and next increment

The Windows encoding correction was verified: 532 passed, 13 skipped, 200 subtests
in 5.22s. The one-request diagnostic produced unscored and its complete report
was supplied: interview-diagnostic-20261107-111856-741.json. Two copied quotations
were actually assembled with inserted ellipses. Semantic review also found
unsupported full marks and invented coverage. The original unsaved response's
specific cause remains unknown; this new captured failure is diagnosed.

See [the review and v2 recheck](phase5-interview-review-2026-11-07.md). The current
diagnostic CLI defaults to questions-v2.json. Historical diagnostic commands
above described v1; new runs with current defaults use the revised prompt/bank
and must not be treated as reproducing the original configuration. No further
standalone diagnostic run is requested: use the labelled observed-room-answer
evaluation case for the next single request instead.

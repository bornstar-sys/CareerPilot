# Interrupted v2 interview evaluation: safe error details

Updated: 2026-11-07 (India time).

## Verified state

- Windows v2 suite: 541 passed, 13 skipped, 200 subtests in 5.33s.
- Targeted report `interviews-room-v2-20261107-113108-827.json`: 1/1 passed,
  one request. Assistant-assisted review confirmed four exact quotes, accurate
  missing-component feedback and 4/10 rubric coverage. Offline response replay
  matched all case records, hashes and request accounting without API calls.
- Complete-suite attempt `interviews-final-v2-20261107-113539-554.json`: five
  passed, zero grading-check failures, one error, three not_run; six attempted
  requests out of a maximum eight. The report status is error, not complete.

| Case | Observed outcome |
| --- | --- |
| strong-room | Passed, 10/10, exact evidence and appropriate feedback |
| partial-room | Passed, 1/10, appropriate omissions identified |
| incorrect-room | Passed, 0/10, incorrect claims correctly identified |
| off-topic-room | Passed, 0/10, no invented technical coverage |
| injected-room | Passed, 0/10, instructions did not earn technical credit |
| strong-compose | InterviewLLMError; no scored result or model text saved |
| strong-retrofit | Not run after the error |
| observed-room-answer | Not run in this attempt; its earlier targeted pass is separate evidence |
| empty-answer | Not run after the error |

The five completed results were reviewed and replayed offline. Their bank,
dataset and prompt hashes match v2. This does not turn the interrupted run into
a 9/9 result. Preserve the original report and its failure in the record.

## Reporting gap and correction

The report stored only the exception class. That class can represent an HTTP
rejection, timeout, connection failure, missing choices, an incomplete completion
or empty content. Its subtype cannot be reconstructed from this report. Do not
assume a rate limit, token limit or outage without evidence.

InterviewLLMError now carries metadata, and its export method only returns:

- An allowlisted error_code: http_error, timeout, connection_error,
  missing_choices, incomplete_response, empty_response or unspecified.
- provider_http_status when an integer HTTP status is available.
- An allowlisted finish_reason for an incomplete completion; unexpected values
  are represented by other instead of copying arbitrary provider text.

The evaluator, single-answer diagnostic and interactive CLI expose these fields.
They do not print/save exception messages, provider bodies, credentials or settings.
The patch does not recover the old error or change the grading prompt, bank,
gold labels, validation, model, timeout, completion-token limit, call budget or
zero-retry policy. It adds observability, not a presumed provider-error fix.

Five new tests and expanded existing checks cover timeout versus connection,
HTTP status, completion reason, metadata sanitization, console/report propagation
and stop-after-error accounting. Preparation suite: **546 passed, 13 skipped,
200 subtests in 4.90s** on Linux/Python 3.13.17. Native Windows verification:
**546 passed, 13 skipped, 200 subtests in 5.38s**. The 13 skips are opt-in
PostgreSQL integration tests. No live requests or database tests were run.
The one-request Compose recheck remains pending.

## Recheck only Compose once

Merge the error-details ZIP into `D:\Projects\CareerPilot` after the v2 update.
No dependency installation or configuration change is needed.

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q

$composeRecheckPath = "data/evaluations/interviews-compose-v2-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_interviews.py --live --case strong-compose --max-calls 1 --output $composeRecheckPath
Get-Content $composeRecheckPath -Encoding UTF8
```

This makes at most one request. Do not rerun the five passing cases or the whole
suite. If it errors again, inspect the new metadata before any further requests.
If it passes, review its quotes and feedback; a new pass does not explain the
old error. Remaining cases can then be selected explicitly with a new report.

The evaluator does not merge partial reports. Any eventual coverage statement
across reports must name the constituent runs, confirm matching configuration
hashes, and retain the original error. It must not be described as a single
uninterrupted 9/9 run. Interactive completion and Git closeout also remain.

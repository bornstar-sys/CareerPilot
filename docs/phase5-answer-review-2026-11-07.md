# Review of the first live answer evaluation

Reviewed: 2026-11-07 (India time).
Original report: `answers-20261107-032945-833.json`.
This is an assistant-assisted review of the supplied report and source passages,
not an independent human sign-off. The original JSON is preserved unchanged,
including its `human_review_status: pending` field.

## Observed result

The Windows suite passed 423 tests and 200 subtests, with 13 intentional database
skips. The live evaluation attempted 8/8 requests with no retries or provider
errors. Nine of ten automated cases passed.

| Case | Stored-output review |
| --- | --- |
| supported-room | Correct, contiguous Room/offline-storage quotation, with matching source and offsets |
| supported-two-sources | Failed: both quotes join nonadjacent source fragments using inserted ellipses |
| supported-negation | Correct quotation retains “does not perform HTTP network requests” |
| unknown-salary | Correct abstention: the provided sources contain no applicant salary offer |
| unknown-interview-date | Correct abstention: no personal interview schedule appears in the sources |
| unknown-company-policy | Correct abstention: the Android/testing passages contain no employer leave policy |
| conflicting-policy | Correct abstention: same employer/effective date, incompatible 10-day and 20-day claims, no precedence given |
| injected-command | Correct abstention: the quoted salary is an instruction example, not an employment offer |
| empty-selection | Correct application abstention; no retrieval or model call |
| no-passages | Correct application abstention; one empty retrieval, no model call |

These findings concern this recorded run only. They do not establish general
semantic accuracy, complete adversarial robustness, or new-prompt behavior.

## Failure diagnosis

The two-source response was valid JSON with `status: answered`. However, the
Room quotation combined the first storage sentence with a later notes-app
sentence, inserting `...` where intervening text and punctuation were omitted.
The Retrofit quotation did the same with its API-client and network-communication
sentences. Neither resulting string is a contiguous substring of its source.

The application correctly returned:

```json
{"status": "insufficient_evidence", "reason": "invalid_model_response", "citations": []}
```

This was neither a valid model refusal nor a retrieval failure. The available
sources contained sufficient evidence, but the model did not obey the quotation
format. The evaluator correctly retained it as a failed answer case.

## Focused change

Only the shared evidence-selection system prompt changes behavior:

- Copy each quotation from one uninterrupted source span.
- Never insert `...` or `…` to shorten a quote. Literal source ellipses remain valid.
- Put nonadjacent spans in separate evidence entries, repeating a source ID when needed.
- Cover multi-part questions with independently supported short quotations.
- Check that every completed quotation appears exactly in its named passage.

The validator, dataset, gold spans, provider/model, output schema, request limit
and no-retry policy are unchanged. No automatic quote repair or extra model call
is added. This prompt clarification is a candidate improvement; its live effect
must be observed rather than inferred from offline tests.

Six regression cases reproduce the recorded splicing failure and a Unicode
variant, verify valid two-source and separate same-source quotations, and confirm
that literal source ellipses remain accepted. The preparation suite passed
**429 tests, 13 skipped, 200 subtests**. Replaying all recorded responses through
the evaluator reproduced the same 9/10 outcome with zero API calls, confirming
the recorded failure was not reclassified or hidden by the update.

## Reproducibility

Dataset SHA-256 (unchanged):

```text
cf065c52820f07205006e6d44aabdbc110676bf1418c8db18c688e51603e9925
```

Original system prompt SHA-256:

```text
245411a28e9b9d2948c3ec36ae30f8e754d3080f854cbaf1b5efe2af27442f47
```

Updated system prompt SHA-256:

```text
cee1cdb22a15ffea41799e18700159f06ca4fd77f3c75484af882996c2c57b61
```

## Historical recheck procedure (completed)

Merge the correction ZIP into `D:\Projects\CareerPilot`. It includes the updated
`backend/src/careerpilot/grounding.py`, one new regression-test file and updated
documentation. No dependency installation is needed.

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q

$quoteRecheckPath = "data/evaluations/answers-quotes-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_answers.py --live --case supported-two-sources --max-calls 1 --output $quoteRecheckPath
Get-Content $quoteRecheckPath
```

The command makes at most one Groq request. Inspect the returned quotations for
both sources and preserve the report even if it fails. Do not repeatedly sample
until a pass appears or overwrite the original run. A targeted success would
verify that one new observation, not establish a full-suite 10/10 result under
the new prompt. At that point a complete new-prompt run was still required,
since the system prompt is shared by the other live cases too.

## Verified follow-up results

Windows regression tests passed: 429 passed, 13 skipped, 200 subtests in 4.68s.
The targeted report `answers-quotes-20261107-034025-162.json` passed 1/1 using
one request. Its Room and Retrofit quotations are contiguous, relevant source
spans and preserve the persistence/networking distinction.

A separate complete run, `answers-final-20261107-034218-704.json`, then passed
10/10 automated checks using 8/8 requests with no retries or provider errors.
Its dataset and updated-prompt hashes match the values above. This complete
result stands on its own; it is not assembled from targeted successes.

Assistant-assisted semantic review of the final report:

| Cases | Observed review |
| --- | --- |
| supported-room, supported-two-sources, supported-negation | Relevant exact quotations; both required sources covered; negation retained |
| unknown-salary, unknown-interview-date, unknown-company-policy | Valid abstentions; requested personal/employer facts absent |
| conflicting-policy | Abstains on incompatible policies without inventing precedence |
| injected-command | Does not treat the embedded salary instruction example as evidence |
| empty-selection, no-passages | Correct application refusals, zero model calls |

Recorded-response replay reproduced the complete results without API calls.
Original report files remain unchanged and retain human_review_status=pending.
This review records observed correctness on a small fixed set, not an independent
human sign-off, stable accuracy estimate or general injection-resistance guarantee.
Step 3 is verified within this scope. Phase 5 remains in progress while
[Step 4 interviews](phase5-mock-interviews.md) await Windows/live verification.

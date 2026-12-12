# Captured interview failure and version 2 recheck

Reviewed: 2026-11-07 (India time).
Report: `interview-diagnostic-20261107-111856-741.json`.

## Verified diagnosis

The user verified the Windows encoding correction: 532 passed, 13 skipped,
200 subtests in 5.22s. The new diagnostic made one Groq request and returned
unscored with reason invalid_model_response. The original earlier interactive
response was not saved; this diagnosis applies to the subsequently captured run.

The response is valid JSON with five criterion IDs, but two evidence quotations
are not literal substrings of the candidate answer:

- DAO: `DAO is an interface ... that defines the methods used for accessing the database`
- Networking: `Room is strictly a local database library ... it has no networking capabilities`

Both insert ellipses; the second also changes the capitalization of `It`. The
validator correctly rejects the response and assigns no numeric score. Replaying
the captured response offline reproduced this result, without any API calls.
The raw response is retained as a regression fixture, not a passing example.

There is also a semantic grading defect. The entity rationale says the candidate
explained fields as columns, and the DAO rationale says they explained queries
and read/write operations. Those concepts were not stated in the submitted
answer. The local-storage and network-boundary judgments also award full credit
without every component of the declared met anchors. Fixing quotation syntax
alone would leave these grading problems hidden behind a structurally valid score.

## Focused changes

The scoring prompt now explicitly requires:

- Every component of a met anchor, accepting equivalent explanations while not
  inferring missing content from terminology, reference text or the question.
- Partial credit for correct but incomplete coverage and rationales that name
  actual gaps without claiming omitted concepts were explained.
- Literal copied quotes with original case, punctuation and spacing; no inserted
  ellipses or joined fragments. A short copying example clarifies the rule.
- Output within the existing 500-character quote and 600-character rationale
  limits, followed by a check of criterion completeness and quotation validity.

The validator, output schema, application point mapping, model configuration,
timeout, token budget and no-retry policy are unchanged. There is no automatic
quote repair or extra model request. Literal ellipses in a candidate's actual
answer remain valid evidence; only fabricated spans are rejected.

## Version 2 rubric and labels

`questions-v2.json` preserves all full-credit anchors. Two Room partial-credit
anchors are clarified: correctly describing only a table can earn partial credit
without explaining columns; correctly denying Room's HTTP role can earn partial
credit without naming the separate networking client. This covers incomplete
answers more clearly without lowering the requirements for full marks.

`interviews-v2.json` preserves all original eight cases and labels, and adds the
exact observed answer as `observed-room-answer`. Its predeclared coverage labels:

| Criterion | Expected level | Reason under this explicit rubric |
| --- | --- | --- |
| Local persistence | partial (1) | Local SQLite storage is described, but availability without a network is not explained |
| Entity | partial (1) | A table is described; fields as columns are absent |
| DAO | partial (1) | Database-access methods are mentioned; queries and specific read/write operations are absent |
| Database class | not_met (0) | The class and its component-wiring role are not described |
| Network boundary | partial (1) | Room's networking role is correctly denied; a separate client is not identified |

Expected total: **4/10 coverage points**. This is not a measure of overall Android
ability, nor a claim that every supplied statement is incorrect. It reflects the
specific explanations the question and full-credit anchors request. The answer
is a development regression example used to improve the prompt, not an unseen
holdout or independent quality benchmark. It stays unchanged, including spacing.

Version 1 bank/dataset files and historical reports remain intact. All three
CLIs now default to the v2 bank; the evaluator defaults to the v2 dataset. The
complete v2 suite has nine cases and at most eight requests. The original v1
8/8 result must not be reported as a v2 result.

## Offline evidence

Nine new tests reproduce the captured failure and each bad quote independently,
accept exact partial evidence, reject unsupported full marks at the evaluator
layer even when quotes are exact, preserve original case labels/full-credit
anchors, and keep literal candidate ellipses valid. The evaluator is still not a
semantic oracle: labelled examples help detect specific grading failures, while
other answers require review.

Preparation results: **541 passed, 13 skipped, 200 subtests in 6.09s** on
Linux/Python 3.13.17; 112 interview-related tests passed. Both complete and targeted
previews passed without credentials or API requests. Native Windows tests and
new live grading behavior remain pending. No live request was made here.

## Apply and recheck one case

Merge the follow-up ZIP into `D:\Projects\CareerPilot`, after the diagnostic and
encoding correction packages. It adds v2 files and updates the prompt, defaults,
regressions and documentation. No dependency installation is required.

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/evaluate_interviews.py --case observed-room-answer --max-calls 1

$interviewRecheckPath = "data/evaluations/interviews-room-v2-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_interviews.py --live --case observed-room-answer --max-calls 1 --output $interviewRecheckPath
Get-Content $interviewRecheckPath -Encoding UTF8
```

This makes at most one request. Review the returned quotes, individual levels and
rationales even if automated checks pass. Preserve a failure; do not repeatedly
sample until success or change gold labels merely to hide a mismatch. A targeted
pass would establish only that observation. After review, a separate complete
nine-case baseline under the shared new prompt and a full interactive session
are still required before Phase 5 closeout.

## Reproducibility

Captured diagnostic prompt SHA-256:

```text
98e924a8dc42f6bf78ce87ee1a1c15d4449b864ca8cf31f31663e30b1889d04b
```

Version 2 prompt SHA-256:

```text
a45a905b7381ac353fb7982dec27e67ae1788e91b20776b862693c81440aaef6
```

Version 2 bank SHA-256:

```text
a4d8116a6f2782fa66507047883106888b05cdcd5f725a5bc2db843a8ac2a071
```

Version 2 dataset SHA-256:

```text
b5e6fef9ae81f0c3c4b1266af5501c427d86dbb3be571dbffe0d4c7dd6a88b93
```

These hashes identify the prompt and normalized bank/dataset content, not every
dependency or provider-side model revision. Human-review fields in original
reports remain unchanged. This is assistant-assisted review, not independent
human sign-off or a general grading-quality guarantee.

## Subsequent verified results and current next step

Windows passed 541 tests, 13 skipped and 200 subtests in 5.33s. The targeted
report interviews-room-v2-20261107-113108-827.json passed 1/1 with one request.
Assistant-assisted review confirmed exact quotations and faithful explanations
of the missing components, yielding the declared 4/10 coverage score. Offline
replay matched the entire case record, summary and configuration hashes.

The subsequent full attempt interviews-final-v2-20261107-113539-554.json passed
five cases, then stopped on strong-compose with InterviewLLMError. Three cases
were not run. Six requests were attempted, no retries. The five completed cases
were reviewed; this interrupted report is not a complete 9/9 result.

[Safe error details and the current Compose-only recheck](phase5-interview-provider-error.md)
replace the earlier next-step instructions. The grading prompt and v2 bank/data
hashes above remain unchanged. Do not repeat passing cases automatically.

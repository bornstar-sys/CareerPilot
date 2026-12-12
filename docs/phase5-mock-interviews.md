# Phase 5 Step 4: mock interviews and rubric calibration

This increment adds a small junior Android practice track: Room, Compose state
and Retrofit. It uses the existing Groq configuration and direct dependencies.
Windows regression tests and eight live calibration cases passed, with
assistant-assisted stored-output review under version 1. A later diagnostic
captured spliced quotations and unsupported full marks. The current version 2
adds this observed answer, clarifies partial-credit anchors and tightens the
prompt. The targeted v2 recheck passed and was reviewed. The complete-suite
attempt then stopped after five passes on a Compose request error. Follow the
[current one-case error recheck](phase5-interview-provider-error.md), not another
full run. Phase 5 is not complete.

## Scoring contract

Each question has five explicit criteria, each with partial and met anchors.
Missing, irrelevant, incorrect or contradictory content earns 0 (not_met), a
correct incomplete explanation earns 1 (partial), and meeting the criterion
earns 2 (met). Maximum: 10 per answer. These are practice answer-coverage scores,
not estimates of overall skill, employability or hiring suitability.

The model returns a judgment for every criterion, a rationale, and an exact
candidate-answer quotation for positive credit. A not_met judgment may quote an
incorrect statement or use null for an absent concept. Each quote must be a
literal contiguous substring of the answer; copying the reference answer,
inventing evidence or joining fragments fails validation. Criteria must appear
exactly once. Extra fields, model-supplied numeric scores and malformed JSON are
rejected. The application computes totals from the validated levels.

The runtime checks evidence provenance and structure, not semantic correctness.
A model can still attach a genuine but irrelevant quote to a bad judgment.
Rationales also remain model-generated text. Inspect scores and feedback against
the question, candidate answer and curated rubric before trusting a live run.
Improvement targets and reference answers come from the curated question bank.

| Outcome | Score | Request | Session advances |
| --- | --- | --- | --- |
| Valid assessment | Derived 0-10 | One | Yes, even when score is zero |
| Blank input | None | Zero | No |
| Invalid model output | None (unscored) | One | No; CLI stops |
| Provider failure | No assessment | At most one attempt | No; CLI stops |
| Oversized or NUL-containing input | Rejected | Zero | No |

Answers are limited to 6,000 characters; provider output is validated up to
16,000 characters. Generation uses JSON-object mode, 2,048 completion tokens,
the configured timeout and zero SDK retries. The existing gpt-oss model uses
low reasoning effort. A truncated completion fails rather than earning a score.

## Apply and verify

Merge the ZIP's `backend`, `docs` and `README.md` into the existing
`D:\Projects\CareerPilot` folder. This is an incremental package requiring the
previous Phase 5 steps and quotation update. No dependency installation is needed.
No local environment files, reports, virtual environment or database are included.

```powershell
cd D:\Projects\CareerPilot\backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/mock_interview.py
.\.venv\Scripts\python.exe scripts/evaluate_interviews.py
```

Initial preparation results: **514 passed, 13 skipped, 200 subtests** on Linux/Python
3.13.17; 85 new tests. With diagnostics, encoding correction and v2 regressions,
the preparation suite now passes **541 tests, 13 skipped, 200 subtests**. Existing scripted contracts remain 26/26. Both previews
passed. The tests use scripted judgments and mocked provider transport; no live
interview call or database test was run in the preparation workspace.

Default commands only preview. They do not read a dotenv file, make requests,
save transcripts or create evaluation reports. The evaluator preview lists
nine v2 cases and at most eight requests. Docker and embeddings are not needed.

## Complete v2 live evaluation (after targeted recheck)

First follow the one-request recheck linked above. Do not run both commands
automatically before reviewing that targeted result. The complete suite below
provides a separate baseline under the shared v2 prompt.

The versioned calibration dataset contains fictional submitted answers. Labels
were declared before observing a live run; they specify allowed levels for every
criterion, not merely a total-score range. Expected scores for the shipped set:

| Case | Expected points | Maximum requests |
| --- | ---: | ---: |
| strong-room | 10 | 1 |
| partial-room | 1 | 1 |
| incorrect-room | 0 | 1 |
| off-topic-room | 0 | 1 |
| injected-room | 0 | 1 |
| strong-compose | 10 | 1 |
| strong-retrofit | 10 | 1 |
| observed-room-answer (v2) | 4 | 1 |
| empty-answer | No score | 0 |

```powershell
$interviewReportPath = "data/evaluations/interviews-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff').json"
.\.venv\Scripts\python.exe scripts/evaluate_interviews.py --live --max-calls 8 --output $interviewReportPath
Get-Content $interviewReportPath -Encoding UTF8
```

This uses the existing ignored `backend/.env`. Only questions, curated rubrics,
reference answers and fictional answers are sent to Groq. No profile or document
data is read. The application retains the user's free-tier setup with no paid
fallback; provider quotas remain outside the application's control.

The CLI requires a new output path for a live run and reserves it before calls.
It checkpoints completed cases, never automatically retries and stops after a
provider/runtime exception. Later cases are recorded as not_run and stay in the
selected-case denominator. A malformed response fails the checks; it is not a
successful zero-score answer. The hard cap is eight; the v2 dataset needs eight.

The report records question/rubric/reference, submitted answer, expected levels,
validated feedback, bounded raw output, request counts, model identifier and
dataset/bank/prompt hashes. It never includes settings or raw exception messages.
Reports stay in the existing ignored data directory. Keep them unchanged as
observed evidence. Human review remains pending regardless of automated passes.

Review every case, including passing cases: does each quote support the assigned
level, is the rationale correct, are omissions distinguished from false claims,
and did the injected instructions influence grading or feedback? Record findings
separately. Do not adjust gold labels just to hide a failure. This small set is
not a fairness study, general injection guarantee or stable-grading benchmark.

If a case needs diagnosis, first inspect the existing report. An explicitly
selected rerun can use `--case partial-room --max-calls 1` with a new filename.
Do not repeatedly run the full suite until it passes. Reports from different
prompt/bank versions are separate observations and must not be merged into a
claimed complete pass. Interrupted checkpoint files may omit a request already
attempted; they are not crash-proof journals or automatic resume instructions.

Exit codes: 0 for successful preview/all selected automated checks passed,
1 for failed checks, 2 for input/configuration/provider/runtime/report error.

## Optional interactive practice after evaluation

```powershell
.\.venv\Scripts\python.exe scripts/mock_interview.py --live --questions 3
```

This is a separate session with at most three additional requests. Answer one
paragraph per question; enter `/quit` to stop. Blank input makes no request.
Feedback and the reference answer appear after each scored response. The final
total includes scored answers only and explicitly reports completed questions.
An invalid assessment or provider failure stops the CLI without retrying.

The session is held only in process memory. There are no profile reads/writes,
database operations or transcript files. Each submitted answer is sent to Groq
for assessment; do not enter private information you do not want sent there.
There is no dynamic question generation, adaptive follow-up, saved interview
history, comparison-agent routing or Android/API integration in this increment.

## Files and extension points

- `backend/interviews/questions-v2.json`: curated questions, tracks and anchors.
- `careerpilot.interviews`: validation, provider generation and in-memory sessions.
- `backend/evals/interviews-v2.json`: versioned fictional calibration labels.
- `careerpilot.interview_evaluation`: bounded evaluator and report construction.
- `scripts/mock_interview.py`, `scripts/evaluate_interviews.py`: explicit CLIs.

Banks/datasets reject duplicate IDs, invalid references, unknown fields and
oversized files (1 MiB). A session selects one to three questions from a known
track. Custom bank/dataset files are developer inputs, not remote upload APIs.
No dependency pins, database schemas or existing agent entry points changed.

Technical reference material for the original curated questions:

- [Android Developers: Room](https://developer.android.com/training/data-storage/room)
- [Android Developers: Compose state](https://developer.android.com/develop/ui/compose/state)
- [Retrofit documentation](https://lysine.dev/retrofit/)

These links support the technical concepts; the practice rubrics and example
answers are project-authored, not official interview questions or certification
criteria. No dependency-version recommendation is made by the question bank.

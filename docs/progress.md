# CareerPilot development progress

Updated: 2026-11-07

## Current phase

Phase 4 local document RAG is implemented and verified in the current Windows
CLI scope. This includes ingestion, local embeddings, PostgreSQL/pgvector
storage, scoped retrieval and extractive document answers with checked quotes.
The user confirmed the full offline suite, database integration tests,
separate-process retrieval, and the live PostgreSQL/Groq answer demo.

Phase 4 was committed and pushed as `1ad8d88`, followed by `e7ab54f`
(Normalize grounded demo indentation). At the Phase 5 restart, the user
confirmed clean `main...origin/main`, `HEAD...origin/main = 0 0`, a healthy
PostgreSQL container, and 317 passed / 11 skipped / 200 subtests in 1.81s.

Phase 5 Steps 1 and 2 are verified on Windows, including real local BGE /
PostgreSQL retrieval. Step 3's original live result was 9/10; after a quotation
prompt correction, the targeted recheck passed 1/1 and a separate full run passed
10/10. Assistant-assisted review agrees with the final stored outputs. Step 4
mock interviews passed Windows tests and all eight live calibration cases, with
assistant-assisted review. The first nonblank interactive answer then failed
validation; its raw response was not saved. A subsequent captured diagnostic
showed spliced quotes and overgrading of incomplete coverage. The v2 targeted
recheck passed and was reviewed. Its complete-suite attempt then recorded five
reviewed passes before an InterviewLLMError stopped the run. Safe error details
are now implemented and tested; the Compose recheck, remaining coverage,
interactive completion and Git closeout remain pending.

## Verified Git checkpoints

|Phase|Evidence|
|-|-|
|0|c532502, completed and pushed|
|1|f73de04, completed and pushed; 39 tests at that checkpoint|
|2|0a5f31c, completed and pushed; 73 tests|
|3|9fab025, Complete Phase 3 persistent profile memory and agent integration; clean main synchronized with origin/main (0 0) before Phase 4|
|4|`1ad8d88` completed and pushed; `e7ab54f` indentation fix; user verified clean synchronized main|

Git history and terminal outputs remain the source of truth for publication.

## Phase 4 verification evidence

|Checkpoint|Observed Windows result|
|-|-|
|Phase 3 baseline before RAG|137 passed, 23 subtests passed|
|Documents|20 new tests, 150 subtests; full suite 157 passed, 173 subtests|
|Embeddings|30 new tests, 27 subtests; full suite 187 passed, 200 subtests|
|Real CPU embedding demo|PASS; 3 chunks; document/query dimensions 384; vector norms 1.0|
|Dependency compatibility|pip check: No broken requirements found|
|Docker database|PostgreSQL container healthy; localhost 5433 mapped to container 5432|
|Extension and TCP connection|Database careerpilot, pgvector 0.8.7, 384-dimensional vector, self cosine similarity 1.0|
|Storage offline tests after Windows-ID fix|253 passed, 11 skipped, 200 subtests passed in 1.48s|
|Native PostgreSQL integration tests|11 passed in 1.58s|
|Real index-and-query demo|PASS; 2 documents, 2 chunks; Room source ranked first|
|Separate query-only process|PASS; existing vectors retrieved; owner/document filters and source offsets passed|
|Grounding and document agent tests|64 passed in 0.36s|
|Final offline suite|317 passed, 11 skipped, 200 subtests passed in 1.47s|
|Offline grounded-answer demo|PASS; scripted citation, unsupported-question and empty-scope checks|
|Live PostgreSQL/Groq grounded-answer demo|PASS; cited Room answer, salary-question abstention, empty scope with no model call|

The 317 default tests comprise the 137-test Phase 3 baseline plus 20 document,
30 embedding, 66 storage/settings/identity and 64 grounding/agent/provider
tests. The 11 database integration tests were enabled and verified separately.
Subtests are additional checks, not additional top-level tests. The default
skips are intentional and do not indicate failing database tests.

The live answer quoted the Android source at normalized character offsets
58–268, with similarity approximately 0.812066 and the stored document hash.
The unsupported salary question returned insufficient\_evidence with reason
model\_insufficient\_evidence. Empty selection returned no\_selected\_documents
with model\_called=false. These verify the observed scenarios, not general
semantic accuracy or an evaluated relevance threshold.

## Corrections verified during Phase 4

* Large parametrized test strings originally became test IDs and exceeded
Windows' environment-variable length limit. Explicit short IDs fixed the
setup/teardown errors; the Windows storage and full suites then passed.
* The live document demo initially called load\_settings() without a dotenv
path and selected the default mock provider. It now explicitly loads
backend/.env relative to the script's location. The subsequent live demo passed.
* Initial model-download connection retries recovered; the real model passed
the shape/normalization check and later retrieval demos.

## Completed capabilities and boundaries

* Foundation: editable package, validated settings and secret handling.
* Groq generation, deterministic compare\_skills and bounded tool calling.
* Bounded planning, independent input verification, execution and final response.
* SQLite profile save, load, replacement and deletion, separated by exact user ID.
* Opt-in profile retrieval; explicit skills override saved current skills.
* Deterministic clarification when structured memory/comparison inputs are missing.
* UTF-8 .txt/.md ingestion, normalized text hashes, stable chunks and offsets.
* Local 384-dimensional BGE embeddings with token checks and space fingerprints.
* PostgreSQL document/chunk persistence, atomic replacement and cascading deletion.
* Exact cosine retrieval with explicit owner/document scope and compatible spaces.
* Extractive document answers with validated quote text and derived citations.
* Zero-call handling of empty/no-hit scopes and rejection of malformed model output.

The document agent is an explicit entry point alongside the skill-comparison
agent. It does not route through the comparison planner, infer skill lists or
modify profiles. SQLite profile memory and PostgreSQL document storage coexist.

## Configuration and dependencies

* Repository: https://github.com/bornstar-sys/CareerPilot
* Windows development interpreter: Python 3.13.16.
* Provider/model: groq / openai/gpt-oss-120b; user-confirmed Free plan, no paid fallback.
* Existing direct dependencies: Pydantic 2.14.0, pydantic-settings 2.15.0,
Groq 1.7.0 and development pytest 9.1.1.
* New rag extra: fastembed==0.9.1 and psycopg\[binary]==3.3.8.
* Model: BAAI/bge-small-en-v1.5, CPU, 384 dimensions; cache-only by default.
* Database image: pgvector/pgvector:0.8.7-pg17-trixie, local named volume.
* LLM credentials: ignored backend/.env, loaded only when explicitly selected.
* Database credentials: infra/postgres/.env; git check-ignore confirmed exclusion.
* Tracked infrastructure candidates: .env.example, .gitignore, compose.yaml,
and init/01-enable-vector.sql. No actual password file appeared as untracked.

Direct pins do not constitute a complete transitive dependency lock. The older
requirements-dev-windows.txt snapshot was not updated in this phase. Model or
runtime changes can change the embedding fingerprint and require reindexing.

## Earlier memory verification record

The Phase 3 record included a Windows restart with a clean, synchronized main
and 73 tests passing; storage checks reached 97 passed with 23 subtests. The
integrated preparation workspace reported 137 passed and 23 subtests on Linux
Python 3.13.17. Windows integration then passed 137 tests and 23 subtests.

Separate-process save, reuse and deletion checks passed. The offline memory
demo reported source=memory, saved goal sent=True and status=compared. The live
Groq comparison matched Kotlin and reported Room and REST API missing from the
saved list, with matched\_count=1 and required\_count=3. The response preserved
that distinction from proficiency and labeled timelines illustrative.

## Limits retained for evaluation and later phases

* None means unknown current skills; \[] explicitly means no current skills.
Required skills come from current structured input, never a goal or title.
* Agent calls never silently save inferred facts, model output or transcripts.
* Missing memory inputs use zero generation calls; clarification uses one;
successful comparison uses two plus one tool execution. Document Q\&A uses
one retrieval and at most one generation call. There are no automatic retries.
* IDs are application lookup/filter keys, not authentication or row-level security.
* SQLite data is local plaintext. Production roles, encryption, backup/restore,
synchronization and cloud deployment are not verified.
* Planning remains a bounded branch; LangGraph, iterative loops and automatic
clarification resumption are not implemented.
* Exact quote matching verifies provenance, not relevance, truth or completeness.
Adversarial documents, conflicting evidence and abstention need systematic evaluation.
* The English model is not a verified multilingual solution. PDF/DOCX ingestion,
approximate vector indexes and free-form document-answer synthesis are out of scope.
* Similarity is not confidence; free-tier quotas and access remain provider-controlled.

## Phase 4 closeout

* \[x] Verify document ingestion and local embeddings on Windows.
* \[x] Verify Docker, pgvector and Python TCP connectivity.
* \[x] Pass native PostgreSQL integration tests and separate-process retrieval.
* \[x] Pass the full offline suite and grounded-answer fixture demo.
* \[x] Verify the live document answer and both abstention cases.
* \[x] Prepare README, component documentation and ADR updates with actual results.
* \[x] Apply documentation closeout files and review the staged diff.
* \[x] Commit and push Phase 4, then verify clean main and HEAD...origin/main = 0 0.

Phase 4 publication and the indentation follow-up were verified from the
user-provided commit/push/status output. No Phase 5 commit or push is claimed.

## Phase 5 Step 1: offline evaluation

* Dataset: `backend/evals/contracts-v1.json`, schema version 1, 26 cases.
* Categories: 6 comparisons, 8 integrated agent/memory cases, 12 document cases.
* Runner: `backend/scripts/evaluate.py`; optional JSON report, case-level checks,
per-category pass rates, normalized dataset SHA-256, interpreter and UTC time.
* Production functions run with scripted generation/retrieval; profile fixtures
use a fresh temporary SQLite file per case. Dotenv files are not read.
* Failed cases remain in the denominator; errors do not stop later cases.
* Report generation uses only fictional fixtures, with no raw exception messages.
* No runtime dependency pins or production agent behavior were changed.

Preparation verification on Linux / Python 3.13.17 with the project's direct
Pydantic, pydantic-settings, Groq and pytest pins:

* Uploaded baseline: 317 passed, 11 skipped, 200 subtests.
* Evaluation: 26/26 scripted cases passed.
* Added evaluator tests: 31 passed, including deliberate wrong answers, extra
calls, writes to existing/new profiles, citation corruption and CLI failures.
* Full suite after Step 1: 348 passed, 11 skipped, 200 subtests.
* CLI JSON report and exit codes 0, 1 and 2 verified by subprocess tests.

These are preparation-workspace results, not new Windows or live-service
results. Database integration was not rerun here. A passing scripted refusal
or injection fixture does not establish that a live LLM will choose it.

Windows Step 1 verification supplied by the user:

* Full suite: 348 passed, 11 skipped, 200 subtests in 4.13s.
* Offline evaluation: agent 8/8, comparison 6/6, document 12/12; total 26/26.
* Step 1 is verified locally; no Phase 5 Git commit or push is claimed.

## Phase 5 Step 2: labelled retrieval evaluation

* Dataset: `backend/evals/retrieval-v1.json`, 8 fictional study sources,
13 answerable questions and 3 separately reported negative controls.
* Runtime: production `LocalEmbedder`, `RetrievalService` and `PostgresVectorStore`;
cached model only by default; no LLM API calls or profile-memory operations.
* Metrics: mean source Recall@k, Hit Rate@k and MRR@k over the top-k chunk slots.
Duplicate chunks cannot inflate recall. Negative controls are excluded from
the averages; their scores are observations, not a calibrated refusal signal.
* Checks: selected document, second owner with same logical document ID,
absent owner, empty selection and unknown document. Source bytes, offsets,
hashes, chunk IDs, ranked similarities and inventory are validated.
* Isolation: random evaluation owner IDs, collision preflight, and scoped cleanup
after success or failure; cleanup errors are explicit and preserve affected IDs.
* Development gates at default k=3: mean recall >= 0.85, hit rate >= 1.0,
MRR >= 0.80. These are declared before the real run, not observed results.

Preparation verification on Linux / Python 3.13.17:

* New offline metric/runner/CLI tests: 38 passed.
* Complete default suite: 386 passed, 13 skipped, 200 subtests.
* Two new opt-in PostgreSQL tests use synthetic embeddings and cover complete
and partially failed evaluator cleanup. They were not run here.
* No local PostgreSQL or Docker server is available in the preparation workspace.
At that preparation checkpoint, real BGE/pgvector and Windows results were
pending; the subsequent verified Windows results are recorded below.
* No dependency pins, database schema or production agent APIs were changed.

Windows Step 2 verification supplied by the user:

* Full suite: 386 passed, 13 skipped, 200 subtests in 4.34s.
* New PostgreSQL harness tests: 2 passed in 1.52s.
* Real BGE/pgvector run: status passed; Mean Recall@3 = 1.000,
Hit Rate@3 = 1.000, MRR@3 = 1.000, on 13 labelled answerable questions.
* All five scope checks passed; cleanup complete.
* Report: `backend/data/evaluations/retrieval-20261106-210004-933.json` on Windows.
* The user supplied the negative-control report excerpts below. Negative controls
are excluded from the ranking averages; no refusal behavior was measured here.

|Negative control|Top similarity|Retrieved source IDs in rank order|
|-|-:|-|
|unknown-salary|0.4483783974760296|sql-joins, android-retrofit, compose-state|
|unknown-interview-date|0.45411890745162964|android-room, sql-joins, compose-state|
|unknown-company-policy|0.4913698737996901|android-retrofit, android-room, unit-tests|

All returned three sources, none supplying the requested applicant/company fact.
The values are observed similarities, not calibrated confidence thresholds.
No source dataset, retrieval gate or production similarity default was changed.

## Phase 5 Step 3: bounded live answer evaluation

* Dataset: `backend/evals/answers-v1.json`, 10 cases with fixed fictional contexts.
* Cases: three supported answers, three unsupported questions using the observed
Step 2 source order, one conflict, one embedded-command scenario and two
zero-call controls. A complete live run needs at most eight generation attempts.
* Execution: production document agent, exact-quote validation and Groq evidence
selection; retrieval is deliberately fixed to isolate model decisions.
* Default CLI is a no-call preview and does not read dotenv settings.
* Explicit `--live` loads the existing backend `.env`; report output is required
and reserved before requests. Completed cases are checkpointed as they finish.
* Hard request cap: 8; smaller explicit selections/budgets supported; no automatic
retries or provider fallback. An exception stops the remaining cases.
* Automated checks cover outcomes, reasons, evidence spans, source metadata and
call counts. Invalid model output is a failed case, not a successful refusal.
* Reports include actual model responses and quotations for human review. Even
all automated checks passing leaves `human\_review\_status = pending`.
* Preparation tests: 37 new offline tests passed; complete Linux/Python 3.13.17
suite: 423 passed, 13 skipped, 200 subtests. No live requests were made here.
* Windows Step 3 offline verification: 423 passed, 13 skipped, 200 subtests in 4.44s.
* Preview passed. First live run attempted 8/8 requests with zero provider errors:
9/10 cases passed; `supported-two-sources` failed as `invalid\_model\_response`.
* Original report: `answers-20261107-032945-833.json`; preserved unchanged.
* Assistant-assisted semantic review of all ten stored cases agreed with the
nine passes and the two-source failure. This is review of observed output,
not an independent human sign-off or a general model-quality guarantee.
* Both failed quotes inserted `...` between separated source fragments. The
original JSON was well formed; the quotation content violated exact substring
validation. The validator correctly returned no citations.
* Follow-up: clarify the shared system prompt to copy one uninterrupted span,
separate nonadjacent evidence into separate entries and cover multi-part
questions with independently supported quotations. No validator, gold label,
model, request budget or retry policy was changed.
* Six regression cases cover the observed splicing failure, Unicode variants,
valid two-source quotes, separate same-source entries and literal source
ellipses. Updated offline suite: 429 passed, 13 skipped, 200 subtests.
* Recorded-response replay reproduced the original 9/10 with the same failure
and the same dataset SHA-256, using no live calls.
* Windows quote-update suite: 429 passed, 13 skipped, 200 subtests in 4.68s.
* Targeted recheck: `answers-quotes-20261107-034025-162.json`, 1/1 passed, one
request. Exact Room and Retrofit quotes were reviewed.
* Separate full updated-prompt run: `answers-final-20261107-034218-704.json`,
10/10 automated checks, 8/8 requests, no errors or retries. This is a genuine
complete new-prompt run; it does not combine results from different runs.
* Assistant-assisted semantic review of the final report agrees with all ten
outcomes: three supported exact quotations, five valid model abstentions and
two application zero-call controls. Replaying the recorded responses through
the evaluator reproduced the results and matching hashes without API calls.
* Original reports remain unchanged, including human\_review\_status=pending;
assistant review is not an independent human sign-off.
* Detailed review and one-request recheck: `docs/phase5-answer-review-2026-11-07.md`.

## Phase 5 Step 4: mock interviews and scoring calibration

* One curated junior Android track: Room, Compose state, Retrofit.
* Five anchored criteria per question, 0/1/2 points each; maximum 10 per answer.
* Model judgments require each criterion exactly once and exact candidate-answer
evidence for positive credit. The application derives totals and supplies
curated improvement targets and reference answers. Invalid output stays
unscored; blank answers use zero calls and no numeric score.
* In-memory sequential sessions, 1-3 questions; only valid scores advance.
No profile reads/writes, transcript persistence, document retrieval or DB use.
* Original version 1 calibration suite: eight cases, at most seven Groq requests.
Strong/partial/incorrect/off-topic/instruction-bearing/empty answers are
checked against predeclared criterion labels. Human review stays pending.
* Preview defaults, explicit --live, new evaluation report required, hard request
cap eight, no retries, checkpointed results and stop-after-error behavior.
* Preparation verification: 85 new offline tests passed; full Python 3.13.17
suite 514 passed, 13 skipped, 200 subtests in 4.27s. Existing contracts 26/26.
* Both previews passed without model calls or dotenv reads. No real interview
API request or PostgreSQL test was run in this workspace.
* Subsequent Windows suite: 514 passed, 13 skipped, 200 subtests in 5.64s.
* Live calibration: eight of eight cases passed with seven requests, no retries.
Report: interviews-20261107-104210-360.json; assistant-assisted review agreed
with all 35 criterion judgments, exact quotes, derived scores and improvements.
All bank/dataset/prompt hashes matched. Original report fields are unchanged.
* Interactive smoke test: blank input correctly made no scoring request. The
first nonblank Room answer returned unscored and stopped the session. The
raw response was not saved, so the specific validation cause remains unknown.
* Diagnostic follow-up: new preview-first script, exact 623-character observed
answer, optional one live request and mandatory new report capturing returned
text. Existing prompt, rubric, provider behavior and validator are unchanged.
* Eighteen diagnostic tests pass; preparation suite now 532 passed, 13 skipped,
200 subtests in 5.71s. No live diagnostic or DB call was made here. See
docs/phase5-interview-diagnostic.md for the scope and bounded run command.

## Step 4 captured failure and version 2 follow-up

* Windows diagnostic tests initially failed five Unicode read assertions due to
omitted UTF-8 encodings in the tests. Simulating cp1252 reproduced the failures;
explicit UTF-8 reads fixed them. Windows then passed 532 tests, 13 skipped,
200 subtests in 5.22s. Production UTF-8 report writing was already correct.
* Report interview-diagnostic-20261107-111856-741.json: one request, no retries,
unscored. The DAO and network-boundary quotes inserted ellipses (and the latter
changed case), so neither was a literal substring. Offline replay reproduced
the rejection. The original unsaved response remains unavailable.
* The captured model also invented field/column and query/read-write coverage,
and awarded full credit despite missing components of the declared anchors.
* Tighten the prompt for copying complete literal spans and judging every required
anchor component. Keep quote validation, numeric mapping, response schema,
model, SDK request limits and no-retry policy unchanged.
* New question bank questions-v2.json clarifies partial credit for table-only
descriptions and either half of the networking distinction. All full-credit
anchors and all original eight case labels are preserved; v1 files remain.
* New interviews-v2.json adds observed-room-answer with a predeclared 4/10
coverage expectation: four partial criteria and missing database-class coverage.
The complete v2 set has nine cases and at most eight requests. This is a new
development regression case, not an independent holdout benchmark.
* Nine new tests reproduce the recorded failure, verify each bad quote separately,
distinguish quote validity from unsupported full marks, accept literal source
ellipses and preserve v1 expectations. Preparation suite: 541 passed, 13 skipped,
200 subtests in 6.09s; 112 interview-related tests pass. No live calls made here.
* Details and hashes: docs/phase5-interview-review-2026-11-07.md.

## Step 4 v2 verification and interrupted full-suite attempt

* Windows v2 suite: 541 passed, 13 skipped, 200 subtests in 5.33s.
* Targeted report interviews-room-v2-20261107-113108-827.json: 1/1 passed,
one request. Reviewed exact quotes and missing-component feedback; 4/10 coverage.
Offline replay matched the case record and all three configuration hashes.
* Full attempt interviews-final-v2-20261107-113539-554.json: five passed, zero
grading failures, one error, three not\_run; six requests attempted, no retries.
* Reviewed passes: strong-room (10), partial-room (1), incorrect-room (0),
off-topic-room (0), injected-room (0). Exact quotations and feedback agree.
* strong-compose raised InterviewLLMError without a stored subtype or model text.
Strong Retrofit, observed Room and blank input were not run in this attempt.
The cause cannot be recovered; rate-limit/token-limit guesses are not evidence.
* Safe error metadata now preserves allowlisted categories, numeric HTTP status
when available and allowlisted completion reasons. No provider bodies, raw
messages or secrets are exposed. Prompt/bank/dataset/validation and budgets
are unchanged; the patch improves reporting rather than claiming a service fix.
- Five new tests plus expanded assertions: 546 passed, 13 skipped, 200 subtests
  in 4.90s in preparation. No live or database calls made.
- Native Windows verification: 546 passed, 13 skipped, 200 subtests in 5.38s.
  The 13 skips are opt-in PostgreSQL integration tests. No live requests or
  database tests were run. The one-request Compose recheck remains pending.
- Details: docs/phase5-interview-provider-error.md.

Remaining Phase 5 work:

1. Apply the safe error-detail patch, verify Windows tests and recheck only
strong-compose once. Inspect the report before any additional requests.
2. Resolve any observed error, review remaining cases through explicit selections,
then complete the interactive smoke test. Preserve the interrupted report;
coverage across partial runs must never be called a single 9/9 run.
3. Finish documentation and Phase 5 Git publication. No user-repository commit
or push is claimed.

## Roadmap

|Phase|Scope|Status|
|-|-|-|
|0|Foundation|Complete and pushed|
|1|LLM integration and tool calling|Complete and pushed|
|2|Bounded planning and execution|Complete and pushed|
|3|Persistent profile memory|Complete and pushed; 9fab025|
|4|Local document RAG and cited extractive answers|Complete and pushed; `1ad8d88`, follow-up `e7ab54f`|
|5|Evaluation and mock interviews|Steps 1-3 verified; v2 targeted pass reviewed; full attempt stopped after 5 passes and 1 error; remaining coverage pending|
|6|FastAPI backend|Not started|
|7|Android app|Not started|
|8|Authentication, security and deployment|Not started|
|9|Final testing, documentation and portfolio preparation|Not started|
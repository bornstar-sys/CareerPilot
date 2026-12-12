# CareerPilot

Agentic AI Career and Interview Assistant.

CareerPilot follows an AI-first approach: validate the standalone Python agent,
expose it through FastAPI, then integrate an Android application.

## Current status

Phases 0–4 are implemented and verified for the current local CLI scope.
Phase 4 adds local document retrieval and cited, extractive document answers.
Phase 4 was committed and pushed as `1ad8d88`, followed by indentation fix
`e7ab54f`. Phase 5 Step 1 offline evaluation is verified on Windows.
Step 2 real retrieval is also verified on Windows. Step 3's final fixed-context
live answer run passed 10/10 checks and stored-output review after a quotation
prompt correction. Step 4 Windows tests and all eight live calibration cases
passed. A subsequent diagnostic captured spliced quotes and unsupported full
marks for an incomplete interactive answer. The strengthened v2 prompt/rubric
passed the targeted recheck. A full-suite attempt then passed five cases before
an InterviewLLMError stopped the run. [Safe error details and a one-case recheck](docs/phase5-interview-provider-error.md)
are prepared; remaining coverage and interactive completion are pending. See
[development progress](docs/progress.md) and [evaluation instructions](docs/phase5-evaluation.md).

Verified on Windows with Python 3.13.16:

- 317 tests and 200 subtests passed; 11 database tests intentionally skipped
  by the default offline command.
- All 11 PostgreSQL integration tests passed when enabled separately.
- Real local embeddings, indexing and retrieval passed; a new Python process
  retrieved the stored vectors successfully.
- Offline and live PostgreSQL/Groq document-answer demos passed, including
  a cited answer, unsupported-question abstention and an empty document scope.

Implemented capabilities:

- Validated settings, Groq generation and deterministic skill comparison.
- Bounded planning, independent input verification and execution.
- Explicit SQLite profile save/load/replace/delete and opt-in agent reuse.
- UTF-8 `.txt`/`.md` ingestion and traceable character chunks.
- Local BGE CPU embeddings with token limits and embedding-space fingerprints.
- PostgreSQL/pgvector persistence, atomic document replacement, deletion and
  cosine retrieval scoped to an owner and selected documents.
- Document Q&A that validates exact quotations and derives source citations.

The skill-comparison agent and document-Q&A agent have separate explicit entry
points. Document passages never become verified profile skills or silently
update memory. LangGraph, general iterative planning, FastAPI, Android,
authentication and cloud deployment are not implemented yet.

## Offline evaluation (Phase 5 Step 1)

From `backend`, using the existing environment:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate.py
```

This runs 26 versioned cases: 6 skill comparisons, 8 agent/memory cases and
12 document-answer cases. Real comparison, planner parsing, execution, SQLite
memory and citation validation run against scripted generation/retrieval.
No API key, Docker, model download or paid service is needed. A 100% pass rate
means these scripted contracts passed; it is not a live model accuracy score.

For a JSON report, add `--output data/evaluations/phase5-step1.json` with a new
filename on each run. The directory is already ignored. Exit codes are 0 for
all passed, 1 for failed checks, and 2 for a dataset or report-file error.
[Full instructions and remaining Phase 5 work](docs/phase5-evaluation.md).

Step 1 was verified on Windows: 348 passed, 11 skipped, 200 subtests;
26/26 scripted cases passed.

## Real retrieval evaluation (Phase 5 Step 2)

`backend/scripts/evaluate_retrieval.py` indexes 8 fictional study documents
using the cached local BGE model and PostgreSQL. It scores 13 labelled questions
and separately records 3 negative controls. Recall@3, Hit Rate@3 and MRR@3 use
actual retrieved chunks, with owner/document filtering and source-integrity
checks. The runner uses random evaluation owners and cleans up its documents.
No Groq calls or profile-memory writes occur. See the
[Step 2 run instructions](docs/phase5-retrieval-evaluation.md).

Step 2 is verified on Windows: 386 tests and 200 subtests passed, 13 database
tests intentionally skipped by default; the two new database tests passed
separately. Real Recall@3, Hit Rate@3 and MRR@3 were all 1.000 on the 13 labelled
questions. All five scope checks passed and evaluation cleanup completed.
The three unsupported questions still retrieved unrelated sources, with top
similarities about 0.448, 0.454 and 0.491. Similarity is not evidence sufficiency.

## Live answer evaluation (Phase 5 Step 3)

From `backend`, preview the selected cases without reading credentials or making
requests:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_answers.py
```

The suite has 10 fixed-context cases and needs at most 8 Groq requests when
explicitly enabled with `--live`. It covers supported evidence, the three
unsupported questions, conflicting sources, embedded instructions and zero-call
paths. Actual retrieval is not repeated in this step. The runner stops on the
first provider exception, has no automatic retries or paid fallback, and saves
completed cases for review. Automated passes never replace human review.

[Step 3 instructions](docs/phase5-answer-evaluation.md) explain how to run and
inspect the report. The original Step 3 Windows suite passed 423 tests and 200 subtests, with 13
database tests skipped. The first live run passed 9/10 cases; stored-output review
identified inserted ellipses that joined nonadjacent fragments in the two-source
case. Exact-quote validation correctly rejected that response.

A focused prompt clarification now requires uninterrupted source spans and
separate entries for disjoint evidence. The validator and evaluation labels are
unchanged. The updated preparation suite passes 429 tests and 200 subtests, with
13 database tests skipped. [Review and targeted recheck instructions](docs/phase5-answer-review-2026-11-07.md).
The user verified 429 tests and 200 subtests on Windows, with 13 intentional
skips. The targeted recheck passed 1/1; a separate full run with the updated
prompt passed 10/10 using 8 requests. Stored-output review agrees with all ten
results. Reports retain human review pending; this is assistant-assisted review
of a small observed set, not an independent sign-off or general accuracy claim.

## Mock interviews (Phase 5 Step 4)

A curated junior Android track has three questions on Room, Compose state and
Retrofit. Each answer is assessed against five explicit criteria, worth 0, 1 or
2 points each. The application validates candidate quotations and computes the
total. Scores describe answer coverage, not overall proficiency or hiring fitness.

```powershell
.\.venv\Scripts\python.exe scripts/mock_interview.py
.\.venv\Scripts\python.exe scripts/evaluate_interviews.py
```

Both commands preview without dotenv access or API calls. The evaluation has
nine cases in version 2 and at most eight live requests, including the observed
incomplete Room answer alongside the original eight cases. Interactive sessions use
one request per nonblank answer, up to three questions. No transcripts or profile
updates are saved. [Step 4 instructions](docs/phase5-mock-interviews.md) cover
explicit live commands, limits, rubric review and new report paths.

Preparation suite: 514 passed, 13 skipped, 200 subtests; 85 new offline tests.
Existing scripted contracts remain 26/26. No live interview or database calls
were made in the preparation workspace. The user subsequently verified 514 tests
and all eight live calibration cases on Windows. Assistant-assisted review agreed
with the stored grades and feedback. The interactive run then stopped on its
first nonblank answer because validation failed. The new diagnostic preserves
one response for review. After the Windows test-encoding correction, 532 tests
and 200 subtests passed on Windows, with 13 intentional skips. The captured
response inserted ellipses into two quotes and inferred content absent from the
answer. The quotation validator correctly rejected it. Version 2 clarifies
partial credit and adds the observed answer to evaluation. The new preparation
suite passed 541 tests, 13 skipped and 200 subtests, then the user verified the
same counts on Windows. The v2 targeted case passed and was reviewed. The full
attempt recorded five reviewed passes, one provider/completion error and three
unexecuted cases. The original 8/8 result belongs to version 1. A safe-error-detail
patch now passes 546 preparation tests, 13 skipped and 200 subtests. No complete
v2 run or Phase 5 completion is claimed.

## Stack

| Component | Current implementation / planned work |
| --- | --- |
| Agent | Python, Groq API, bounded planning and validated tool execution |
| Profile memory | Local SQLite |
| Document embeddings | FastEmbed 0.9.1, BAAI/bge-small-en-v1.5, CPU, 384 dimensions |
| Document storage | PostgreSQL 17 and pgvector 0.8.7 in local Docker |
| Backend API | FastAPI planned |
| Android | Kotlin, Compose, MVVM, StateFlow, Retrofit and Room planned |
| Deployment | Google Cloud Run planned; local database Compose setup verified |

## Development environment

From the repository root in PowerShell:

```powershell
py -3.13 -m venv backend\.venv
Set-Location backend
.\.venv\Scripts\python.exe -m pip install -e ".[dev,rag]"
.\.venv\Scripts\python.exe -m pip check

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
}

.\.venv\Scripts\python.exe -m pytest -q
```

Use the `.venv` interpreter directly if PowerShell blocks activation. The rag
extra adds fastembed==0.9.1 and psycopg[binary]==3.3.8. Direct dependencies are
pinned in pyproject.toml. requirements-dev-windows.txt is an earlier Windows
development snapshot; it has not been refreshed into a complete Phase 4
dependency lock. Linux deployment and a fresh production build remain to be
validated separately.

## Configuration

Local LLM configuration belongs in backend/.env. Commit only .env.example
with empty credentials. Environment variables use the CAREERPILOT_ prefix
and override dotenv values.

The loader requires an explicit dotenv path:

```python
from pathlib import Path
from careerpilot.config import load_settings

# When running from backend:
settings = load_settings(env_file=Path('.env'))
```

Calling load_settings() reads process environment variables and defaults only.
The default provider is mock, a configuration value rather than an implemented
mock client. Offline tests and demos explicitly inject scripted generation.

Groq development settings, edited only in backend/.env:

```dotenv
CAREERPILOT_APP_ENV=development
CAREERPILOT_LLM_PROVIDER=groq
CAREERPILOT_LLM_MODEL=openai/gpt-oss-120b
CAREERPILOT_LLM_API_KEY=<your-private-groq-key>
CAREERPILOT_LLM_TIMEOUT_SECONDS=30
```

The user has confirmed a Groq Free plan. Quotas and model availability are
provider-controlled; no paid fallback is implemented. Live configuration
validation does not verify the key with Groq. Automatic retries are disabled.

## Run document RAG locally

First follow [database setup](docs/phase4-database-setup.md) to create the ignored
infra/postgres/.env password file. With Docker Desktop running, start or resume
the database from the repository root:

```powershell
docker compose --env-file infra/postgres/.env -f infra/postgres/compose.yaml up -d --wait --wait-timeout 120
```

The database listens on 127.0.0.1:5433 and stores data in a named Docker volume.
Profile memory continues to use SQLite; it has not been migrated to PostgreSQL.

From backend, populate the local model cache on the first run if necessary:

```powershell
.\.venv\Scripts\python.exe scripts/embedding_demo.py --allow-download
```

Subsequent runs use cached files by default. Then:

```powershell
.\.venv\Scripts\python.exe scripts/retrieval_demo.py
.\.venv\Scripts\python.exe scripts/retrieval_demo.py --query-only
.\.venv\Scripts\python.exe scripts/grounded_answer_demo.py
.\.venv\Scripts\python.exe scripts/grounded_answer_demo.py --live
```

The first command indexes two illustrative sources. The query-only command
reads their stored vectors from a separate process. Grounded-answer demo
defaults to scripted offline fixtures; --live uses real retrieval and makes
two Groq calls. Live RAG sends the questions and selected passage text to Groq.
Its configuration path is resolved from the script to backend/.env.

Run the database tests explicitly from backend:

```powershell
$env:CAREERPILOT_RUN_DB_TESTS = "1"
try {
    .\.venv\Scripts\python.exe -m pytest tests/test_vector_store_integration.py -q
}
finally {
    Remove-Item Env:\CAREERPILOT_RUN_DB_TESTS -ErrorAction SilentlyContinue
}
```

## Public Python entry points

- careerpilot.llm.generate_text(settings, prompt)
- careerpilot.tool_calling.run_skill_comparison(settings, prompt)
- careerpilot.agent.run_agent(settings, request, ...): bounded skill comparison
  and learning advice, optionally using saved profile skills.
- careerpilot.document_agent.run_document_agent(settings, question, ...):
  explicit owner/document scope, one retrieval and at most one generation call.
- careerpilot.retrieval.RetrievalService: document indexing and scoped retrieval.

Skill comparison uses explicit structured lists and does not infer synonyms or
proficiency. Required skills never come from a saved goal or job title. The
successful comparison path uses at most two generation calls and one tool call.
Document answers contain verified exact source excerpts; quote matching checks
provenance, while relevance, completeness and source truth still need evaluation.

## Security and limits

- Never commit credentials, private documents, local environment files, model
  caches or database data. API keys belong only in the Python backend.
- SecretStr provides masking, not encryption. Do not log raw settings inputs,
  provider bodies or complete validation-error payloads.
- Retrieved text is untrusted data. Document Q&A has no tools or profile writes.
- Owner IDs are application filters, not authentication or row-level security.
- The local PostgreSQL bootstrap user has development privileges; production
  roles, access control, backups and deployment hardening remain future work.
- The English embedding model is not a verified multilingual solution. PDF/DOCX
  ingestion, approximate vector indexes and free-form document-answer synthesis
  are outside the current implementation.
- Similarity is not a confidence percentage. The demos are smoke checks, not
  broad evaluation or proof that every model response is correct.

## Project records

- [Progress and roadmap](docs/progress.md)
- [Phase 3 profile memory](docs/phase3-memory.md)
- [Local embeddings](docs/phase4-embeddings.md)
- [PostgreSQL setup](docs/phase4-database-setup.md)
- [Vector storage and retrieval](docs/phase4-vector-store.md)
- [Cited document answers](docs/phase4-grounded-answers.md)
- [ADR 0001: AI-first foundation](docs/decisions/0001-ai-first-foundation.md)
- [ADR 0002: original provider decision](docs/decisions/0002-free-tier-provider.md)
- [ADR 0003: Groq replacement](docs/decisions/0003-groq-phase1.md)
- [ADR 0004: bounded planning](docs/decisions/0004-bounded-planning-phase2.md)
- [ADR 0005: local profile memory](docs/decisions/0005-local-profile-memory-phase3.md)
- [ADR 0006: local document RAG](docs/decisions/0006-local-document-rag-phase4.md)

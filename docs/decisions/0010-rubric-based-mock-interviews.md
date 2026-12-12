# ADR 0010: bounded practice interviews with explicit rubric judgments

Status: Version 1 Windows/calibration verified; version 2 prompt/rubric follow-up
prepared after an interactive diagnostic failure; live verification pending.
Date: 2026-11-07

## Context

The final fixed-context document-answer evaluation passed its ten checks and
assistant-assisted stored-output review. Phase 5 also calls for mock interviews
and explicit scoring. Existing profile skill lists must not silently become
proficiency ratings or be overwritten by model-generated assessments.

## Decision

Start with a curated junior Android track containing three questions and five
anchored criteria per question. Ask Groq for criterion judgments with literal
candidate-answer evidence, not numeric totals. Validate shape and provenance;
derive points in the application using not_met=0, partial=1 and met=2. Scores
describe the submitted answer's rubric coverage only. Give curated improvement
targets/reference answers alongside model rationales.

Keep sessions sequential and in memory, limited to three questions. Only a valid
score advances the session. Blank input has no score and no model call; invalid
output remains unscored. The CLI stops on invalid assessment/provider failure
without retrying. No profile access, transcript storage or document retrieval.

Add eight fictional calibration cases with predeclared per-criterion labels:
three strong answers, one partial, one incorrect, one off-topic, one injected
instruction and one blank. Default CLI only previews. Live evaluation requires
explicit opt-in, existing Groq settings, a new report filename and a bounded
budget (seven planned requests, hard cap eight). Stop on provider/runtime error,
checkpoint completed cases, retain failed/not-run cases in the denominator.

## Consequences

- Scoring structure and application totals are testable without API calls.
- Exact evidence prevents fabricated quotations but does not prove good grading.
  Model levels, relevance and rationales still require semantic review.
- Reports fingerprint the bank, dataset and prompt, with actual responses and
  fixed inputs. They always retain human review pending.
- One small fixed set cannot establish stable grading, fairness, broad technical
  coverage, proficiency or general resistance to injected instructions.
- No runtime dependency, database or existing agent behavior change is required.
- FastAPI, Android integration, persistence, adaptive follow-up and additional
  tracks remain later work. Phase 5 is not complete on offline tests alone.

Preparation evidence: 85 new tests passed; complete suite 514 passed, 13 skipped,
200 subtests. Existing offline contracts remain 26/26. No live interview requests
or database tests were performed in the preparation workspace.

## Captured interactive failure follow-up

A diagnostic response spliced two candidate quotations and overgraded incomplete
coverage. Keep the validator and score derivation unchanged. Version 2 explicitly
requires every component of a full-credit anchor, accurate rationales and copied
literal spans. Clarify two partial-credit anchors without changing full-credit
requirements. Preserve v1 files and add the observed answer to a nine-case v2
suite (eight requests maximum). Original eight gold labels remain unchanged.
Nine new regressions bring the preparation suite to 541 tests, 13 skipped and
200 subtests. The original v1 8/8 live run is historical evidence; no v2 live
success is claimed. See the captured-response review and bounded recheck.

# ADR 0009: isolate live answer decisions with fixed contexts and a request cap

Status: Verified for the observed fixed-context suite. Original run 9/10;
quote-corrected targeted recheck 1/1; separate complete updated-prompt run 10/10.
Date: 2026-11-06

## Context

Step 2's real retrieval baseline passed all ranking gates and scope controls.
Its unsupported questions nevertheless returned unrelated sources with top
similarities approximately 0.448, 0.454 and 0.491. These observations cannot
justify a calibrated similarity cutoff or establish correct model abstention.

## Decision

Add ten fixed-context cases exercising the production document agent and Groq
evidence selector. Three supported cases, three unsupported cases, a conflict
and an embedded-command case require at most eight live generation attempts.
Two application controls require zero calls. Preserve the observed unsupported
source order. Do not rerun embeddings or SQL in this layer.

Preview without dotenv/API access by default. Require explicit `--live`, valid
existing Groq settings and a new report filename for live execution. Impose an
absolute cap of eight requests, allow smaller explicit subsets, stop after a
provider/runtime exception, and make no automatic retries or paid fallback.
Reserve output before requests and checkpoint completed cases.

Score outcomes, exact labelled evidence spans, citation integrity and call
counts. Distinguish a valid model refusal from invalid-output rejection or a
provider error. Include fixed contexts and bounded returned model text for human
review; do not claim semantic correctness from exact-string checks alone.

## Consequences

- Live model behavior can be inspected independently of retrieval variations.
- The result is a fixed-context answer-selection evaluation, not an end-to-end
  RAG score, calibrated confidence estimate or general robustness guarantee.
- All automated passes still require human review of meaning and completeness.
- Existing free-tier limits can interrupt a run; partial reports retain failed
  and not-run cases without inflating the selected-case pass rate.
- No production module, model prompt, schema, dependency pin or profile storage
  behavior is changed by the evaluator. Mock interview scoring remains separate.

## Follow-up after the first live run

The report `answers-20261107-032945-833.json` contains a two-source answer with
inserted ellipses joining nonadjacent source fragments. The JSON shape is valid,
but quotation validation correctly rejects both assembled strings. Stored-output
review agrees with the other nine cases in this observed run.

Clarify the shared `SYSTEM_PROMPT`: copy one uninterrupted span per quote, use
separate entries for separated spans and combine independently supported quotes
for multi-part questions. This is a follow-up prompt change, separate from the
initial evaluator implementation. Keep validation, labels, model and retry
behavior unchanged. Add regressions and recheck the failed live case first with
one request. Retain the initial 9/10 report; do not combine results across prompt
hashes into a claimed full-suite pass. The subsequent independent complete
updated-prompt run `answers-final-20261107-034218-704.json` passed 10/10 using
eight requests. Assistant-assisted stored-output review agreed with all cases.
Original reports retain human review pending. See the detailed review record.

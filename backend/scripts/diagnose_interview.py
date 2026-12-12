"""Preview one answer; --live saves one new scoring attempt for diagnosis."""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

from careerpilot.config import load_settings
from careerpilot.interviews import (INTERVIEW_SYSTEM_PROMPT, MAX_ANSWER_CHARS,
    MAX_ASSESSMENT_CHARS, InterviewLLMError, assess_interview_answer, generate_interview_judgments,
    load_question_bank)


def main(argv=None) -> int:
    backend = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--answer-file', type=Path, required=True)
    parser.add_argument('--question', default='room-basics')
    parser.add_argument('--bank', type=Path, default=backend / 'interviews/questions-v2.json')
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--env-file', type=Path, default=backend / '.env')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        bank = load_question_bank(args.bank)
        question = next((q for q in bank.questions if q.id == args.question), None)
        if question is None:
            raise ValueError('Unknown question')
        with args.answer_file.open('rb') as stream:
            raw_bytes = stream.read(4 * MAX_ANSWER_CHARS + 4)
        if len(raw_bytes) > 4 * MAX_ANSWER_CHARS + 3:
            raise ValueError('Answer file too large')
        # Preserve punctuation, spaces and line endings: evidence matches these bytes decoded as text.
        answer = raw_bytes.decode('utf-8-sig')
        if len(answer) > MAX_ANSWER_CHARS or '\x00' in answer:
            raise ValueError('Invalid answer')
        if args.output is not None and args.output.exists():
            raise ValueError('Existing output')
        if args.live and args.output is None:
            raise ValueError('Missing output')
    except (OSError, ValueError):
        print('Check the question, UTF-8 answer file (at most 6000 characters, no NUL), and new --output path.',
              file=sys.stderr)
        return 2
    planned = int(bool(answer.strip()))
    if not args.live:
        print(f'Preview only: {question.id}; {len(answer)} answer characters; at most {planned} Groq request.')
        print('No dotenv read, model request or report write. --live saves the answer and returned model text.')
        return 0
    try:
        settings = load_settings(env_file=args.env_file)
        if settings.llm_provider != 'groq':
            raise ValueError('Groq required')
    except (OSError, ValueError):
        print('Could not load the existing Groq configuration.', file=sys.stderr)
        return 2
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        stream = args.output.open('x', encoding='utf-8', newline='\n')
    except OSError:
        print('Could not create a new report. No model requests made.', file=sys.stderr)
        return 2
    canonical = json.dumps(bank.model_dump(), sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    report = dict(report_schema_version=1, mode='live-groq-interview-diagnostic', status='in_progress',
        generated_at_utc=datetime.now(timezone.utc).isoformat(), provider=settings.llm_provider,
        model=settings.llm_model, bank_id=bank.bank_id, bank_sha256=sha256(canonical.encode()).hexdigest(),
        system_prompt_sha256=sha256(INTERVIEW_SYSTEM_PROMPT.encode()).hexdigest(),
        question=question.model_dump(), answer=answer, human_review_status='pending',
        request_budget=dict(maximum=1, planned=planned, attempted=0, automatic_retries=0),
        raw_model_responses=[], limitations=[
            'This is a new observation, not recovery of an earlier unsaved response.',
            'A scored result is not an automated judgment of semantic correctness.',
            'Partial reports do not prove whether the provider received a request.'])
    print(f'Live diagnostic: at most {planned} Groq request; no retries. Saving answer and model text to {args.output}')
    try:
        with stream:
            def save():
                stream.seek(0)
                stream.truncate()
                stream.write(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
                stream.flush()

            def capture(config, prompt):
                if report['request_budget']['attempted'] >= planned:
                    raise RuntimeError('Request budget exceeded')
                report['request_budget']['attempted'] += 1
                # Save before calling; a failed write must not spend a provider request.
                save()
                raw = generate_interview_judgments(config, prompt)
                if isinstance(raw, str):
                    report['raw_model_responses'].append(dict(text=raw[:MAX_ASSESSMENT_CHARS],
                        truncated=len(raw) > MAX_ASSESSMENT_CHARS))
                else:
                    report['raw_model_responses'].append(dict(type=type(raw).__name__))
                # Preserve completed output even if assessment fails afterward.
                save()
                return raw

            save()
            try:
                result = assess_interview_answer(settings, question, answer, generator=capture)
                report.update(status=result.status, result=asdict(result))
            except OSError:
                raise
            except Exception as exc:
                report.update(status='error', error_type=type(exc).__name__)
                if isinstance(exc, InterviewLLMError):
                    report.update(exc.report_details())
            save()
    except OSError:
        print('Report write failed. Inspect the file before any further request.', file=sys.stderr)
        return 2
    print(f"Diagnostic result: {report['status']}; requests attempted: {report['request_budget']['attempted']}/1")
    if report['status'] == 'error':
        print(f"Error details: {report.get('error_code', 'unspecified')}; "
              f"HTTP={report.get('provider_http_status')}; finish_reason={report.get('finish_reason')}")
    print('Review the report even if scoring succeeded; this does not explain the earlier unsaved failure.')
    print(f'Report: {args.output}')
    return 2 if report['status'] == 'error' else 1 if report['status'] == 'unscored' else 0


if __name__ == '__main__':
    raise SystemExit(main())

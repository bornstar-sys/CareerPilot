"""Preview tracks by default; --live starts a bounded in-memory practice interview."""
import argparse
from pathlib import Path
import sys

from careerpilot.config import load_settings
from careerpilot.interviews import InterviewLLMError, InterviewSession, load_question_bank


def main(argv=None) -> int:
    backend = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=backend / "interviews/questions-v2.json")
    parser.add_argument("--track", default="android-junior")
    parser.add_argument("--questions", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--env-file", type=Path, default=backend / ".env")
    args = parser.parse_args(argv)
    try:
        bank = load_question_bank(args.bank)
        session = InterviewSession(bank, args.track, limit=args.questions)
    except ValueError:
        print("Could not select the interview track or load its question bank.", file=sys.stderr)
        return 2
    if not args.live:
        for track in bank.tracks:
            print(f"{track.id}: {track.title} ({len(track.question_ids)} questions)")
        print(f"Preview only. --live starts up to {args.questions} questions, one Groq request per nonblank answer.")
        return 0
    try:
        settings = load_settings(env_file=args.env_file)
        if settings.llm_provider != "groq":
            raise ValueError("Groq required")
    except (ValueError, OSError):
        print("Could not load the existing Groq settings.", file=sys.stderr)
        return 2
    print(f"Practice interview: {session.track_title}")
    print("Answer each question in one paragraph. Enter /quit to finish early.")
    print("Scores describe this answer's rubric coverage. This session is not saved.")
    while (question := session.current_question) is not None:
        print(f"\nQuestion {len(session.attempts) + 1}: {question.prompt}")
        try:
            answer = input("Your answer: ")
        except (EOFError, KeyboardInterrupt):
            print("\nInterview ended.")
            break
        if answer.strip() == "/quit":
            break
        try:
            result = session.submit(settings, answer)
        except InterviewLLMError as exc:
            details = exc.report_details()
            print(f"Scoring request failed [{details['error_code']}]. "
                  f"HTTP={details.get('provider_http_status')}; finish_reason={details.get('finish_reason')}. "
                  "The session stopped without retrying.", file=sys.stderr)
            return 2
        except ValueError:
            print("Use an answer of at most 6000 characters without NUL characters.")
            continue
        if result.status == "needs_answer":
            print("Please enter an answer. No scoring request was made.")
            continue
        if result.status == "unscored":
            print("The assessment could not be validated. No score was assigned; the session has stopped.")
            return 1
        print(f"Practice score: {result.points}/{result.max_points}")
        for item in result.criteria:
            print(f"  {item.title}: {item.points}/2 - {item.rationale}")
            if item.improvement:
                print(f"    Improve: {item.improvement}")
        print(f"Reference answer: {question.reference_answer}")
    summary = session.summary()
    print(f"\nScored answers: {summary['scored_answers']}/{summary['questions']}")
    if summary["scored_answers"]:
        print(f"Total over scored answers: {summary['points']}/{summary['max_points_scored']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

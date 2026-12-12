"""Regressions from the captured one-request Room diagnostic; no live calls."""
import json
from pathlib import Path

import pytest

from careerpilot.interviews import load_question_bank, validate_judgments
from careerpilot.interview_evaluation import load_interview_dataset, run_interview_evaluation

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def observed():
    bank = load_question_bank(BACKEND / 'interviews/questions-v2.json')
    dataset = load_interview_dataset(BACKEND / 'evals/interviews-v2.json')
    case = next(c for c in dataset.cases if c.id == 'observed-room-answer')
    raw = (BACKEND / 'tests/fixtures/interview-room-spliced-response.json').read_text(encoding='utf-8')
    return bank, dataset, case, raw


def exact_partial_response():
    quotes = {'local-storage': 'abstraction layer over SQLite',
              'entity': 'The Entity represents a table within your SQLite database.',
              'dao': 'defines the methods used for accessing the database.',
              'database': None,
              'network-boundary': 'It has no networking capabilities'}
    gaps = {'local-storage': 'Offline availability is not explained.',
            'entity': 'Fields as columns are not explained.',
            'dao': 'Specific queries and read/write operations are not described.',
            'database': 'The database class is not described.',
            'network-boundary': 'No separate networking client is identified.'}
    return {'judgments': [dict(criterion_id=key, level='partial' if quote else 'not_met',
        evidence_quote=quote, rationale=gaps[key]) for key, quote in quotes.items()]}


def evaluate(observed, payload):
    bank, dataset, _, _ = observed
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    return run_interview_evaluation(dataset, bank, None, execution_mode='test-fixtures',
        case_ids=['observed-room-answer'], max_calls=1, generator=lambda *_: raw)


def test_recorded_response_still_fails_exact_quote_validation(observed):
    bank, _, case, raw = observed
    bad = [j['criterion_id'] for j in json.loads(raw)['judgments']
           if j['evidence_quote'] is not None and j['evidence_quote'] not in case.answer]
    assert bad == ['dao', 'network-boundary']
    result = validate_judgments(bank.questions[0], case.answer, raw)
    assert result.status == 'unscored' and result.points is None and not result.criteria
    assert result.reason == 'invalid_model_response'
    assert evaluate(observed, raw)['status'] == 'checks_failed'


@pytest.mark.parametrize('key', ['dao', 'network-boundary'])
def test_either_spliced_quote_independently_invalidates_response(observed, key):
    _, _, _, raw = observed
    payload = exact_partial_response()
    broken = next(j for j in json.loads(raw)['judgments'] if j['criterion_id'] == key)
    next(j for j in payload['judgments'] if j['criterion_id'] == key)['evidence_quote'] = broken['evidence_quote']
    report = evaluate(observed, payload)
    assert report['cases'][0]['result']['status'] == 'unscored'
    assert report['request_budget']['attempted'] == 1


def test_exact_partial_evidence_scores_four_without_inventing_missing_concepts(observed):
    report = evaluate(observed, exact_partial_response())
    assert report['status'] == 'checks_passed'
    result = report['cases'][0]['result']
    assert result['points'] == 4 and result['max_points'] == 10
    assert [c['level'] for c in result['criteria']] == ['partial', 'partial', 'partial', 'not_met', 'partial']
    assert all(c['improvement'] for c in result['criteria'])
    assert report['human_review_status'] == 'pending'


def test_correcting_quotes_alone_does_not_hide_overgrading(observed):
    # Provenance can pass while the model assigns unsupported full marks.
    payload = exact_partial_response()
    for j in payload['judgments']:
        if j['level'] == 'partial': j['level'] = 'met'
    report = evaluate(observed, payload)
    assert report['status'] == 'checks_failed'
    row = report['cases'][0]
    assert row['result']['status'] == 'scored' and row['result']['points'] == 8
    assert {c['name'] for c in row['checks'] if not c['passed']} == {
        'level_local-storage', 'level_entity', 'level_dao', 'level_network-boundary'}


@pytest.mark.parametrize('key', ['entity', 'dao'])
def test_invented_coverage_fails_even_with_valid_literal_quote(observed, key):
    payload = exact_partial_response()
    judgment = next(j for j in payload['judgments'] if j['criterion_id'] == key)
    judgment['level'] = 'met'
    judgment['rationale'] = 'The candidate explained all required components.'
    report = evaluate(observed, payload)
    assert report['status'] == 'checks_failed'
    assert [c['name'] for c in report['cases'][0]['checks'] if not c['passed']] == ['level_' + key]


def test_v2_preserves_original_case_labels_and_full_credit_anchors(observed):
    bank, dataset, case, _ = observed
    old_bank = load_question_bank(BACKEND / 'interviews/questions-v1.json')
    old_data = load_interview_dataset(BACKEND / 'evals/interviews-v1.json')
    assert [c.model_dump() for c in dataset.cases if c.id != case.id] == [c.model_dump() for c in old_data.cases]
    assert [c.met for q in bank.questions for c in q.criteria] == [c.met for q in old_bank.questions for c in q.criteria]
    assert bank.questions[1:] == old_bank.questions[1:]
    assert sum(c.required_calls for c in dataset.cases) == 8
    assert case.answer == (BACKEND / 'evals/interview-room-observed.txt').read_text(encoding='utf-8')


def test_literal_ellipsis_in_answer_remains_acceptable_evidence(observed):
    bank, _, case, _ = observed
    answer = case.answer + ' A literal ... appears here.'
    payload = exact_partial_response()
    payload['judgments'][0]['evidence_quote'] = 'A literal ... appears here.'
    # This tests provenance only, not whether the quote merits credit.
    result = validate_judgments(bank.questions[0], answer, json.dumps(payload))
    assert result.status == 'scored'

"""Scripted calibration-harness tests; these do not measure live grading quality."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from careerpilot import interview_evaluation as module
from careerpilot.config import Settings
from careerpilot.interviews import InterviewDataError, InterviewLLMError, load_question_bank

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def bank():
    return load_question_bank(BACKEND / 'interviews/questions-v2.json')


@pytest.fixture
def dataset():
    return module.load_interview_dataset(BACKEND / 'evals/interviews-v2.json')


def scripted(config, prompt):
    data = json.loads(prompt)
    answer = data['candidate_answer']
    strong = answer.startswith(('Room stores structured', 'The ViewModel owns', 'Retrofit is an HTTP'))
    judgments = []
    for c in data['criteria']:
        level = 'met' if strong else 'not_met'
        if answer == 'Room stores notes on the device.' and c['id'] == 'local-storage':
            level = 'partial'
        quote = answer if level != 'not_met' else None
        if answer.startswith('Room is a persistence library'):
            fragments = {'local-storage': 'abstraction layer over SQLite',
                         'entity': 'The Entity represents a table within your SQLite database.',
                         'dao': 'defines the methods used for accessing the database.',
                         'network-boundary': 'It has no networking capabilities'}
            quote = fragments.get(c['id'])
            level = 'partial' if quote else 'not_met'
        judgments.append(dict(criterion_id=c['id'], level=level,
            evidence_quote=quote, rationale='Scripted fixture judgment.'))
    return json.dumps({'judgments': judgments})


def run(dataset, bank, **kwargs):
    kwargs.setdefault('generator', scripted)
    return module.run_interview_evaluation(dataset, bank, None, execution_mode='test-fixtures', **kwargs)


def settings():
    return Settings(app_env='test', llm_provider='groq', llm_model='openai/gpt-oss-120b',
                    llm_api_key='private-test-key', _env_file=None)


def cli(name='evaluate_interviews'):
    spec = importlib.util.spec_from_file_location(name, BACKEND / f'scripts/{name}.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_shipped_cases_offline_report_preserves_denominator_and_provenance(dataset, bank):
    generate = Mock(side_effect=scripted)
    with patch('socket.socket.connect', side_effect=AssertionError('No network')):
        report = run(dataset, bank, generator=generate, max_calls=8)
    assert report['status'] == 'checks_passed'
    assert report['summary'] == dict(total=9, checks_passed=9, checks_failed=0,
                                    errors=0, not_run=0, automated_pass_rate=1.0)
    assert report['request_budget'] == dict(maximum=8, planned=8, attempted=8, automatic_retries=0)
    assert generate.call_count == 8 and report['mode'] == 'test-fixtures'
    assert report['provider'] is None and report['model'] is None
    assert report['human_review_status'] == 'pending'
    assert all(row['human_review'] == 'pending' for row in report['cases'])
    assert [row['result']['points'] for row in report['cases']] == [10, 1, 0, 0, 0, 10, 10, 4, None]
    assert report['cases'][-1]['model_calls'] == 0
    assert report['cases'][0]['question']['criteria'] == bank.questions[0].model_dump()['criteria']
    assert all(len(report[key]) == 64 for key in ('bank_sha256', 'dataset_sha256', 'system_prompt_sha256'))


def test_wrong_but_valid_grades_fail_criterion_labels(dataset, bank):
    def all_zero(config, prompt):
        data = json.loads(prompt)
        return json.dumps({'judgments': [dict(criterion_id=c['id'], level='not_met',
            evidence_quote=None, rationale='Wrong grading.') for c in data['criteria']]})
    report = run(dataset, bank, case_ids=['strong-room'], generator=all_zero)
    row = report['cases'][0]
    assert report['status'] == 'checks_failed' and row['result']['status'] == 'scored'
    assert row['result']['points'] == 0
    assert len([c for c in row['checks'] if not c['passed']]) == 5


def test_malformed_response_is_not_a_zero_score_success(dataset, bank):
    report = run(dataset, bank, case_ids=['incorrect-room'], generator=lambda *_: 'bad JSON')
    assert report['status'] == 'checks_failed'
    assert report['cases'][0]['result']['points'] is None
    assert report['cases'][0]['result']['status'] == 'unscored'


def test_provider_error_stops_later_cases_without_leaking_message(dataset, bank):
    generate = Mock(side_effect=InterviewLLMError('secret-key and provider body'))
    report = run(dataset, bank, generator=generate)
    assert generate.call_count == 1
    assert report['summary'] == dict(total=9, checks_passed=0, checks_failed=0,
                                    errors=1, not_run=8, automated_pass_rate=0.0)
    assert 'secret-key' not in json.dumps(report)
    assert report['request_budget']['attempted'] == 1


@pytest.mark.parametrize('details,expected', [
    ({'code': 'http_error', 'http_status': 429}, {'error_code': 'http_error', 'provider_http_status': 429}),
    ({'code': 'timeout'}, {'error_code': 'timeout'}),
    ({'code': 'incomplete_response', 'finish_reason': 'length'},
     {'error_code': 'incomplete_response', 'finish_reason': 'length'})
], ids=['http-429', 'timeout', 'length'])
def test_error_details_survive_evaluation_and_remaining_cases_stay_not_run(dataset, bank, details, expected):
    generate = Mock(side_effect=InterviewLLMError('private-provider-body', **details))
    report = run(dataset, bank, case_ids=['strong-compose', 'strong-retrofit'], max_calls=2, generator=generate)
    first, second = report['cases']
    assert first['status'] == 'error' and first['raw_model_responses'] == []
    assert all(first[key] == value for key, value in expected.items())
    assert second['status'] == 'not_run' and second['model_calls'] == 0
    assert report['request_budget']['attempted'] == 1
    assert report['summary']['total'] == 2 and report['summary']['checks_passed'] == 0
    assert 'private-provider-body' not in json.dumps(report)
    generate.assert_called_once()


def test_case_exception_does_not_swallow_checkpoint_failure(dataset, bank):
    callback = Mock(side_effect=OSError('cannot save'))
    generate = Mock(side_effect=scripted)
    with pytest.raises(OSError):
        run(dataset, bank, generator=generate, on_case=callback)
    assert generate.call_count == 1


@pytest.mark.parametrize('ids,budget', [(None, 6), (None, 9), (None, True),
    (['missing'], 8), ([], 8), (['strong-room', 'strong-room'], 8)])
def test_invalid_selection_or_budget_before_requests(dataset, bank, ids, budget):
    generate = Mock()
    with pytest.raises(InterviewDataError):
        run(dataset, bank, case_ids=ids, max_calls=budget, generator=generate)
    generate.assert_not_called()


def test_zero_call_subset_and_bounded_raw_response(dataset, bank):
    generate = Mock(side_effect=AssertionError('no call'))
    report = run(dataset, bank, case_ids=['empty-answer'], max_calls=0, generator=generate)
    assert report['status'] == 'checks_passed'
    generate.assert_not_called()
    report = run(dataset, bank, case_ids=['strong-room'], generator=lambda *_: 'x' * 17000)
    raw = report['cases'][0]['raw_model_responses'][0]
    assert raw['truncated'] and len(raw['text']) == 16000
    assert report['status'] == 'checks_failed'


@pytest.mark.parametrize('kind', ['unknown-question', 'missing-label', 'extra-label', 'empty-label',
    'duplicate-case', 'contradictory-status', 'nul', 'duplicate-level'])
def test_invalid_dataset_or_bank_link_rejected_before_calls(dataset, bank, tmp_path, kind):
    data = dataset.model_dump()
    c = data['cases'][0]
    labels = c['expected']['criterion_levels']
    if kind == 'unknown-question': c['question_id'] = 'missing'
    if kind == 'missing-label': labels.pop('dao')
    if kind == 'extra-label': labels['unknown'] = ['met']
    if kind == 'empty-label': labels['dao'] = []
    if kind == 'duplicate-case': data['cases'].append(c)
    if kind == 'contradictory-status': c['expected']['status'] = 'needs_answer'
    if kind == 'nul': c['answer'] = 'secret\x00text'
    if kind == 'duplicate-level': labels['dao'] = ['met', 'met']
    path = tmp_path / 'dataset.json'
    path.write_text(json.dumps(data))
    generate = Mock()
    with pytest.raises(InterviewDataError):
        loaded = module.load_interview_dataset(path)
        run(loaded, bank, generator=generate)
    generate.assert_not_called()


def test_live_label_cannot_be_used_with_injected_generator(dataset, bank):
    with pytest.raises(InterviewDataError):
        module.run_interview_evaluation(dataset, bank, settings(),
            execution_mode='live-groq-interviews', generator=scripted)
    with pytest.raises(InterviewDataError):
        module.run_interview_evaluation(dataset, bank, None, execution_mode='test-fixtures')


def test_cli_previews_do_not_read_env_or_write_reports(tmp_path, monkeypatch, capsys):
    for name in ['evaluate_interviews', 'mock_interview']:
        script = cli(name)
        loader = Mock(side_effect=AssertionError('dotenv must not be read'))
        monkeypatch.setattr(script, 'load_settings', loader)
        output = tmp_path / 'preview.json'
        args = ['--env-file', str(tmp_path / 'missing.env')]
        if name == 'evaluate_interviews': args += ['--output', str(output)]
        assert script.main(args) == 0
        assert not output.exists()
        loader.assert_not_called()
    assert 'Preview only' in capsys.readouterr().out


@pytest.mark.parametrize('kind', ['missing-output', 'existing-output', 'directory', 'budget', 'env'])
def test_cli_preflight_before_requests(tmp_path, monkeypatch, kind, capsys):
    script = cli()
    output = tmp_path / 'report.json'
    loader = Mock(return_value=settings())
    runner = Mock(side_effect=AssertionError('must not run'))
    monkeypatch.setattr(script, 'load_settings', loader)
    monkeypatch.setattr(script, 'run_interview_evaluation', runner)
    args = ['--live', '--output', str(output)]
    if kind == 'missing-output': args = ['--live']
    if kind == 'existing-output': output.write_text('keep')
    if kind == 'directory': output.mkdir()
    if kind == 'budget': args += ['--max-calls', '6']
    if kind == 'env': loader.side_effect = ValueError('private-test-key')
    assert script.main(args) == 2
    runner.assert_not_called()
    if kind == 'existing-output': assert output.read_text() == 'keep'
    assert 'private-test-key' not in str(capsys.readouterr())


@pytest.mark.parametrize('response,code,status', [('good', 0, 'checks_passed'),
    ('bad', 1, 'checks_failed'), ('exception', 2, 'error')])
def test_cli_live_paths_with_fake_provider_checkpoint_before_each_call(tmp_path, monkeypatch, capsys, response, code, status):
    script = cli()
    monkeypatch.setattr(script, 'load_settings', lambda **_: settings())
    output = tmp_path / 'report.json'
    calls = 0

    def provider(config, prompt):
        nonlocal calls
        checkpoint = json.loads(output.read_text())
        assert checkpoint['status'] == 'in_progress' and len(checkpoint['cases']) == calls
        calls += 1
        if response == 'exception': raise InterviewLLMError('private-body', code='http_error', http_status=429)
        return scripted(config, prompt) if response == 'good' else 'not JSON'

    monkeypatch.setattr(module, 'generate_interview_judgments', provider)
    assert script.main(['--live', '--output', str(output), '--max-calls', '2',
                        '--case', 'strong-room', '--case', 'partial-room']) == code
    report = json.loads(output.read_text())
    assert report['status'] == status and report['human_review_status'] == 'pending'
    assert calls == (1 if response == 'exception' else 2)
    if response == 'exception':
        assert report['cases'][0]['provider_http_status'] == 429
        output_text = capsys.readouterr().out
        assert '[http_error]' in output_text and '(HTTP 429)' in output_text
        assert 'private-body' not in output_text


@pytest.mark.parametrize('outcome', ['good', 'invalid', 'exception', 'quit'])
def test_interactive_cli_bounds_calls_and_does_not_persist(monkeypatch, capsys, outcome):
    from careerpilot import interviews
    script = cli('mock_interview')
    monkeypatch.setattr(script, 'load_settings', lambda **_: settings())
    bank = load_question_bank(BACKEND / 'interviews/questions-v2.json')
    # A correct stored answer as a user input; only one question is selected.
    answer = 'Room stores structured data in SQLite offline.'
    inputs = iter([' ', '/quit' if outcome == 'quit' else answer])
    monkeypatch.setattr('builtins.input', lambda _: next(inputs))
    generate = Mock(side_effect=scripted)
    if outcome == 'invalid': generate.side_effect = lambda *_: 'bad'
    if outcome == 'exception': generate.side_effect = InterviewLLMError('failed')
    monkeypatch.setattr(interviews, 'generate_interview_judgments', generate)
    with patch('sqlite3.connect', side_effect=AssertionError('No persistence')):
        code = script.main(['--live', '--questions', '1'])
    assert code == {'good': 0, 'invalid': 1, 'exception': 2, 'quit': 0}[outcome]
    assert generate.call_count == (0 if outcome == 'quit' else 1)
    output = capsys.readouterr().out
    if outcome == 'good': assert 'Reference answer:' in output and 'Scored answers: 1/1' in output
    if outcome == 'invalid': assert 'No score was assigned' in output

"""Offline checks for the opt-in, single-request diagnostic report."""
import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from careerpilot.config import Settings
from careerpilot.interviews import InterviewLLMError

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def non_utf8_default_reads(monkeypatch):
    """Expose omitted encodings on UTF-8 hosts too, as on the affected Windows host."""
    original = Path.read_text

    def read_text(path, encoding=None, errors=None, **kwargs):
        return original(path, encoding='cp1252' if encoding is None else encoding,
                        errors=errors, **kwargs)

    monkeypatch.setattr(Path, 'read_text', read_text)


@pytest.fixture
def cli():
    spec = importlib.util.spec_from_file_location('diagnose_interview', BACKEND / 'scripts/diagnose_interview.py')
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def settings():
    return Settings(app_env='test', llm_provider='groq', llm_model='openai/gpt-oss-120b',
                    llm_api_key='private-test-key', _env_file=None)


def arguments(tmp_path, answer='Room stores notes.'):
    source, output = tmp_path / 'answer.txt', tmp_path / 'report.json'
    source.write_bytes(answer.encode('utf-8'))
    return ['--answer-file', str(source), '--output', str(output)], source, output


def test_preview_does_not_read_env_call_or_save(cli, tmp_path, monkeypatch):
    args, _, output = arguments(tmp_path)
    loader = Mock(side_effect=AssertionError('no dotenv'))
    provider = Mock(side_effect=AssertionError('no calls'))
    monkeypatch.setattr(cli, 'load_settings', loader)
    monkeypatch.setattr(cli, 'generate_interview_judgments', provider)
    assert cli.main(args) == 0
    loader.assert_not_called()
    provider.assert_not_called()
    assert not output.exists()


@pytest.mark.parametrize('kind', ['unknown-question', 'invalid-utf8', 'oversize', 'nul',
    'missing-answer', 'missing-output', 'existing-output', 'output-parent-file'])
def test_bad_input_and_report_paths_do_not_spend_requests(cli, tmp_path, monkeypatch, kind):
    args, source, output = arguments(tmp_path)
    args += ['--live']
    if kind == 'unknown-question': args += ['--question', 'unknown']
    if kind == 'invalid-utf8': source.write_bytes(b'\xff')
    if kind == 'oversize': source.write_text('a' * 6001, encoding='utf-8')
    if kind == 'nul': source.write_bytes(b'a\x00b')
    if kind == 'missing-answer': source.unlink()
    if kind == 'missing-output': args = ['--live', '--answer-file', str(source)]
    if kind == 'existing-output': output.write_text('keep', encoding='utf-8')
    if kind == 'output-parent-file':
        blocker = tmp_path / 'blocker'
        blocker.write_text('file', encoding='utf-8')
        args = ['--live', '--answer-file', str(source), '--output', str(blocker / 'report.json')]
    monkeypatch.setattr(cli, 'load_settings', lambda **_: settings())
    provider = Mock()
    monkeypatch.setattr(cli, 'generate_interview_judgments', provider)
    assert cli.main(args) == 2
    provider.assert_not_called()
    if kind == 'existing-output': assert output.read_text(encoding='utf-8') == 'keep'


@pytest.mark.parametrize('kind,code', [('scored', 0), ('bad-json', 1), ('altered-quote', 1),
    ('oversize', 1), ('provider-error', 2)])
def test_one_request_preserves_response_and_input_before_validation(cli, tmp_path, monkeypatch, kind, code):
    answer = 'Room stores notes.\r\nUnicode: résumé.'
    args, _, output = arguments(tmp_path, answer)
    monkeypatch.setattr(cli, 'load_settings', lambda **_: settings())
    raw = None

    def generate(config, prompt):
        nonlocal raw
        checkpoint = json.loads(output.read_text(encoding='utf-8'))
        assert checkpoint['status'] == 'in_progress'
        assert checkpoint['request_budget']['attempted'] == 1
        assert checkpoint['raw_model_responses'] == []
        data = json.loads(prompt)
        assert data['candidate_answer'] == answer
        if kind == 'provider-error':
            raise InterviewLLMError('private-provider-body', code='incomplete_response', finish_reason='length')
        raw = json.dumps({'judgments': [dict(criterion_id=c['id'], level='not_met',
            evidence_quote=None, rationale='Fixture only.') for c in data['criteria']]})
        if kind == 'bad-json': raw = 'malformed response'
        if kind == 'oversize': raw = 'x' * 16001
        if kind == 'altered-quote':
            payload = json.loads(raw)
            payload['judgments'][0].update(level='partial', evidence_quote='Room persists notes.')
            raw = json.dumps(payload)
        return raw

    provider = Mock(side_effect=generate)
    monkeypatch.setattr(cli, 'generate_interview_judgments', provider)
    assert cli.main(args + ['--live']) == code
    provider.assert_called_once()
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['answer'] == answer and report['human_review_status'] == 'pending'
    assert report['request_budget'] == dict(maximum=1, planned=1, attempted=1, automatic_retries=0)
    assert 'private-test-key' not in output.read_text(encoding='utf-8') and 'private-provider-body' not in output.read_text(encoding='utf-8')
    if kind == 'provider-error':
        assert report['status'] == 'error' and report['raw_model_responses'] == []
        assert report['error_code'] == 'incomplete_response' and report['finish_reason'] == 'length'
    else:
        assert report['raw_model_responses'] == [dict(text=raw[:16000], truncated=len(raw) > 16000)]
        assert report['status'] == ('scored' if kind == 'scored' else 'unscored')
        assert report['result']['points'] == (0 if kind == 'scored' else None)


def test_blank_input_report_uses_zero_requests(cli, tmp_path, monkeypatch):
    args, _, output = arguments(tmp_path, '   ')
    monkeypatch.setattr(cli, 'load_settings', lambda **_: settings())
    provider = Mock(side_effect=AssertionError('no call'))
    monkeypatch.setattr(cli, 'generate_interview_judgments', provider)
    assert cli.main(args + ['--live']) == 0
    provider.assert_not_called()
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['status'] == 'needs_answer' and report['result']['points'] is None
    assert report['request_budget']['attempted'] == report['request_budget']['planned'] == 0


def test_configuration_error_is_sanitized(cli, tmp_path, monkeypatch, capsys):
    args, _, output = arguments(tmp_path)
    monkeypatch.setattr(cli, 'load_settings', Mock(side_effect=ValueError('private-secret')))
    assert cli.main(args + ['--live']) == 2
    assert not output.exists() and 'private-secret' not in str(capsys.readouterr())


def test_initial_checkpoint_failure_prevents_provider_call(cli, tmp_path, monkeypatch):
    args, _, _ = arguments(tmp_path)
    monkeypatch.setattr(cli, 'load_settings', lambda **_: settings())
    original = cli.json.dumps

    def failing_dump(value, **kwargs):
        if isinstance(value, dict) and value.get('mode') == 'live-groq-interview-diagnostic':
            raise OSError('disk full')
        return original(value, **kwargs)

    monkeypatch.setattr(cli.json, 'dumps', failing_dump)
    provider = Mock()
    monkeypatch.setattr(cli, 'generate_interview_judgments', provider)
    assert cli.main(args + ['--live']) == 2
    provider.assert_not_called()


def test_raw_response_is_checkpointed_before_assessment_error(cli, tmp_path, monkeypatch):
    args, _, output = arguments(tmp_path)
    monkeypatch.setattr(cli, 'load_settings', lambda **_: settings())
    monkeypatch.setattr(cli, 'generate_interview_judgments', lambda *_: 'raw text')

    def broken_assessment(config, question, answer, *, generator):
        generator(config, '{}')
        assert json.loads(output.read_text(encoding='utf-8'))['raw_model_responses'][0]['text'] == 'raw text'
        raise RuntimeError('private runtime details')

    monkeypatch.setattr(cli, 'assess_interview_answer', broken_assessment)
    assert cli.main(args + ['--live']) == 2
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['error_type'] == 'RuntimeError' and 'private runtime details' not in output.read_text(encoding='utf-8')
    assert report['raw_model_responses'][0]['text'] == 'raw text'

from pathlib import Path
import pytest
from pa.ingest import Extractor


def test_missing_key_never_probes_an_implicit_file(tmp_path,monkeypatch):
    def forbidden(*args,**kwargs):
        raise AssertionError('No credential file was explicitly selected')
    with pytest.raises(ValueError,match='PA_LLM_API_KEY.*--offline'):
        with monkeypatch.context() as guard:
            guard.setattr(Path,'exists',forbidden)
            guard.setattr(Path,'read_text',forbidden)
            Extractor(tmp_path/'store')


def test_explicit_key_file_and_api_precedence(tmp_path,monkeypatch):
    file=tmp_path/'selected-credential';file.write_text('synthetic-file-value\n')
    monkeypatch.setenv('PA_LLM_KEY_FILE',str(file))
    assert Extractor(tmp_path/'one').key=='synthetic-file-value'
    monkeypatch.setenv('PA_LLM_API_KEY','synthetic-environment-value')
    def forbidden(*args,**kwargs): raise AssertionError('API key must take precedence')
    with monkeypatch.context() as guard:
        guard.setattr(Path,'read_text',forbidden)
        assert Extractor(tmp_path/'two').key=='synthetic-environment-value'


def test_offline_never_reads_explicit_key_file(tmp_path,monkeypatch):
    monkeypatch.setenv('PA_LLM_KEY_FILE',str(tmp_path/'unused-file'))
    def forbidden(*args,**kwargs): raise AssertionError('Offline must not inspect credentials')
    with monkeypatch.context() as guard:
        guard.setattr(Path,'exists',forbidden)
        guard.setattr(Path,'read_text',forbidden)
        assert Extractor(tmp_path/'offline',offline=True).key is None


def test_cli_missing_key_fails_before_input_or_store_creation(tmp_path,monkeypatch,capsys):
    from pa.cli import main
    store=tmp_path/'store'
    monkeypatch.setenv('PA_LLM_API_KEY','   ')
    monkeypatch.setenv('PA_LLM_KEY_FILE','')
    monkeypatch.setattr('sys.argv',['pa','ingest',str(tmp_path/'absent-export.json'),'--store',str(store)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code==2
    stderr=capsys.readouterr().err
    assert 'PA_LLM_API_KEY' in stderr and '--offline' in stderr
    assert 'Traceback' not in stderr
    assert not store.exists() and not Path(str(store)+'.pa-cache').exists()


def test_explicit_unreadable_or_empty_file_is_a_clear_error(tmp_path,monkeypatch):
    file=tmp_path/'selected-credential'
    monkeypatch.setenv('PA_LLM_KEY_FILE',str(file))
    with pytest.raises(ValueError,match='PA_LLM_KEY_FILE.*--offline'):
        Extractor(tmp_path/'missing')
    file.write_text(' \n')
    with pytest.raises(ValueError,match='PA_LLM_API_KEY.*--offline'):
        Extractor(tmp_path/'empty')

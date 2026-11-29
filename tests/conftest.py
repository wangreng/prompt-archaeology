"""Tests use synthetic credentials and never contact an LLM provider."""
import pytest
import requests


@pytest.fixture(autouse=True)
def no_provider_network(monkeypatch):
    monkeypatch.delenv('PA_LLM_API_KEY',raising=False)
    monkeypatch.delenv('PA_LLM_KEY_FILE',raising=False)
    def blocked(*args,**kwargs):
        raise AssertionError('Provider HTTP is forbidden in tests; use a local test double.')
    monkeypatch.setattr(requests.sessions.Session,'request',blocked)

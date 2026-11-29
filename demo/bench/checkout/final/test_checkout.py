import pytest
from checkout import checkout


def transport(statuses):
    calls = []
    def send():
        status = statuses[len(calls)]
        calls.append(status)
        return {"status": status}
    return send, calls


def test_recovers_after_gateway_failure():
    send, calls = transport([502, 200])
    assert checkout(send)["status"] == 200
    assert calls == [502, 200]


def test_retry_budget_and_last_response():
    send, calls = transport([503, 504, 502])
    assert checkout(send)["status"] == 502
    assert len(calls) == 3


def test_does_not_retry_client_errors():
    send, calls = transport([400])
    assert checkout(send)["status"] == 400
    assert calls == [400]


def test_invalid_budget_does_not_send():
    send, calls = transport([])
    with pytest.raises(ValueError):
        checkout(send, attempts=0)
    assert calls == []

"""Повторные попытки клиента источника (релиз 1.7.0).

Источник (старый портал) отвечает нестабильно: соединение иногда обрывается
посреди прогона. Клиент только читает, поэтому запрос можно безопасно
повторить — за это отвечают ``SourceClient(retries=…)`` и ``SourceUnavailable``.
"""

import pytest

from app.sync import client as client_module
from app.sync.client import (SourceClient, SourceError, SourceResponse,
                             SourceUnavailable)
from app.sync.credentials import Credentials

CREDENTIALS = Credentials(url="http://example.invalid/Lists.asmx",
                          user="domain\\user", password="secret")


@pytest.fixture(autouse=True)
def _no_delay(monkeypatch):
    """Паузу между попытками в тестах не ждём."""
    monkeypatch.setattr(client_module, "RETRY_DELAY_SECONDS", 0)


def _client(runner, retries=2):
    return SourceClient(CREDENTIALS, timeout=5, runner=runner, retries=retries)


def test_transport_failure_is_retried_then_succeeds():
    """Обрыв связи на первой попытке не заваливает запрос: повтор помогает."""
    calls = []

    def runner(url, action, body, credentials, timeout):
        calls.append(action)
        if len(calls) == 1:
            raise SourceUnavailable("curl: (28) Failed to connect")
        return SourceResponse(status=200, body="<ok/>")

    assert _client(runner).list_items("{GUID}") == "<ok/>"
    assert len(calls) == 2


def test_retries_are_exhausted_and_error_is_raised():
    """Если источник так и не ответил, наружу уходит понятная ошибка."""
    calls = []

    def runner(url, action, body, credentials, timeout):
        calls.append(action)
        raise SourceUnavailable("curl: (28) Failed to connect")

    with pytest.raises(SourceUnavailable):
        _client(runner, retries=2).list_items("{GUID}")
    assert len(calls) == 3  # первая попытка и два повтора


def test_client_error_status_is_not_retried():
    """HTTP 4xx повторять бессмысленно: ответ сразу превращается в ошибку."""
    calls = []

    def runner(url, action, body, credentials, timeout):
        calls.append(action)
        return SourceResponse(status=401, body="denied")

    with pytest.raises(SourceError) as exc:
        _client(runner).list_items("{GUID}")
    assert "401" in str(exc.value)
    assert len(calls) == 1


def test_server_error_status_is_retried():
    """HTTP 5xx — источник ответил, но сломался: повтор уместен."""
    calls = []

    def runner(url, action, body, credentials, timeout):
        calls.append(action)
        if len(calls) == 1:
            return SourceResponse(status=503, body="")
        return SourceResponse(status=200, body="<ok/>")

    assert _client(runner).list_items("{GUID}") == "<ok/>"
    assert len(calls) == 2


def test_retries_can_be_disabled():
    """С нулевым числом повторов запрос выполняется ровно один раз."""
    calls = []

    def runner(url, action, body, credentials, timeout):
        calls.append(action)
        raise SourceUnavailable("curl: (7) Could not connect")

    with pytest.raises(SourceUnavailable):
        _client(runner, retries=0).list_items("{GUID}")
    assert len(calls) == 1


def test_empty_body_is_not_retried():
    """Пустой ответ — не обрыв связи: повторять его не нужно."""
    calls = []

    def runner(url, action, body, credentials, timeout):
        calls.append(action)
        return SourceResponse(status=200, body="   ")

    with pytest.raises(SourceError):
        _client(runner).list_items("{GUID}")
    assert len(calls) == 1

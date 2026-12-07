"""Клиент источника синхронизации: только чтение.

SharePoint 2007 отдаёт списки по SOAP (``Lists.asmx``) с авторизацией NTLM.
Запрос выполняет ``curl`` — тот же вызов, что проверен на исследовательских
выгрузках, и без новых зависимостей. Логин и пароль передаются через
конфигурацию со стандартного ввода (``-K -``), поэтому не появляются в списке
процессов и не пишутся на диск.

Методы источника — только ``GetListItems``, ``GetList`` и ``GetListCollection``.
Ничего изменяющего в портале-источнике не вызывается.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from dataclasses import dataclass

from app.sync.credentials import Credentials, CredentialsError, load_credentials

SOAP_NS = "http://schemas.microsoft.com/sharepoint/soap/"
ACTION_GET_LIST_ITEMS = SOAP_NS + "GetListItems"
ACTION_GET_LIST = SOAP_NS + "GetList"
ACTION_GET_LIST_COLLECTION = SOAP_NS + "GetListCollection"

# Таймаут одного запроса: большие списки (тысячи строк) отдаются медленно.
DEFAULT_TIMEOUT_SECONDS = 300

# Сколько раз повторить запрос, если источник не ответил из-за обрыва связи.
DEFAULT_RETRIES = 2
# Пауза между попытками: источник (старый портал) отвечает нестабильно, и
# одна неудачная попытка не должна заваливать весь запуск синхронизации.
RETRY_DELAY_SECONDS = 3.0

# Коды curl, при которых запрос безопасно повторить: источник только читается,
# поэтому повтор ничего не продублирует.
# 7 — не удалось соединиться, 28 — таймаут, 35 — ошибка TLS,
# 52 — пустой ответ сервера, 55 — ошибка отправки, 56 — обрыв при получении.
RETRYABLE_CURL_CODES = frozenset({7, 28, 35, 52, 55, 56})


class SourceError(RuntimeError):
    """Источник недоступен или ответил ошибкой."""


class SourceUnavailable(SourceError):
    """Связь с источником оборвалась — запрос можно повторить."""


@dataclass(frozen=True)
class SourceResponse:
    """Ответ источника: текст XML и код HTTP."""

    status: int
    body: str


def _envelope(action: str, inner: str) -> str:
    """SOAP-конверт с одним действием."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
        f"<soap:Body>{inner}</soap:Body></soap:Envelope>"
    )


def get_list_items_envelope(list_name: str, row_limit: int) -> str:
    inner = (
        f'<GetListItems xmlns="{SOAP_NS}">'
        f"<listName>{list_name}</listName>"
        f"<rowLimit>{int(row_limit)}</rowLimit>"
        '<query><Query xmlns=""/></query>'
        "</GetListItems>"
    )
    return _envelope("GetListItems", inner)


def get_list_envelope(list_name: str) -> str:
    inner = f'<GetList xmlns="{SOAP_NS}"><listName>{list_name}</listName></GetList>'
    return _envelope("GetList", inner)


def get_list_collection_envelope() -> str:
    return _envelope("GetListCollection", f'<GetListCollection xmlns="{SOAP_NS}"/>')


class SourceClient:
    """Чтение списков источника по SOAP.

    ``runner`` (функция ``(url, action, body, credentials, timeout) -> SourceResponse``)
    можно подменить в тестах — тогда сеть не нужна.
    """

    def __init__(self, credentials: Credentials | None = None, *,
                 timeout: int = DEFAULT_TIMEOUT_SECONDS, runner=None,
                 retries: int = DEFAULT_RETRIES):
        self._credentials = credentials
        self._timeout = timeout
        self._runner = runner or _curl_request
        self._retries = max(0, int(retries))

    @property
    def credentials(self) -> Credentials:
        if self._credentials is None:
            self._credentials = load_credentials()
        return self._credentials

    def _call(self, action: str, body: str) -> str:
        """Один SOAP-запрос с повтором при обрыве связи."""
        attempt = 0
        while True:
            attempt += 1
            try:
                response = self._runner(self.credentials.url, action, body,
                                        self.credentials, self._timeout)
                if response.status != 200:
                    # 5xx — источник ответил, но сломался: повтор помогает.
                    # 4xx (например, 401) повторять бессмысленно.
                    if response.status >= 500 and attempt <= self._retries:
                        time.sleep(RETRY_DELAY_SECONDS)
                        continue
                    raise SourceError(f"Источник ответил HTTP {response.status}")
                if not response.body.strip():
                    raise SourceError("Источник вернул пустой ответ")
                return response.body
            except SourceUnavailable:
                if attempt > self._retries:
                    raise
                time.sleep(RETRY_DELAY_SECONDS)

    def list_items(self, list_name: str, row_limit: int = 1000) -> str:
        """Элементы списка (XML). ``list_name`` — GUID или имя списка."""
        return self._call(ACTION_GET_LIST_ITEMS,
                          get_list_items_envelope(list_name, row_limit))

    def list_meta(self, list_name: str) -> str:
        """Описание списка: имя, количество элементов, поля."""
        return self._call(ACTION_GET_LIST, get_list_envelope(list_name))

    def list_collection(self) -> str:
        """Перечень всех списков источника."""
        return self._call(ACTION_GET_LIST_COLLECTION, get_list_collection_envelope())


def decode_body(data: bytes) -> str:
    """Текст ответа источника.

    SharePoint 2007 отдаёт XML в UTF-8, но встречаются ответы с байтами
    однобайтовой кодировки (кириллица в старых списках), поэтому сначала
    пробуем UTF-8, затем cp1251, а остаток декодируем без потерь байтов.
    """
    for encoding in ("utf-8", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _curl_request(url: str, action: str, body: str, credentials: Credentials,
                  timeout: int) -> SourceResponse:
    """Один SOAP-запрос через curl с NTLM-авторизацией."""
    try:
        # Тело запроса — не секрет, поэтому лежит во временном файле; учётные
        # данные уходят в конфигурацию curl со стандартного ввода.
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=True,
                                         encoding="utf-8") as body_file:
            body_file.write(body)
            body_file.flush()
            # В конфигурации curl обратный слэш — экранирующий символ, а в
            # доменном логине он есть («bps\\user»), поэтому экранируем его сами.
            pair = credentials.pair.replace("\\", "\\\\").replace('"', '\\"')
            config = f'user = "{pair}"\n'.encode("utf-8")
            completed = subprocess.run(
                ["curl", "-sS", "--ntlm", "-K", "-",
                 "--max-time", str(int(timeout)),
                 "-H", "Content-Type: text/xml; charset=utf-8",
                 "-H", f"SOAPAction: {action}",
                 "--data", f"@{body_file.name}",
                 "-w", "\n%{http_code}", url],
                input=config, capture_output=True, timeout=timeout + 30,
            )
    except FileNotFoundError as exc:
        raise SourceError("Не найден curl — без него источник не прочитать") from exc
    except subprocess.TimeoutExpired as exc:
        raise SourceError(f"Источник не ответил за {timeout} с") from exc

    if completed.returncode != 0:
        # stderr может содержать адрес, но не учётные данные: curl их не печатает.
        detail = decode_body(completed.stderr or b"").strip().splitlines()
        message = ("Ошибка обращения к источнику: "
                   + (detail[-1] if detail else f"curl завершился с кодом {completed.returncode}"))
        if completed.returncode in RETRYABLE_CURL_CODES:
            raise SourceUnavailable(message)
        raise SourceError(message)

    raw = completed.stdout or b""
    marker = raw.rfind(b"\n")
    if marker < 0:
        raise SourceError("Источник вернул ответ без кода HTTP")
    status_text = raw[marker + 1:].strip().decode("ascii", errors="replace")
    try:
        status = int(status_text)
    except ValueError as exc:
        raise SourceError(f"Не удалось разобрать код HTTP: {status_text!r}") from exc
    return SourceResponse(status=status, body=decode_body(raw[:marker]))


def client_from_environment(*, timeout: int = DEFAULT_TIMEOUT_SECONDS,
                            retries: int = DEFAULT_RETRIES) -> SourceClient:
    """Клиент с учётными данными из окружения или файла.

    Бросает ``CredentialsError``, если данные не заданы, — вызывающий код
    (воркер) запишет это в журнал понятным сообщением.
    """
    return SourceClient(load_credentials(), timeout=timeout, retries=retries)


__all__ = [
    "CredentialsError",
    "decode_body",
    "SourceClient",
    "SourceError",
    "SourceResponse",
    "SourceUnavailable",
    "client_from_environment",
    "get_list_collection_envelope",
    "get_list_envelope",
    "get_list_items_envelope",
]

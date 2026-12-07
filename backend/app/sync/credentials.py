"""Учётные данные источника синхронизации.

Логин и пароль нигде не хранятся в репозитории и не попадают в логи. Порядок
получения:

1. переменные окружения ``BPS_DC_URL``, ``BPS_DC_USER``, ``BPS_DC_PASSWORD``;
2. файл из ``BPS_DC_CREDENTIALS_FILE`` — текст с присваиваниями вида
   ``CRED='домен\\логин:пароль'`` и ``URL='http://.../Lists.asmx'`` (так
   устроены исследовательские скрипты выгрузки).

Если ничего не задано, синхронизация не запускается: воркер пишет понятную
ошибку в журнал, а не падает.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass

DEFAULT_URL = "http://bps-dc/_vti_bin/Lists.asmx"

# Присваивание вида CRED='...' или URL="..." (кавычки любые).
_ASSIGNMENT = re.compile(r"^\s*(CRED|URL)\s*=\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


class CredentialsError(RuntimeError):
    """Учётные данные источника не заданы или не читаются."""


@dataclass(frozen=True)
class Credentials:
    """Адрес SOAP-службы и пара «логин:пароль» для NTLM."""

    url: str
    user: str
    password: str

    @property
    def pair(self) -> str:
        """Строка для curl: ``логин:пароль``."""
        return f"{self.user}:{self.password}"


def _from_environment() -> Credentials | None:
    user = os.environ.get("BPS_DC_USER")
    password = os.environ.get("BPS_DC_PASSWORD")
    if not user or not password:
        return None
    return Credentials(url=os.environ.get("BPS_DC_URL") or DEFAULT_URL,
                       user=user, password=password)


def _from_file(path: str) -> Credentials:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        raise CredentialsError(f"Не удалось прочитать файл учётных данных: {exc}") from exc

    values: dict[str, str] = {}
    for name, raw in _ASSIGNMENT.findall(text):
        try:
            # shlex снимает кавычки так же, как это делает bash.
            parts = shlex.split(raw, comments=True)
        except ValueError:
            continue
        if parts:
            values[name.upper()] = parts[0]

    pair = values.get("CRED") or ""
    if ":" not in pair:
        raise CredentialsError(
            "В файле учётных данных нет строки CRED='логин:пароль'")
    user, password = pair.split(":", 1)
    return Credentials(url=values.get("URL") or DEFAULT_URL,
                       user=user, password=password)


def load_credentials() -> Credentials:
    """Учётные данные источника: окружение, затем файл из BPS_DC_CREDENTIALS_FILE."""
    from_env = _from_environment()
    if from_env is not None:
        return from_env
    path = os.environ.get("BPS_DC_CREDENTIALS_FILE")
    if not path:
        raise CredentialsError(
            "Учётные данные источника не заданы: нужны переменные BPS_DC_USER и "
            "BPS_DC_PASSWORD или файл BPS_DC_CREDENTIALS_FILE")
    return _from_file(path)

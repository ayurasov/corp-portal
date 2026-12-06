"""Примитивы курсорной (keyset) пагинации — паттерн todo-planner app/pagination.py,
фаза 12: подписанный курсор привязан к ресурсу, пользователю и фильтрам, поэтому
страницу нельзя передать другому человеку или прочитать с другими параметрами.

Salt отличается от todo-planner: токены одного продукта не должны приниматься другим.
"""

import hashlib
import json

from flask import current_app
from itsdangerous import BadData, SignatureExpired, URLSafeTimedSerializer

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
DEFAULT_CURSOR_MAX_AGE_SECONDS = 86400
CURSOR_SALT = "corp-portal.cursor.v1"


class PaginationError(ValueError):
    """Безопасная для клиента ошибка пагинации."""


def parse_page_size(raw_value, *, default=DEFAULT_PAGE_SIZE, maximum=MAX_PAGE_SIZE):
    if raw_value in (None, ""):
        return default
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise PaginationError("pageSize должен быть целым числом") from exc
    if value < 1 or value > maximum:
        raise PaginationError(f"pageSize должен быть от 1 до {maximum}")
    return value


def normalize_search(value, *, max_length=200):
    normalized = " ".join((value or "").split())
    if len(normalized) > max_length:
        raise PaginationError(f"q не должен превышать {max_length} символов")
    return normalized


def query_fingerprint(query):
    canonical = json.dumps(query, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=CURSOR_SALT)


def encode_cursor(*, resource, user_id, last_value, last_id, query_hash):
    return _serializer().dumps({
        "v": 1,
        "r": resource,
        "u": user_id,
        "k": last_value,
        "id": last_id,
        "q": query_hash,
    })


def decode_cursor(token, *, resource, user_id, query_hash):
    try:
        payload = _serializer().loads(
            token,
            max_age=current_app.config.get(
                "CURSOR_MAX_AGE_SECONDS", DEFAULT_CURSOR_MAX_AGE_SECONDS
            ),
        )
    except SignatureExpired as exc:
        raise PaginationError("Курсор истёк; загрузите первую страницу заново") from exc
    except BadData as exc:
        raise PaginationError("Курсор повреждён или имеет неверную подпись") from exc

    expected = {"v": 1, "r": resource, "u": user_id, "q": query_hash}
    if any(payload.get(key) != value for key, value in expected.items()):
        raise PaginationError("Курсор не соответствует пользователю или параметрам запроса")
    if payload.get("id") is None or payload.get("k") is None:
        raise PaginationError("Курсор не содержит обязательной позиции")
    return payload

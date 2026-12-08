"""Сервис ключей интеграций (паттерн ADR-0058 todo-planner).

Ключ вида cp_<token>: выдаётся один раз, хранится только SHA-256.
Аутентификация inbound-запросов — Authorization: Bearer cp_...

v1.7.1 — гигиена интеграций:
  * лимит частоты считается по ключу, а не по IP: один ключ не расходует
    общий бюджет и не получает его «бесплатно» с чужого адреса;
  * отозванный ключ отвечает отдельным кодом key_revoked (403), чтобы продукт
    перестал ходить и сообщил владельцу, а не молча перебирал логины;
  * отметка last_used_at пишется не чаще раза в минуту — раньше каждый
    запрос ключа порождал запись в БД.
"""

import datetime as dt
import hashlib
import secrets
from functools import wraps

from flask import g, jsonify, request
from flask_limiter.util import get_remote_address

from app.extensions import db
from app.models import IntegrationKey

SCOPES = ("org.read", "users.read", "news.read", "documents.read",
          "calendar.write", "sso.verify")
INTEGRATION_RATE_LIMIT = "120 per minute"

# Как часто обновляем отметку последнего использования ключа.
LAST_USED_RESOLUTION = dt.timedelta(minutes=1)


def issue_key(name: str, app: str, scopes: list[str]) -> tuple[IntegrationKey, str]:
    """Создаёт ключ; возвращает (запись, сам ключ — единственный раз)."""
    token = "cp_" + secrets.token_urlsafe(32)
    row = IntegrationKey(
        name=name[:120],
        app=app[:48],
        scopes=[s for s in scopes if s in SCOPES],
        key_hash=hashlib.sha256(token.encode()).hexdigest(),
        key_prefix=token[:11] + "…",
    )
    db.session.add(row)
    db.session.flush()
    return row, token


def rate_limit_key() -> str:
    """Ключ лимита частоты для интеграций — по Bearer-ключу, а не по IP.

    Токен хэшируем: сам ключ не должен оседать в хранилище лимитов.
    Запросы без заголовка Authorization считаем по адресу — иначе анонимный
    поток с одного адреса не попадал бы под лимит вовсе.
    """
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        token = header[7:].strip()
        if token:
            return "key:" + hashlib.sha256(token.encode()).hexdigest()[:32]
    return "ip:" + get_remote_address()


def _touch_last_used(row: IntegrationKey) -> None:
    """Отмечает использование ключа не чаще раза в минуту."""
    now = dt.datetime.utcnow()
    last = row.last_used_at
    if last is not None and now - last < LAST_USED_RESOLUTION:
        return
    row.last_used_at = now
    db.session.commit()


def authenticate_key():
    """Проверяет Bearer-ключ; возвращает (key, None) или (None, ответ-ошибку)."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None, (jsonify(error="unauthorized",
                              message="Требуется Authorization: Bearer <ключ>"), 401)
    token = header[7:].strip()
    if not token:
        return None, (jsonify(error="unauthorized", message="Пустой Bearer-ключ"), 401)
    key_hash = hashlib.sha256(token.encode()).hexdigest()
    row = IntegrationKey.query.filter_by(key_hash=key_hash).first()
    if row is None:
        return None, (jsonify(error="unauthorized", message="Ключ недействителен"), 401)
    if row.revoked_at is not None:
        return None, (jsonify(error="key_revoked", message="Ключ отозван",
                              revokedAt=row.revoked_at.isoformat()), 403)
    _touch_last_used(row)
    g.integration_key = row
    return row, None


def require_scope(scope: str):
    """Декоратор inbound-роутов: Bearer-ключ с указанным скоупом."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key, error = authenticate_key()
            if error is not None:
                return error
            if scope not in (key.scopes or []):
                return jsonify(error="insufficient_scope",
                               message=f"Ключ не имеет скоупа {scope}",
                               scope=scope), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator

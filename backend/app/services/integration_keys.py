"""Сервис ключей интеграций (паттерн ADR-0058 todo-planner).

Ключ вида cp_<token>: выдаётся один раз, хранится только SHA-256.
Аутентификация inbound-запросов — Authorization: Bearer cp_...
"""

import hashlib
import secrets

from flask import g, request

from app.extensions import db
from app.models import IntegrationKey

SCOPES = ("org.read", "users.read", "news.read", "documents.read",
          "calendar.write", "sso.verify")
INTEGRATION_RATE_LIMIT = "120 per minute"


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


def authenticate_key():
    """Проверяет Bearer-ключ; возвращает (key, None) или (None, ответ-ошибку)."""
    from flask import jsonify

    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None, (jsonify(error="unauthorized", message="Требуется Authorization: Bearer <ключ>"), 401)
    token = header[7:].strip()
    key_hash = hashlib.sha256(token.encode()).hexdigest()
    row = IntegrationKey.query.filter_by(key_hash=key_hash).first()
    if row is None or row.revoked_at is not None:
        return None, (jsonify(error="unauthorized", message="Ключ недействителен"), 401)
    row.last_used_at = db.func.now()
    db.session.commit()
    g.integration_key = row
    return row, None


def require_scope(scope: str):
    """Декоратор inbound-роутов: Bearer-ключ с указанным скоупом."""
    from functools import wraps

    from flask import jsonify

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            key, error = authenticate_key()
            if error is not None:
                return error
            if scope not in key.scopes:
                return jsonify(error="insufficient_scope",
                               message=f"Ключ не имеет скоупа {scope}"), 403
            return fn(*args, **kwargs)

        return wrapper

    return decorator

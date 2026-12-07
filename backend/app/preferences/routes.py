"""Серверные настройки пользователя (/api/preferences).

Вид, плотность, размер страницы и состав колонок раньше жили только в
localStorage и не переносились между устройствами. Теперь настройки хранятся
в users.preferences и доступны авторизованному пользователю только для себя:
чужие настройки не читаются и не меняются.
"""

import json

from flask import jsonify, request

from app.auth.security import current_user_id, login_required
from app.extensions import db
from app.models import User
from app.preferences import preferences_bp

# Ограничение размера тела запроса: настройки — это мелочь (тема, плотность,
# размер страницы, состав колонок), а не документ.
MAX_BODY_BYTES = 32 * 1024


def _current_user() -> User | None:
    """Пользователь текущей сессии (никогда — чужой)."""
    uid = current_user_id()
    if uid is None:
        return None
    return db.session.get(User, uid)


def _stored_preferences(user: User) -> dict:
    value = user.preferences or {}
    return dict(value) if isinstance(value, dict) else {}


def _read_body() -> tuple[dict | None, tuple[dict, int] | None]:
    """Разбор тела PATCH: (настройки, None) либо (None, (ответ, статус)).

    Тело читается вручную: так размер проверяется до разбора JSON, а
    ограничение действует и для запросов без заголовка Content-Length.
    """
    raw = request.get_data(cache=True)
    if len(raw) > MAX_BODY_BYTES:
        return None, ({"error": "payload_too_large",
                       "message": f"Тело запроса не больше {MAX_BODY_BYTES // 1024} КБ"}, 413)
    if not raw:
        return None, ({"error": "invalid_request", "message": "Пустое тело запроса"}, 400)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, ({"error": "invalid_request", "message": "Тело запроса должно быть JSON"}, 400)
    if not isinstance(data, dict):
        return None, ({"error": "invalid_request", "message": "Тело запроса должно быть объектом"}, 400)
    if "preferences" not in data:
        return None, ({"error": "invalid_request", "message": "Поле preferences обязательно"}, 400)
    preferences = data["preferences"]
    if not isinstance(preferences, dict):
        return None, ({"error": "invalid_request", "message": "preferences должен быть объектом"}, 400)
    return preferences, None


@preferences_bp.route("", methods=["GET"])
@login_required
def read_preferences():
    """Настройки текущего пользователя."""
    user = _current_user()
    if user is None:
        return jsonify(error="auth_required", message="Требуется авторизация"), 401
    return jsonify(preferences=_stored_preferences(user))


@preferences_bp.route("", methods=["PATCH"])
@login_required
def update_preferences():
    """Слияние настроек: переданные ключи заменяются, остальные сохраняются."""
    user = _current_user()
    if user is None:
        return jsonify(error="auth_required", message="Требуется авторизация"), 401
    preferences, error = _read_body()
    if error is not None:
        body, status = error
        return jsonify(body), status

    current = _stored_preferences(user)
    merged = {**current, **preferences}
    user.preferences = merged
    db.session.commit()

    from app.services import audit

    changed = sorted(key for key in preferences if current.get(key) != merged.get(key))
    audit.log("preferences.updated", "preferences", user.id, details={"fields": changed})
    return jsonify(preferences=_stored_preferences(user))

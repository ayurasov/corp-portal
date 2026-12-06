"""Полномочия пользователей (паттерн permission_service todo-planner).

admin обладает всеми полномочиями; остальные — согласно User.capabilities (JSON).
"""

from flask import jsonify

from app.extensions import db
from app.models import User

CAPABILITIES = (
    "org.manage",             # структура: отделы, должности
    "users.manage",           # учётные записи
    "settings.manage",        # настройки приложения
    "news.manage",            # извещения
    "documents.manage",       # загрузка/удаление документов
    "correspondence.manage",  # журнал корреспонденции
    "integrations.manage",
)

CAPABILITY_LABELS = {
    "org.manage": "Структура компании",
    "users.manage": "Пользователи",
    "settings.manage": "Настройки",
    "news.manage": "Извещения",
    "documents.manage": "Документы",
    "correspondence.manage": "Корреспонденция",
    "integrations.manage": "Интеграции",
}


def has_capability(user_id, capability: str) -> bool:
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        return False
    if user.role == "admin":
        return True
    return capability in (user.capabilities or [])


def permission_denied_response(message: str = "Недостаточно прав для этого действия"):
    return jsonify(error="permission_denied", message=message), 403


def require_capability(capability: str):
    """Декоратор роутов: проверяет полномочие текущей сессии."""
    from functools import wraps

    from flask import session

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            uid = session.get("user_id")
            if uid is None:
                return jsonify(error="auth_required", message="Требуется авторизация"), 401
            if not has_capability(uid, capability):
                return permission_denied_response()
            return fn(*args, **kwargs)

        return wrapper

    return decorator

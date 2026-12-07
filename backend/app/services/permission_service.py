"""Полномочия пользователей (паттерн permission_service todo-planner).

admin обладает всеми полномочиями; остальные — согласно User.capabilities (JSON).
Роль «manager» (Руководитель) полномочия берёт из User.capabilities так же, как
обычный пользователь, но дополнительно ограничен видимостью подчинённых:
круг подчинённых задаёт users.visibility_scope ('direct' — только прямые,
'branch' — вся ветка вниз).
"""

from flask import jsonify

from app.extensions import db
from app.models import Employee, User

CAPABILITIES = (
    "org.manage",             # структура: отделы, должности
    "users.manage",           # учётные записи
    "settings.manage",        # настройки приложения
    "news.manage",            # извещения
    "documents.manage",       # загрузка/удаление документов
    "correspondence.manage",  # журнал корреспонденции
    "registries.manage",      # корпоративные реестры: контрагенты, ПО, СМИ, стенды
    "infra.view",             # серверная инфраструктура: чтение
    "integrations.manage",
    "audit.view",             # журнал аудита: кто что менял
    "health.view",            # состояние системы
    "analytics.view",         # аналитика
)

CAPABILITY_LABELS = {
    "org.manage": "Структура компании",
    "users.manage": "Пользователи",
    "settings.manage": "Настройки",
    "news.manage": "Извещения",
    "documents.manage": "Документы",
    "correspondence.manage": "Корреспонденция",
    "registries.manage": "Корпоративные реестры",
    "infra.view": "Серверная инфраструктура",
    "integrations.manage": "Интеграции",
    "audit.view": "Журнал аудита",
    "health.view": "Состояние системы",
    "analytics.view": "Аналитика",
}

# Глобальные роли учётных записей.
ROLES = ("admin", "manager", "user")

ROLE_LABELS = {
    "admin": "Администратор",
    "manager": "Руководитель",
    "user": "Пользователь",
}

# Область видимости подчинённых у руководителя.
VISIBILITY_SCOPES = ("direct", "branch")


def has_capability(user_id, capability: str) -> bool:
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        return False
    if user.role == "admin":
        return True
    return capability in (user.capabilities or [])


def user_has_capability(user, capability: str) -> bool:
    """То же, что has_capability, но для уже загруженной учётной записи.

    Роль «manager» (Руководитель) полномочия берёт из User.capabilities —
    так же, как обычный пользователь; отличается только видимость подчинённых.
    """
    if user is None or not user.is_active:
        return False
    if user.role == "admin":
        return True
    return capability in (user.capabilities or [])


def subordinate_employee_ids(user, scope: str | None = None) -> set[int] | None:
    """Круг сотрудников, доступных пользователю.

    None — без ограничений (администратор либо учётная запись без привязки
    к сотруднику). Иначе — множество id подчинённых:
      direct — только прямые подчинённые (Employee.manager_id == employee_id);
      branch — вся ветка подчинённых (рекурсивно вниз).

    scope=None — берётся users.visibility_scope пользователя.
    """
    if user is None:
        return None
    if getattr(user, "role", None) == "admin":
        return None
    employee_id = getattr(user, "employee_id", None)
    if not employee_id:
        # без привязки к сотруднику определить круг подчинённых нельзя —
        # ограничений не применяем
        return None

    effective_scope = scope or getattr(user, "visibility_scope", None) or "direct"
    direct = {e.id for e in Employee.query.filter_by(manager_id=employee_id).all()}
    if effective_scope != "branch":
        return direct

    branch = set(direct)
    frontier = list(direct)
    while frontier:
        current = frontier.pop()
        for e in Employee.query.filter_by(manager_id=current).all():
            if e.id not in branch:
                branch.add(e.id)
                frontier.append(e.id)
    return branch


def can_view_employee(user, employee_id) -> bool:
    """Видит ли пользователь карточку сотрудника."""
    if user is None or employee_id is None:
        return False
    allowed = subordinate_employee_ids(user)
    if allowed is None:
        return True
    if employee_id == getattr(user, "employee_id", None):
        return True
    return employee_id in allowed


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

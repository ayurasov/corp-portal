"""Полномочия пользователей (паттерн permission_service todo-planner).

admin обладает всеми полномочиями; остальные — согласно User.capabilities (JSON).
Роль «manager» (Руководитель) полномочия берёт из User.capabilities так же, как
обычный пользователь, но дополнительно ограничен видимостью подчинённых:
круг подчинённых задаёт users.visibility_scope ('direct' — только прямые,
'branch' — вся ветка вниз).

В круг подчинённых входят и функциональные (матричные) подчинённые, и
подчинённые замещаемого на время отпуска (релиз 1.8.0, порция 2б).
"""

import datetime as dt

from flask import jsonify
from sqlalchemy import or_

from app.extensions import db
from app.models import ActingAssignment, Employee, ReportingLine, User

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


def _subordinate_graphs(now) -> tuple[dict[int, set[int]], dict[int, set[int]]]:
    """Справочники подчинённых: прямые и активные функциональные.

    Два запроса вместо обращения к базе по каждому сотруднику: сначала
    собирается весь граф, а обход идёт уже по памяти.
    """
    direct: dict[int, set[int]] = {}
    for employee_id, manager_id in db.session.query(Employee.id,
                                                    Employee.manager_id).all():
        if manager_id is not None:
            direct.setdefault(manager_id, set()).add(employee_id)

    functional: dict[int, set[int]] = {}
    for employee_id, manager_id in db.session.query(
            ReportingLine.employee_id, ReportingLine.manager_id).filter(
            or_(ReportingLine.starts_at.is_(None), ReportingLine.starts_at <= now),
            or_(ReportingLine.ends_at.is_(None), ReportingLine.ends_at > now),
    ).all():
        functional.setdefault(manager_id, set()).add(employee_id)
    return direct, functional


def _children(employee_id, direct, functional) -> set[int]:
    """Подчинённые сотрудника по обоим видам рёбер: прямые и функциональные."""
    return set(direct.get(employee_id, ())) | set(functional.get(employee_id, ()))


def _expand(start_ids, direct, functional, branch: bool) -> set[int]:
    """Подчинённые по линиям подчинения.

    ``branch=False`` — только ближайший уровень; ``branch=True`` — замыкание
    вниз по обоим видам рёбер. Сам сотрудник в результат не попадает.
    """
    found: set[int] = set()
    visited = set(start_ids)
    frontier = list(start_ids)
    while frontier:
        current = frontier.pop()
        for child in _children(current, direct, functional):
            if child in visited:
                continue
            visited.add(child)
            found.add(child)
            if branch:
                frontier.append(child)
    return found


def subordinate_employee_ids(user, scope: str | None = None) -> set[int] | None:
    """Круг сотрудников, доступных пользователю.

    None — без ограничений (администратор либо учётная запись без привязки
    к сотруднику). Иначе — множество id подчинённых:
      direct — прямые подчинённые (Employee.manager_id == employee_id) и
      активные функциональные подчинённые;
      branch — вся ветка подчинённых (рекурсивно вниз по обоим видам рёбер).

    Дополнительно (релиз 1.8.0, порция 2б):
      * активные замещения: если сотрудник пользователя кого-то замещает,
        в круг входит ветка подчинённых замещаемого (с той же областью
        видимости).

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
    branch = effective_scope == "branch"
    now = dt.datetime.utcnow()
    direct, functional = _subordinate_graphs(now)

    circle = _expand([employee_id], direct, functional, branch)

    # замещения: пока сотрудник замещает другого, он видит его ветку
    acting_rows = db.session.query(ActingAssignment.acting_employee_id,
                                   ActingAssignment.for_employee_id).filter(
        ActingAssignment.starts_at <= now,
        or_(ActingAssignment.ends_at.is_(None), ActingAssignment.ends_at > now),
    ).all()
    for acting_employee_id, for_employee_id in acting_rows:
        if acting_employee_id != employee_id:
            continue
        circle |= _expand([for_employee_id], direct, functional, branch)

    circle.discard(employee_id)
    return circle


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

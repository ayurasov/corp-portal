"""Управление учётными записями (паттерн users/routes из todo-planner).

Список пользователей: фильтры по роли, статусу, подразделению и поиск
(логин, имя, почта, должность), счётчики по ролям и статусам (facets).
Обмен учётными записями: выдача доступа по домену, выгрузка и загрузка CSV.
Изменения учётных записей пишутся в историю сущностей (было → стало).
"""

import csv
import io
import json
import secrets

from flask import current_app, jsonify, request, session
from sqlalchemy import func, or_

from app.extensions import db
from app.models import Employee, Position, User
from app.org.departments import ids_by_names
from app.services import audit, history_service
from app.services.permission_service import (
    CAPABILITIES,
    CAPABILITY_LABELS,
    ROLE_LABELS,
    ROLES,
    VISIBILITY_SCOPES,
    permission_denied_response,
    require_capability,
)
from app.users import users_bp

# Колонки выгрузки; те же имена читает загрузка (import) — выгруженный файл
# можно загрузить обратно без правки.
EXPORT_COLUMNS = ["login", "displayName", "email", "role", "capabilities",
                   "isActive", "department", "position"]

# Синонимы заголовков CSV: нормализованное имя → колонка.
COLUMN_ALIASES = {
    "логин": "login",
    "имя": "displayName",
    "фамилия": "displayName",
    "почта": "email",
    "роль": "role",
    "полномочия": "capabilities",
    "статус": "isActive",
    "подразделение": "department",
    "должность": "position",
    "display_name": "displayName",
    "displayname": "displayName",
}

MAX_IMPORT_BYTES = 5 * 1024 * 1024

# Предел выгрузки журнала аудита: защита от выгрузки всей истории в один файл.
AUDIT_EXPORT_LIMIT = 20000


def _payload(u: User) -> dict:
    """Карточка учётной записи для списка и операций."""
    data = {
        "id": u.id,
        "login": u.login,
        "email": u.email,
        "displayName": u.display_name,
        "role": u.role,
        "capabilities": u.capabilities or [],
        "employeeId": u.employee_id,
        "isActive": u.is_active,
        "authSource": u.auth_source,
        "visibilityScope": u.visibility_scope,
    }
    employee = u.employee
    if employee is not None:
        data["department"] = employee.department.name if employee.department else None
        data["position"] = employee.position.name if employee.position else None
    return data


def _admin_session() -> bool:
    uid = session.get("user_id")
    user = db.session.get(User, uid) if uid else None
    return user is not None and user.role == "admin"


def _department_ids(value: str) -> list[int]:
    """Идентификаторы отделов по названию или по числовому идентификатору."""
    text = (value or "").strip()
    if not text:
        return []
    if text.isdigit():
        return [int(text)]
    # название сопоставляется без учёта регистра, и отделов с таким названием
    # может быть несколько (тёзки в разных ветках) — берутся все они
    return ids_by_names([text])


def _department_id(value: str) -> int | None:
    """Идентификатор подразделения из запроса — целое число или ``None``."""
    text = (value or "").strip()
    return int(text) if text.isdigit() else None


def _apply_filters(query, *, q=None, role=None, status=None, department=None,
                   department_id=None, skip_role=False, skip_status=False):
    """Фильтры выборки пользователей (общие для списка, выгрузки и счётчиков)."""
    if q:
        like = f"%{q}%"
        by_position = db.session.query(Employee.id).join(
            Position, Employee.position_id == Position.id).filter(Position.name.ilike(like))
        query = query.filter(or_(
            User.login.ilike(like),
            User.display_name.ilike(like),
            User.email.ilike(like),
            User.employee_id.in_(by_position),
        ))
    # отбор по подразделению: идентификатор важнее названия
    if department_id is not None:
        dept_ids = [department_id]
    elif department:
        dept_ids = _department_ids(department)
    else:
        dept_ids = None
    if dept_ids is not None:
        by_department = db.session.query(Employee.id).filter(
            Employee.department_id.in_(dept_ids))
        query = query.filter(User.employee_id.in_(by_department))
    if role and not skip_role:
        query = query.filter(User.role == role)
    if status and not skip_status:
        query = query.filter(User.is_active.is_(status == "active"))
    return query


def _facets(*, q=None, role=None, status=None, department=None,
            department_id=None) -> dict:
    """Счётчики по ролям и статусам — для панелей быстрых фильтров.

    Счётчик ролей считается без учёта самого фильтра роли (и наоборот) —
    как в панелях быстрых фильтров: иначе выбор роли обнулял бы счётчики.
    """
    by_role = _apply_filters(User.query, q=q, role=role, status=status,
                             department=department, department_id=department_id,
                             skip_role=True)
    roles = {value: count for value, count in
             by_role.with_entities(User.role, func.count()).group_by(User.role).all()}
    by_status = _apply_filters(User.query, q=q, role=role, status=status,
                               department=department, department_id=department_id,
                               skip_status=True)
    statuses = {("active" if value else "inactive"): count for value, count in
                by_status.with_entities(User.is_active, func.count())
                .group_by(User.is_active).all()}
    return {
        "role": [{"value": k, "count": v} for k, v in
                 sorted(roles.items(), key=lambda kv: -kv[1])],
        "status": [{"value": k, "count": v} for k, v in
                   sorted(statuses.items(), key=lambda kv: -kv[1])],
    }


def _snapshot(u: User) -> dict:
    """Состояние учётной записи для сравнения «было → стало»."""
    return {
        "displayName": u.display_name,
        "email": u.email,
        "role": u.role,
        "capabilities": list(u.capabilities or []),
        "isActive": u.is_active,
        "employeeId": u.employee_id,
        "visibilityScope": u.visibility_scope,
    }


def _csv_response(rows, headers, file_name):
    """CSV в UTF-8 с BOM (BOM — чтобы Excel корректно открыл кириллицу).

    Разделитель — запятая: полномочия внутри строки разделены точкой с
    запятой, и это не конфликтует с разделителем столбцов.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=",")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    data = "\ufeff" + buf.getvalue()
    return current_app.response_class(data, mimetype="text/csv", headers={
        "Content-Disposition": f"attachment; filename={file_name}",
        "Cache-Control": "no-store",
    })


def _row_error(errors: list, number: int, login: str, message: str) -> None:
    """Ошибка одной строки файла: номер строки, логин и сообщение."""
    errors.append({"row": number, "login": login, "message": message})


def _parse_csv(content: str) -> list[dict]:
    """CSV → строки со словарём по нормализованным именам колонок."""
    text = (content or "").lstrip("\ufeff")
    reader = csv.reader(io.StringIO(text), delimiter=",")
    try:
        header = next(reader)
    except StopIteration:
        return []
    index: dict[str, int] = {}
    for position, name in enumerate(header):
        key = (name or "").strip().lower()
        index[COLUMN_ALIASES.get(key, key)] = position
    rows: list[dict] = []
    for raw in reader:
        if not any((cell or "").strip() for cell in raw):
            continue  # пустая строка
        row = {}
        for key, position in index.items():
            row[key] = raw[position].strip() if position < len(raw) else ""
        rows.append(row)
    return rows


@users_bp.route("", methods=["GET"])
@require_capability("users.manage")
def list_users():
    from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

    q = (request.args.get("q") or "").strip()
    role = (request.args.get("role") or "").strip()
    status = (request.args.get("status") or "").strip()
    department = (request.args.get("department") or "").strip()
    department_id = _department_id(request.args.get("departmentId"))
    if role and role not in ROLES:
        return jsonify(error="invalid_request",
                       message="Роль: admin, manager или user"), 400
    if status and status not in ("active", "inactive"):
        return jsonify(error="invalid_request",
                       message="Статус: active или inactive"), 400

    query = _apply_filters(User.query, q=q, role=role or None, status=status or None,
                           department=department or None, department_id=department_id)
    order, _sort_key, _sort_dir = parse_sort(
        request.args,
        {"login": User.login, "name": User.display_name, "role": User.role,
         "status": User.is_active, "email": User.email},
        default_key="login")
    query = query.order_by(*order, User.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    facets = _facets(q=q, role=role or None, status=status or None,
                     department=department or None, department_id=department_id)
    return jsonify(items=[_payload(u) for u in items],
                   capabilities=list(CAPABILITIES),
                   capabilityLabels=CAPABILITY_LABELS,
                   roleLabels=ROLE_LABELS,
                   facets=facets, **meta)


@users_bp.route("/audit", methods=["GET"])
@require_capability("audit.view")
def audit_events():
    """Журнал аудита — по полномочию audit.view (администратору доступно всё)."""
    from app.models import AuditEvent
    from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

    query = AuditEvent.query
    action = (request.args.get("action") or "").strip()
    if action:
        query = query.filter(AuditEvent.action.ilike(f"{action}%"))
    entity = (request.args.get("entity") or "").strip()
    if entity:
        # точное совпадение сущности, без учёта регистра
        query = query.filter(db.func.lower(AuditEvent.entity) == entity.lower())
    order, _sort_key, _sort_dir = parse_sort(
        request.args,
        {"ts": AuditEvent.at, "action": AuditEvent.action,
         "who": AuditEvent.actor_login, "object": AuditEvent.entity},
        default_key="ts", default_dir="desc")
    query = query.order_by(*order, AuditEvent.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[
        {"id": e.id, "at": e.at.isoformat(), "actorLogin": e.actor_login,
         "action": e.action, "entity": e.entity, "entityId": e.entity_id,
         "details": e.details}
        for e in items
    ], **meta)


@users_bp.route("/audit/export", methods=["GET"])
@require_capability("audit.view")
def export_audit():
    """Выгрузка журнала аудита в CSV (тот же фильтр по действию, что и в списке).

    Коды действий отдаются как есть — их проще сопоставлять с документацией
    и искать в журнале; подробности события — в JSON.
    """
    from app.models import AuditEvent

    query = AuditEvent.query
    action = (request.args.get("action") or "").strip()
    if action:
        query = query.filter(AuditEvent.action.ilike(f"{action}%"))
    entity = (request.args.get("entity") or "").strip()
    if entity:
        # тот же фильтр по сущности, что и в списке журнала
        query = query.filter(db.func.lower(AuditEvent.entity) == entity.lower())
    rows = []
    for e in query.order_by(AuditEvent.at.desc(), AuditEvent.id.desc()) \
            .limit(AUDIT_EXPORT_LIMIT).all():
        entity = e.entity or ""
        if e.entity and e.entity_id:
            entity = f"{e.entity} #{e.entity_id}"
        rows.append([
            e.at.isoformat(),
            e.action,
            e.actor_login or "",
            entity,
            json.dumps(e.details, ensure_ascii=False) if e.details else "",
        ])
    return _csv_response(rows, ["at", "action", "actor", "entity", "details"], "audit.csv")


@users_bp.route("", methods=["POST"])
@require_capability("users.manage")
def create_user():
    data = request.get_json(silent=True) or {}
    login = (data.get("login") or "").strip().lower()
    display_name = (data.get("displayName") or "").strip()
    if not login or not display_name:
        return jsonify(error="invalid_request", message="Логин и имя обязательны"), 400
    if User.query.filter_by(login=login).first() is not None:
        return jsonify(error="invalid_request", message="Логин уже занят"), 400
    role = data.get("role") if data.get("role") in ROLES else "user"
    if role == "admin" and not _admin_session():
        return permission_denied_response("Назначать администратора может только администратор")
    scope = data.get("visibilityScope") or "direct"
    if scope not in VISIBILITY_SCOPES:
        return jsonify(error="invalid_request",
                       message="Область видимости: direct или branch"), 400
    u = User(
        login=login,
        email=(data.get("email") or "").strip() or None,
        display_name=display_name,
        role=role,
        capabilities=[c for c in (data.get("capabilities") or []) if c in CAPABILITIES],
        employee_id=data.get("employeeId") or None,
        visibility_scope=scope,
    )
    password = secrets.token_urlsafe(9)
    u.set_password(password)
    db.session.add(u)
    db.session.commit()
    audit.log("users.created", "user", u.id, details={"login": u.login, "role": u.role})
    return jsonify(user=_payload(u), temporaryPassword=password), 201


@users_bp.route("/<int:user_id>", methods=["PATCH"])
@require_capability("users.manage")
def update_user(user_id):
    u = db.session.get(User, user_id)
    if u is None:
        return jsonify(error="not_found", message="Пользователь не найден"), 404
    data = request.get_json(silent=True) or {}
    is_self = u.id == session.get("user_id")

    # Самозащита: нельзя отключить собственную учётную запись и лишить себя
    # роли администратора — так легко остаться без единого администратора.
    if "isActive" in data:
        requested_active = bool(data.get("isActive"))
        if is_self and not requested_active:
            return jsonify(error="invalid_request",
                           message="Нельзя отключить собственную учётную запись"), 400
    if is_self and "role" in data and data.get("role") != u.role:
        message = ("Нельзя снять с себя роль администратора" if u.role == "admin"
                   else "Нельзя изменить собственную роль")
        return jsonify(error="invalid_request", message=message), 400

    before = _snapshot(u)
    if "displayName" in data and (data.get("displayName") or "").strip():
        u.display_name = data["displayName"].strip()
    if "email" in data:
        u.email = (data.get("email") or "").strip() or None
    if "isActive" in data:
        u.is_active = bool(data.get("isActive"))
    if "employeeId" in data:
        u.employee_id = data.get("employeeId") or None
    if "capabilities" in data:
        u.capabilities = [c for c in (data.get("capabilities") or []) if c in CAPABILITIES]
    if "role" in data:
        role = data.get("role")
        if role not in ROLES:
            return jsonify(error="invalid_request",
                           message="Роль: admin, manager или user"), 400
        if role == "admin" and not _admin_session():
            return permission_denied_response(
                "Назначать администратора может только администратор")
        u.role = role
    if "visibilityScope" in data:
        scope = data.get("visibilityScope")
        if scope not in VISIBILITY_SCOPES:
            return jsonify(error="invalid_request",
                           message="Область видимости: direct или branch"), 400
        u.visibility_scope = scope
    db.session.commit()

    changes = history_service.diff(before, _snapshot(u))
    if changes:
        history_service.record("user", u.id, "users.updated", changes)
        db.session.commit()
    audit.log("users.updated", "user", u.id, details={"fields": sorted(changes.keys())})
    return jsonify(user=_payload(u))


@users_bp.route("/<int:user_id>/grant-access", methods=["POST"])
@require_capability("users.manage")
def grant_access(user_id):
    """Выдать доступ: вход по доменной учётной записи, пароль системы не задаётся."""
    u = db.session.get(User, user_id)
    if u is None:
        return jsonify(error="not_found", message="Пользователь не найден"), 404
    if u.role == "admin" and not _admin_session():
        return permission_denied_response(
            "Выдать доступ администратору может только администратор")
    before = {"authSource": u.auth_source, "isActive": u.is_active}
    u.auth_source = "domain"
    u.password_hash = None
    if not u.is_active:
        u.is_active = True
    db.session.commit()
    history_service.record("user", u.id, "users.access_granted", history_service.diff(
        before, {"authSource": u.auth_source, "isActive": u.is_active}))
    db.session.commit()
    audit.log("users.access_granted", "user", u.id, details={"authSource": "domain"})
    return jsonify(user=_payload(u))


@users_bp.route("/export", methods=["GET"])
@require_capability("users.manage")
def export_users():
    """Выгрузка списка учётных записей в CSV (те же фильтры, что и в списке)."""
    q = (request.args.get("q") or "").strip()
    role = (request.args.get("role") or "").strip()
    status = (request.args.get("status") or "").strip()
    department = (request.args.get("department") or "").strip()
    department_id = _department_id(request.args.get("departmentId"))
    query = _apply_filters(User.query, q=q, role=role or None, status=status or None,
                           department=department or None, department_id=department_id)
    rows = []
    for u in query.order_by(User.login.asc(), User.id.asc()).all():
        employee = u.employee
        rows.append([
            u.login,
            u.display_name,
            u.email or "",
            u.role,
            ";".join(u.capabilities or []),
            "true" if u.is_active else "false",
            employee.department.name if employee and employee.department else "",
            employee.position.name if employee and employee.position else "",
        ])
    return _csv_response(rows, EXPORT_COLUMNS, "users.csv")


@users_bp.route("/import", methods=["POST"])
@require_capability("users.manage")
def import_users():
    """Загрузка учётных записей из CSV.

    Колонки: login, displayName, email, role, capabilities (через «;»).
    Идемпотентно по логину: существующий логин пропускается, а не дублируется.
    Отчёт: {created, skipped, errors}.
    """
    content = None
    payload = request.get_json(silent=True)
    if isinstance(payload, dict) and isinstance(payload.get("content"), str):
        content = payload["content"]
    uploaded = request.files.get("file")
    if content is None and uploaded is not None:
        content = uploaded.read().decode("utf-8-sig", errors="replace")
    if content is None or not content.strip():
        return jsonify(error="invalid_request", message="Файл CSV не передан"), 400
    if len(content.encode("utf-8")) > MAX_IMPORT_BYTES:
        return jsonify(error="invalid_request", message="Файл больше 5 МБ"), 400

    rows = _parse_csv(content)
    if not rows:
        return jsonify(created=0, skipped=0, errors=[
            {"row": 1, "message": "Файл пуст или без строк данных"}])

    created = 0
    skipped = 0
    errors: list[dict] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, start=2):
        login = (row.get("login") or "").strip().lower()
        display_name = (row.get("displayName") or "").strip()
        email = (row.get("email") or "").strip()
        role = (row.get("role") or "user").strip().lower() or "user"

        if not login:
            _row_error(errors, number, login, "Логин обязателен")
            continue
        if login in seen:
            _row_error(errors, number, login, "Логин повторяется в файле")
            continue
        seen.add(login)
        if not display_name:
            _row_error(errors, number, login, "Отображаемое имя обязательно")
            continue
        if role not in ROLES:
            _row_error(errors, number, login, f"Неизвестная роль: {role}")
            continue
        if role == "admin" and not _admin_session():
            _row_error(errors, number, login,
                       "Назначать администратора может только администратор")
            continue
        capabilities: list[str] = []
        unknown: list[str] = []
        for item in (row.get("capabilities") or "").split(";"):
            item = item.strip()
            if not item:
                continue
            if item in CAPABILITIES:
                capabilities.append(item)
            else:
                unknown.append(item)
        if unknown:
            _row_error(errors, number, login,
                       "Неизвестные полномочия: " + ", ".join(unknown))
            continue
        if User.query.filter_by(login=login).first() is not None:
            skipped += 1  # логин уже есть — идемпотентно, не дублируем
            continue
        if email and User.query.filter(User.email == email).first() is not None:
            _row_error(errors, number, login, "Email уже занят")
            continue
        # Пароль не задаётся: вход — по доменной учётной записи либо после
        # выдачи доступа администратором. Учётные данные в отчёт не попадают.
        u = User(login=login, display_name=display_name, email=email or None,
                 role=role, capabilities=capabilities, auth_source="domain",
                 password_hash=None)
        db.session.add(u)
        created += 1
    db.session.commit()
    audit.log("users.imported", "user", None,
              details={"created": created, "skipped": skipped, "errors": len(errors)})
    return jsonify(created=created, skipped=skipped, errors=errors)


@users_bp.route("/<int:user_id>/reset-password", methods=["POST"])
@require_capability("users.manage")
def reset_password(user_id):
    u = db.session.get(User, user_id)
    if u is None:
        return jsonify(error="not_found", message="Пользователь не найден"), 404
    if u.role == "admin" and not _admin_session():
        return permission_denied_response("Сброс пароля администратора — только администратору")
    password = secrets.token_urlsafe(9)
    u.set_password(password)
    u.auth_source = "local"
    db.session.commit()
    audit.log("users.password_reset", "user", u.id)
    return jsonify(temporaryPassword=password)


@users_bp.route("/<int:user_id>", methods=["DELETE"])
@require_capability("users.manage")
def delete_user(user_id):
    u = db.session.get(User, user_id)
    if u is None:
        return jsonify(error="not_found", message="Пользователь не найден"), 404
    if u.id == session.get("user_id"):
        return jsonify(error="invalid_request", message="Нельзя удалить свою учётную запись"), 400
    audit.log("users.deleted", "user", u.id, details={"login": u.login})
    db.session.delete(u)
    db.session.commit()
    return "", 204

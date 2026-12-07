"""Управление учётными записями (паттерн users/routes из todo-planner)."""

import secrets

from flask import jsonify, request, session

from app.extensions import db
from app.models import User
from app.services import audit
from app.services.permission_service import CAPABILITIES, permission_denied_response, require_capability
from app.users import users_bp


def _payload(u: User) -> dict:
    return {
        "id": u.id,
        "login": u.login,
        "email": u.email,
        "displayName": u.display_name,
        "role": u.role,
        "capabilities": u.capabilities or [],
        "employeeId": u.employee_id,
        "isActive": u.is_active,
        "authSource": u.auth_source,
    }


def _admin_session() -> bool:
    uid = session.get("user_id")
    user = db.session.get(User, uid) if uid else None
    return user is not None and user.role == "admin"


@users_bp.route("", methods=["GET"])
@require_capability("users.manage")
def list_users():
    from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

    q = (request.args.get("q") or "").strip()
    query = User.query
    if q:
        like = f"%{q}%"
        query = query.filter(User.login.ilike(like) | User.display_name.ilike(like))
    order, _sort_key, _sort_dir = parse_sort(
        request.args,
        {"login": User.login, "name": User.display_name, "role": User.role,
         "status": User.is_active, "email": User.email},
        default_key="login")
    query = query.order_by(*order, User.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[_payload(u) for u in items], capabilities=list(CAPABILITIES), **meta)


@users_bp.route("/audit", methods=["GET"])
def audit_events():
    """Журнал аудита — только администраторам."""
    if not _admin_session():
        uid = session.get("user_id")
        if uid is None:
            return jsonify(error="auth_required", message="Требуется авторизация"), 401
        return jsonify(error="permission_denied", message="Недостаточно прав"), 403
    from app.models import AuditEvent
    from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

    query = AuditEvent.query
    action = (request.args.get("action") or "").strip()
    if action:
        query = query.filter(AuditEvent.action.ilike(f"{action}%"))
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
    role = data.get("role") if data.get("role") in ("admin", "user") else "user"
    if role == "admin" and not _admin_session():
        return permission_denied_response("Назначать администратора может только администратор")
    u = User(
        login=login,
        email=(data.get("email") or "").strip() or None,
        display_name=display_name,
        role=role,
        capabilities=[c for c in (data.get("capabilities") or []) if c in CAPABILITIES],
        employee_id=data.get("employeeId") or None,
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
    if "role" in data and data.get("role") in ("admin", "user"):
        if data["role"] == "admin" and not _admin_session():
            return permission_denied_response("Назначать администратора может только администратор")
        u.role = data["role"]
    db.session.commit()
    audit.log("users.updated", "user", u.id, details={"fields": sorted(data.keys())})
    return jsonify(user=_payload(u))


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

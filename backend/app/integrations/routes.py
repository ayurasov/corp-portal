"""Интеграции продуктовой линейки.

Административная часть (ключи, продукты) — сессия + полномочия + CSRF.
Открытый API v1 — Bearer-ключи без сессии и без CSRF (шаблон v1_routes
todo-planner): для todo-planner, vacation-planner, «Пульса», дашбордов.
С v1.7.1 маршруты /v1/* лежат в отдельном блюпринте integrations_v1_bp:
он явно освобождён от CSRF и отдаёт общий лимит частоты по ключу.
"""

from flask import jsonify, request

from app.extensions import db, limiter
from app.integrations import integrations_bp, integrations_v1_bp
from app.models import Announcement, Department, Employee, IntegrationKey, Position, ProductLink
from app.services import integration_keys
from app.services.integration_keys import (INTEGRATION_RATE_LIMIT, SCOPES, issue_key,
                                           rate_limit_key, require_scope)
from app.services.permission_service import require_capability

# Общий лимит на все маршруты открытого API: бюджет считается по ключу
# и не зависит от того, на какой адрес пришёл запрос (v1.7.1).
v1_rate_limit = limiter.shared_limit(
    INTEGRATION_RATE_LIMIT, scope="integration", key_func=rate_limit_key)


def _key_payload(k: IntegrationKey) -> dict:
    return {
        "id": k.id,
        "name": k.name,
        "app": k.app,
        "scopes": k.scopes,
        "keyPrefix": k.key_prefix,
        "issuedAt": k.issued_at.isoformat(),
        "lastUsedAt": k.last_used_at.isoformat() if k.last_used_at else None,
        "revokedAt": k.revoked_at.isoformat() if k.revoked_at else None,
    }


def _product_payload(p: ProductLink) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "url": p.url,
        "description": p.description,
        "icon": p.icon,
        "showOnHome": p.show_on_home,
        "ssoEnabled": p.sso_enabled,
        "kind": p.kind or "product",
        "sortOrder": p.sort_order,
    }


# --- Ключи интеграций (админ) ---

@integrations_bp.route("/keys", methods=["GET"])
@require_capability("integrations.manage")
def list_keys():
    return jsonify(items=[_key_payload(k) for k in
                          IntegrationKey.query.order_by(IntegrationKey.issued_at.desc()).all()],
                   scopes=list(SCOPES))


@integrations_bp.route("/keys", methods=["POST"])
@require_capability("integrations.manage")
def create_key():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    app_name = (data.get("app") or "").strip()
    if not name or not app_name:
        return jsonify(error="invalid_request", message="Укажите название и систему"), 400
    row, token = issue_key(name, app_name, data.get("scopes") or [])
    db.session.commit()
    return jsonify(key=_key_payload(row), token=token), 201


@integrations_bp.route("/keys/<int:key_id>/revoke", methods=["POST"])
@require_capability("integrations.manage")
def revoke_key(key_id):
    k = db.session.get(IntegrationKey, key_id)
    if k is None:
        return jsonify(error="not_found", message="Ключ не найден"), 404
    import datetime as dt

    k.revoked_at = dt.datetime.utcnow()
    db.session.commit()
    return "", 204


@integrations_bp.route("/keys/<int:key_id>/reissue", methods=["POST"])
@require_capability("integrations.manage")
def reissue_key(key_id):
    k = db.session.get(IntegrationKey, key_id)
    if k is None:
        return jsonify(error="not_found", message="Ключ не найден"), 404
    new_row, token = issue_key(k.name, k.app, k.scopes)
    import datetime as dt

    k.revoked_at = dt.datetime.utcnow()
    db.session.commit()
    return jsonify(key=_key_payload(new_row), token=token), 201


# --- Реестр продуктов линейки ---

@integrations_bp.route("/products", methods=["GET"])
def list_products():
    """Каталог продуктов доступен любому аутентифицированному."""
    from app.auth.security import login_required

    return login_required(_list_products_impl)()


def _list_products_impl():
    from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

    order, _sort_key, _sort_dir = parse_sort(
        request.args,
        {"name": ProductLink.name, "kind": ProductLink.kind,
         "showOnHome": ProductLink.show_on_home},
        default_key="name")
    query = ProductLink.query.order_by(ProductLink.sort_order, *order, ProductLink.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[_product_payload(p) for p in items], **meta)


@integrations_bp.route("/products", methods=["POST"])
@require_capability("integrations.manage")
def create_product():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify(error="invalid_request", message="Название обязательно"), 400
    p = ProductLink(
        name=name[:120],
        url=(data.get("url") or "").strip() or None,
        description=(data.get("description") or "").strip(),
        icon=(data.get("icon") or "link").strip()[:32],
        show_on_home=bool(data.get("showOnHome", True)),
        sso_enabled=bool(data.get("ssoEnabled", False)),
        kind="repository" if data.get("kind") == "repository" else "product",
        sort_order=int(data.get("sortOrder") or 100),
    )
    db.session.add(p)
    db.session.commit()
    return jsonify(_product_payload(p)), 201


@integrations_bp.route("/products/<int:product_id>", methods=["PATCH"])
@require_capability("integrations.manage")
def update_product(product_id):
    p = db.session.get(ProductLink, product_id)
    if p is None:
        return jsonify(error="not_found", message="Продукт не найден"), 404
    data = request.get_json(silent=True) or {}
    for field, column in (("name", "name"), ("url", "url"), ("description", "description"), ("icon", "icon")):
        if field in data:
            setattr(p, column, (data.get(field) or "").strip() or None)
    if "showOnHome" in data:
        p.show_on_home = bool(data.get("showOnHome"))
    if "ssoEnabled" in data:
        p.sso_enabled = bool(data.get("ssoEnabled"))
    if data.get("kind") in ("product", "repository"):
        p.kind = data["kind"]
    if "sortOrder" in data:
        p.sort_order = int(data.get("sortOrder") or 100)
    if p.name is None or not p.name:
        return jsonify(error="invalid_request", message="Название не может быть пустым"), 400
    db.session.commit()
    return jsonify(_product_payload(p))


@integrations_bp.route("/products/<int:product_id>", methods=["DELETE"])
@require_capability("integrations.manage")
def delete_product(product_id):
    p = db.session.get(ProductLink, product_id)
    if p is None:
        return jsonify(error="not_found", message="Продукт не найден"), 404
    db.session.delete(p)
    db.session.commit()
    return "", 204


# --- Открытый API v1 для продуктов линейки (Bearer, без сессии/CSRF) ---

@integrations_v1_bp.route("/ping", methods=["GET"])
@v1_rate_limit
def v1_ping():
    key, error = integration_keys.authenticate_key()
    if error is not None:
        return error
    return jsonify(pong=True, app=key.app, scopes=key.scopes)


@integrations_v1_bp.route("/org-structure", methods=["GET"])
@v1_rate_limit
@require_scope("org.read")
def v1_org_structure():
    departments = Department.query.order_by(Department.name).all()
    positions = Position.query.order_by(Position.name).all()
    return jsonify(
        departments=[{"id": d.id, "name": d.name, "parentId": d.parent_id}
                    for d in departments],
        positions=[{"id": p.id, "name": p.name} for p in positions],
    )


@integrations_v1_bp.route("/employees", methods=["GET"])
@v1_rate_limit
@require_scope("org.read")
def v1_employees():
    """Состав организации для продуктов линейки. ПДн (даты рождения, телефоны,
    фото) внешним системам не отдаётся — только ФИО/отдел/должность/контакты."""
    from app.portal.routes import _employee_payload

    employees = Employee.query.filter_by(is_active=True).all()
    payload = [_employee_payload(e) for e in employees]
    return jsonify(items=[
        {k: v for k, v in p.items() if k not in ("birthDate", "photoUrl", "phone")}
        for p in payload
    ])


@integrations_v1_bp.route("/announcements", methods=["GET"])
@v1_rate_limit
@require_scope("news.read")
def v1_announcements():
    limit = min(int(request.args.get("limit", 20) or 20), 100)
    items = Announcement.query.order_by(Announcement.published_at.desc()).limit(limit).all()
    return jsonify(items=[
        {"id": a.id, "title": a.title, "body": a.body,
         "isImportant": a.is_important, "authorName": a.author_name,
         "publishedAt": a.published_at.isoformat()}
        for a in items
    ])


@integrations_v1_bp.route("/sso/validate", methods=["POST"])
@v1_rate_limit
@require_scope("sso.verify")
def v1_sso_validate():
    """Валидация SSO-токена портала: возвращает личность для локального входа продукта."""
    from itsdangerous import BadSignature, SignatureExpired

    from app.auth.routes import SSO_TOKEN_TTL, _sso_serializer

    token = (request.get_json(silent=True) or {}).get("token") or ""
    try:
        payload = _sso_serializer().loads(token, max_age=SSO_TOKEN_TTL)
    except SignatureExpired:
        return jsonify(error="token_expired", message="SSO-токен истёк"), 401
    except BadSignature:
        return jsonify(error="token_invalid", message="SSO-токен недействителен"), 401
    return jsonify(login=payload.get("login"),
                   displayName=payload.get("displayName"),
                   email=payload.get("email"),
                   role=payload.get("role"))


@integrations_v1_bp.route("/vacations", methods=["POST"])
@v1_rate_limit
@require_scope("calendar.write")
def v1_push_vacations():
    """Приём отпусков от vacation-planner (идемпотентно по externalId).

    Тело: {"vacations": [{"externalId": "vp-123", "employeeName": "Иванов И. И.",
                           "startsOn": "2026-12-20", "endsOn": "2026-12-31"}]}
    """
    from app.models import CalendarEvent

    data = request.get_json(silent=True) or {}
    vacations = data.get("vacations") or []
    created = updated = skipped = 0
    for v in vacations:
        external_id = str(v.get("externalId") or "").strip()
        employee_name = (v.get("employeeName") or "").strip()
        starts_on = str(v.get("startsOn") or "")[:10]
        ends_on = str(v.get("endsOn") or "")[:10]
        if not external_id or not employee_name or not starts_on:
            skipped += 1
            continue
        import datetime as dt

        try:
            start = dt.date.fromisoformat(starts_on)
            end = dt.date.fromisoformat(ends_on) if ends_on else None
        except ValueError:
            skipped += 1
            continue
        row = CalendarEvent.query.filter_by(kind="vacation", external_id=external_id).first()
        title = f"🌴 Отпуск: {employee_name}"
        if row is None:
            db.session.add(CalendarEvent(title=title[:200], starts_on=start, ends_on=end,
                                         kind="vacation", external_id=external_id,
                                         created_by=f"integration:{request.headers.get('X-App', 'line')}"))
            created += 1
        else:
            row.title = title[:200]
            row.starts_on = start
            row.ends_on = end
            updated += 1
    db.session.commit()
    return jsonify(created=created, updated=updated, skipped=skipped), 200

"""История изменений сущностей (/api/history).

Записи создаёт backend в момент мутаций (см. app.services.history_service):
здесь они только читаются. Формат записи — history_service.payload:
id, at, entityType, entityId, action, actorId, actorLogin, changes
(«было → стало» по полям).

GET /api/history/entity/<entity_type>/<entity_id> — история одной сущности,
GET /api/history/activity — общая лента изменений с фильтрами entityType,
actor (логин, также author) и периодом from/to.

Чувствительные типы сущностей (учётные записи, настройки, ключи интеграций)
видны не всякому сотруднику: для них требуется соответствующее полномочие.
"""

import datetime as dt
import re

from flask import jsonify, request

from app.auth.security import current_user_id, login_required
from app.history import history_bp
from app.models import EntityHistoryEntry
from app.services.history_service import payload
from app.services.permission_service import has_capability, permission_denied_response
from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

# Тип сущности: латиница в нижнем регистре (employee, policy, user…).
ENTITY_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
# Чувствительные типы: история доступна только с соответствующим полномочием.
SENSITIVE_ENTITY_CAPABILITIES = {
    "user": "users.manage",
    "settings": "settings.manage",
    "integration_key": "integrations.manage",
}


def _hidden_entity_types():
    """Типы сущностей, скрытые от текущего пользователя."""
    uid = current_user_id()
    return [entity_type for entity_type, capability in SENSITIVE_ENTITY_CAPABILITIES.items()
            if not has_capability(uid, capability)]


def _actor_filter(query):
    """Фильтр по автору: actor (логин) или author — то же самое."""
    actor = (request.args.get("actor") or request.args.get("author") or "").strip()
    if actor:
        query = query.filter(EntityHistoryEntry.actor_login == actor)
    return query


def _parse_moment(raw: str, *, end_of_day: bool = False) -> dt.datetime:
    """Дата/момент из запроса — в UTC без часового пояса (так хранится поле at).

    Принимается и дата (YYYY-MM-DD), и ISO-дата с временем; «to» без времени
    означает конец дня.
    """
    text = (raw or "").strip()
    if not text:
        raise ValueError("пустая дата")
    if len(text) == 10:
        day = dt.date.fromisoformat(text)
        return dt.datetime.combine(day, dt.time.max if end_of_day else dt.time.min)
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    parsed = dt.datetime.fromisoformat(normalized)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return parsed


def _date_filters(query):
    """Фильтры периода from/to; при некорректной дате — (None, ошибка)."""
    raw_from = request.args.get("from")
    raw_to = request.args.get("to")
    try:
        if raw_from:
            query = query.filter(EntityHistoryEntry.at >= _parse_moment(raw_from))
        if raw_to:
            query = query.filter(EntityHistoryEntry.at <= _parse_moment(raw_to, end_of_day=True))
    except ValueError:
        return None, ({"error": "invalid_request",
                       "message": "Параметры from и to должны быть датами в формате ISO"}, 400)
    return query, None


def _page_params():
    """Номер страницы и её размер (единые для всех реестров)."""
    try:
        page = parse_page(request.args.get("page"))
        per_page = parse_per_page(request.args.get("perPage"))
    except ValueError as exc:
        return None, ({"error": "invalid_request", "message": str(exc)}, 400)
    return (page, per_page), None


@history_bp.route("/entity/<string:entity_type>/<string:entity_id>", methods=["GET"])
@login_required
def entity_history(entity_type: str, entity_id: str):
    """История изменений одной сущности: от новых к старым, с постраничной выдачей."""
    uid = current_user_id()
    if not ENTITY_TYPE.match(entity_type):
        return jsonify(error="invalid_request", message="Неизвестный тип сущности"), 400
    entity_id = (entity_id or "").strip()
    if not entity_id or len(entity_id) > 48:
        return jsonify(error="invalid_request", message="Некорректный идентификатор сущности"), 400

    capability = SENSITIVE_ENTITY_CAPABILITIES.get(entity_type)
    if capability and not has_capability(uid, capability):
        return permission_denied_response("Недостаточно прав для просмотра истории этой сущности")

    page_params, error = _page_params()
    if error is not None:
        body, status = error
        return jsonify(body), status

    query = EntityHistoryEntry.query.filter(
        EntityHistoryEntry.entity_type == entity_type,
        EntityHistoryEntry.entity_id == entity_id,
    )
    query = _actor_filter(query)
    order, _key, _direction = parse_sort(
        request.args,
        {"at": EntityHistoryEntry.at},
        default_key="at", default_dir="desc")
    query = query.order_by(*order, EntityHistoryEntry.id.desc())
    page, per_page = page_params
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[payload(entry) for entry in items], **meta)


@history_bp.route("/activity", methods=["GET"])
@login_required
def activity():
    """Общая лента изменений: фильтры entityType, actor (логин), период from/to."""
    query = EntityHistoryEntry.query
    entity_type = (request.args.get("entityType") or "").strip()
    if entity_type:
        query = query.filter(EntityHistoryEntry.entity_type == entity_type)
    query = _actor_filter(query)
    hidden = _hidden_entity_types()
    if hidden:
        query = query.filter(~EntityHistoryEntry.entity_type.in_(hidden))
    query, error = _date_filters(query)
    if error is not None:
        body, status = error
        return jsonify(body), status

    page_params, error = _page_params()
    if error is not None:
        body, status = error
        return jsonify(body), status

    order, _key, _direction = parse_sort(
        request.args,
        {"at": EntityHistoryEntry.at},
        default_key="at", default_dir="desc")
    query = query.order_by(*order, EntityHistoryEntry.id.desc())
    page, per_page = page_params
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[payload(entry) for entry in items], **meta)

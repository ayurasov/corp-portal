"""Корпоративные реестры компании (релиз 1.5.0).

Пять реестров перенесены со старого портала (списки List12, List2, List42,
List7, List67): контрагенты, совместимое ПО, серверная инфраструктура,
контроль СМИ и демо-стенды продуктов. Общее у всех:

  * поиск, фильтры, сортировка и постраничная выдача выполняются в базе
    (app.table_query) — сортировка охватывает весь набор, а не страницу;
  * формат ответа списка: {"items": [...], "total": N, "page": N,
    "perPage": N, "pages": N}; у реестров со счётчиками дополнительно facets;
  * запись (создание, правка, удаление) — по полномочию registries.manage;
  * чтение серверной инфраструктуры — отдельно, по полномочию infra.view:
    внутренние адреса и состав стендов видят не все;
  * каждое изменение пишется в журнал аудита.

Служебные поля source_id и source_created_at приходят из импорта со старого
портала: через API они не принимаются и не редактируются, но sourceId виден
в ответе списка — по нему запись опознаётся при переносе данных.
"""

import datetime as dt
from dataclasses import dataclass, field

from flask import jsonify, request
from sqlalchemy import func, or_

from app.auth.security import login_required
from app.extensions import db
from app.models import Counterparty, DemoStand, MediaMention, ServerNode, SoftwareItem
from app.registries import registries_bp
from app.services import audit
from app.services.permission_service import require_capability
from app.table_query import apply_page, parse_page, parse_per_page, parse_sort
from app.text_utils import normalize_like, normalize_text

# Коды ошибок ответа — как в остальных разделах портала.
ERROR_INVALID = "invalid_request"
ERROR_NOT_FOUND = "not_found"


@dataclass(frozen=True)
class EditField:
    """Одно редактируемое поле реестра: имя в API, колонка модели и тип."""

    key: str            # имя поля в API (camelCase)
    column: str         # колонка модели
    kind: str = "text"  # text | date | number
    limit: int = 0      # предел длины текста (0 — без предела)
    required: bool = False
    label: str = ""     # подпись поля в сообщении об ошибке


@dataclass(frozen=True)
class Registry:
    """Описание реестра: модель, поля, фильтры, сортировка и счётчики."""

    name: str                 # имя реестра в URL и в действиях аудита
    entity: str               # имя сущности в журнале аудита
    model: object
    fields: tuple             # редактируемые поля (EditField)
    required_key: str         # обязательное поле
    required_message: str     # сообщение об ошибке по обязательному полю
    search_columns: tuple     # колонки, по которым ищет q
    filters: tuple = ()       # (имя параметра, колонка) — точное совпадение
    facets: tuple = ()        # (имя счётчика, колонка) — для панелей фильтров
    sort_columns: dict = field(default_factory=dict)
    default_sort: str = ""
    default_dir: str = "asc"
    payload: object = None    # функция: модель → карточка для API
    extra_filter: object = None  # функция: (реестр, выборка, args) → выборка
    audit_key: str = ""       # опознавательное поле для журнала аудита


# --- карточки записей (camelCase) ---


def _counterparty_payload(row: Counterparty) -> dict:
    return {
        "id": row.id,
        "sourceId": row.source_id,
        "name": row.name,
        "contactPerson": row.contact_person,
        "phone": row.phone,
        "email": row.email,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
    }


def _software_payload(row: SoftwareItem) -> dict:
    return {
        "id": row.id,
        "sourceId": row.source_id,
        "name": row.name,
        "category": row.category,
        "status": row.status,
        "technology": row.technology,
        "links": row.links,
        "notes": row.notes,
        "variant": row.variant,
        "version": row.version,
        "title": row.title,
        # дата создания записи на источнике — служебная, но полезная
        "createdAt": row.source_created_at.isoformat() if row.source_created_at else None,
    }


def _server_payload(row: ServerNode) -> dict:
    return {
        "id": row.id,
        "sourceId": row.source_id,
        "internalIp": row.internal_ip,
        "externalIp": row.external_ip,
        "platform": row.platform,
        "config": row.config,
        "cpu": row.cpu,
        "ram": row.ram,
        "ssd": row.ssd,
        "hdd": row.hdd,
        "raidConfig": row.raid_config,
        "purpose": row.purpose,
        "vms": row.vms,
        "project": row.project,
        "comment": row.comment,
        "checkNote": row.check_note,
        "createdAt": row.source_created_at.isoformat() if row.source_created_at else None,
    }


def _media_payload(row: MediaMention) -> dict:
    return {
        "id": row.id,
        "sourceId": row.source_id,
        "url": row.url,
        "title": row.title,
        "source": row.source,
        "publishedAt": row.published_at.isoformat() if row.published_at else None,
        "comment": row.comment,
        "createdAt": row.created_at.isoformat() if row.created_at else None,
    }


def _stand_payload(row: DemoStand) -> dict:
    return {
        "id": row.id,
        "sourceId": row.source_id,
        "product": row.product,
        "url": row.url,
        "status": row.status,
        "contact": row.contact,
        "reservedUntil": row.reserved_until.isoformat() if row.reserved_until else None,
        "createdAt": row.source_created_at.isoformat() if row.source_created_at else None,
    }


# --- особые фильтры реестров ---


def _counterparties_filter(spec: Registry, query, args):
    """Отбор записей с контактами: hasContacts=1 оставляет тех, у кого есть
    телефон или почта."""
    flag = (args.get("hasContacts") or "").strip().lower()
    if flag in ("1", "true", "yes", "да"):
        query = query.filter(or_(func.trim(Counterparty.phone) != "",
                                 func.trim(Counterparty.email) != ""))
    return query


def _media_filter(spec: Registry, query, args):
    """Отбор по датам публикации: from/to — границы по published_at."""
    date_from = _parse_date(args.get("from"))
    date_to = _parse_date(args.get("to"))
    if date_from:
        query = query.filter(MediaMention.published_at >= date_from)
    if date_to:
        query = query.filter(MediaMention.published_at <= date_to)
    return query


# --- описания реестров ---

COUNTERPARTIES = Registry(
    name="counterparties",
    entity="counterparty",
    model=Counterparty,
    fields=(
        EditField("name", "name", limit=500, required=True, label="название"),
        EditField("contactPerson", "contact_person", limit=250, label="контактное лицо"),
        EditField("phone", "phone", limit=64, label="телефон"),
        EditField("email", "email", limit=160, label="почта"),
    ),
    required_key="name",
    required_message="Укажите название контрагента",
    search_columns=("name", "contact_person", "phone", "email"),
    sort_columns={
        "name": Counterparty.name,
        "contactPerson": Counterparty.contact_person,
        "createdAt": Counterparty.created_at,
    },
    default_sort="name",
    payload=_counterparty_payload,
    extra_filter=_counterparties_filter,
    audit_key="name",
)

SOFTWARE = Registry(
    name="software",
    entity="software",
    model=SoftwareItem,
    fields=(
        EditField("name", "name", limit=250, required=True, label="название"),
        EditField("category", "category", limit=160, label="категория"),
        EditField("status", "status", limit=80, label="статус"),
        EditField("technology", "technology", limit=250, label="технология"),
        EditField("links", "links", label="ссылки"),
        EditField("notes", "notes", label="примечания"),
        EditField("variant", "variant", limit=250, label="вариант"),
        EditField("version", "version", limit=64, label="версия"),
        EditField("title", "title", limit=250, label="заголовок"),
    ),
    required_key="name",
    required_message="Укажите название программного обеспечения",
    search_columns=("name", "category", "technology", "notes"),
    filters=(("category", "category"), ("status", "status")),
    facets=(("category", "category"), ("status", "status")),
    sort_columns={
        "name": SoftwareItem.name,
        "category": SoftwareItem.category,
        "status": SoftwareItem.status,
        "createdAt": SoftwareItem.source_created_at,
    },
    default_sort="name",
    payload=_software_payload,
    audit_key="name",
)

INFRASTRUCTURE = Registry(
    name="infrastructure",
    entity="server",
    model=ServerNode,
    fields=(
        EditField("internalIp", "internal_ip", limit=64, required=True, label="внутренний адрес"),
        EditField("externalIp", "external_ip", limit=64, label="внешний адрес"),
        EditField("platform", "platform", limit=160, label="платформа"),
        EditField("config", "config", label="конфигурация"),
        EditField("cpu", "cpu", kind="number", label="CPU"),
        EditField("ram", "ram", kind="number", label="RAM"),
        EditField("ssd", "ssd", kind="number", label="SSD"),
        EditField("hdd", "hdd", kind="number", label="HDD"),
        EditField("raidConfig", "raid_config", limit=160, label="RAID"),
        EditField("purpose", "purpose", limit=250, label="назначение"),
        EditField("vms", "vms", label="виртуальные машины"),
        EditField("project", "project", limit=250, label="проект"),
        EditField("comment", "comment", label="комментарий"),
        EditField("checkNote", "check_note", limit=250, label="примечание проверки"),
    ),
    required_key="internalIp",
    required_message="Укажите внутренний адрес сервера",
    search_columns=("internal_ip", "external_ip", "purpose", "platform",
                    "vms", "project", "comment"),
    filters=(("purpose", "purpose"), ("platform", "platform")),
    facets=(("purpose", "purpose"), ("platform", "platform")),
    sort_columns={
        "internalIp": ServerNode.internal_ip,
        "purpose": ServerNode.purpose,
        "platform": ServerNode.platform,
        "cpu": ServerNode.cpu,
        "ram": ServerNode.ram,
        "ssd": ServerNode.ssd,
        "hdd": ServerNode.hdd,
        "createdAt": ServerNode.source_created_at,
    },
    default_sort="internalIp",
    payload=_server_payload,
    audit_key="internalIp",
)

MEDIA = Registry(
    name="media",
    entity="media",
    model=MediaMention,
    fields=(
        EditField("url", "url", limit=500, required=True, label="ссылка"),
        EditField("title", "title", limit=500, label="заголовок"),
        EditField("source", "source", limit=250, label="источник"),
        EditField("publishedAt", "published_at", kind="date", label="дата публикации"),
        EditField("comment", "comment", label="комментарий"),
    ),
    required_key="url",
    required_message="Укажите ссылку на публикацию",
    search_columns=("title", "url", "source", "comment"),
    sort_columns={
        "publishedAt": MediaMention.published_at,
        "title": MediaMention.title,
    },
    default_sort="publishedAt",
    default_dir="desc",
    payload=_media_payload,
    extra_filter=_media_filter,
    audit_key="url",
)

STANDS = Registry(
    name="stands",
    entity="stand",
    model=DemoStand,
    fields=(
        EditField("product", "product", limit=250, required=True, label="продукт"),
        EditField("url", "url", limit=500, label="ссылка"),
        EditField("status", "status", limit=80, label="статус"),
        EditField("contact", "contact", limit=250, label="контакт"),
        EditField("reservedUntil", "reserved_until", kind="date", label="дата резерва"),
    ),
    required_key="product",
    required_message="Укажите продукт стенда",
    search_columns=("product", "contact", "url"),
    filters=(("status", "status"),),
    facets=(("status", "status"),),
    sort_columns={
        "product": DemoStand.product,
        "status": DemoStand.status,
        "reservedUntil": DemoStand.reserved_until,
    },
    default_sort="product",
    payload=_stand_payload,
    audit_key="product",
)


# --- общие помощники ---


def _invalid(message: str):
    """Ответ об ошибке запроса — тот же формат, что в остальных разделах."""
    return jsonify(error=ERROR_INVALID, message=message), 400


def _not_found():
    """Ответ об отсутствии записи."""
    return jsonify(error=ERROR_NOT_FOUND, message="Запись не найдена"), 404


def _parse_date(value):
    """Дата из ISO-строки (YYYY-MM-DD); None — значение не задано или не разобрано."""
    if value in (None, ""):
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _search(columns, term):
    """Поиск «содержит» по набору колонок; спецсимволы LIKE экранированы."""
    like = f"%{normalize_like(term)}%"
    return or_(*[column.ilike(like, escape="\\") for column in columns])


def _apply_filters(spec: Registry, query, args, skip_column=None):
    """Фильтры реестра: точное совпадение по колонкам и особые фильтры реестра."""
    for param, column_name in spec.filters:
        if skip_column is not None and column_name == skip_column:
            continue
        value = (args.get(param) or "").strip()
        if value:
            query = query.filter(getattr(spec.model, column_name) == value)
    if spec.extra_filter is not None:
        query = spec.extra_filter(spec, query, args)
    return query


def _facets(spec: Registry, term: str, args) -> dict:
    """Счётчики значений для панелей быстрых фильтров.

    Счётчик считается без собственного фильтра — иначе выбор значения обнулял
    бы остальные счётчики (как в списке пользователей).
    """
    result = {}
    for name, column_name in spec.facets:
        column = getattr(spec.model, column_name)
        query = spec.model.query
        if term:
            query = query.filter(_search(
                [getattr(spec.model, c) for c in spec.search_columns], term))
        query = _apply_filters(spec, query, args, skip_column=column_name)
        rows = query.with_entities(column, func.count()).group_by(column).all()
        counts = {value: count for value, count in rows if value not in (None, "")}
        result[name] = [{"value": value, "count": count} for value, count in
                        sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    return result


def _convert_value(f: EditField, raw):
    """Значение поля из тела запроса: (значение, ответ-ошибка)."""
    label = f.label or f.key
    if f.kind == "text":
        if isinstance(raw, (dict, list, bool)):
            return None, _invalid(f"Некорректное значение поля «{label}»")
        value = normalize_text(raw)
        if f.limit:
            value = value[:f.limit]
        return (value or None), None
    if f.kind == "date":
        if raw in (None, ""):
            return None, None
        try:
            return dt.date.fromisoformat(str(raw)[:10]), None
        except (TypeError, ValueError):
            return None, _invalid(f"Некорректная дата в поле «{label}»")
    if f.kind == "number":
        if raw in (None, ""):
            return None, None
        if isinstance(raw, bool):
            return None, _invalid(f"Некорректное число в поле «{label}»")
        try:
            return float(raw), None
        except (TypeError, ValueError):
            return None, _invalid(f"Некорректное число в поле «{label}»")
    return raw, None


def _collect_values(spec: Registry, data: dict, *, creating: bool):
    """Значения редактируемых полей из тела запроса.

    Возвращает (pairs, error): pairs — список (ключ API, колонка, значение),
    error — готовый ответ 400, если значение некорректно или не заполнено
    обязательное поле.
    """
    pairs = []
    for f in spec.fields:
        if not creating and f.key not in data:
            continue
        value, error = _convert_value(f, data.get(f.key))
        if error is not None:
            return [], error
        if f.required and not value:
            return [], _invalid(spec.required_message)
        pairs.append((f.key, f.column, value))
    return pairs, None


def _audit_column(spec: Registry) -> str:
    """Колонка опознавательного поля реестра — для журнала аудита."""
    for f in spec.fields:
        if f.key == spec.audit_key:
            return f.column
    return "id"


def _audit_details(spec: Registry, row) -> dict:
    """Подробности события аудита: опознавательное поле записи."""
    return {spec.audit_key: getattr(row, _audit_column(spec), None)}


# --- списки ---


def _list_response(spec: Registry):
    """Список записей реестра: поиск, фильтры, сортировка и постраничная выдача."""
    term = normalize_like(request.args.get("q"))
    query = spec.model.query
    if term:
        query = query.filter(_search(
            [getattr(spec.model, c) for c in spec.search_columns], term))
    query = _apply_filters(spec, query, request.args)
    order, _key, _direction = parse_sort(
        request.args, spec.sort_columns,
        default_key=spec.default_sort, default_dir=spec.default_dir)
    query = query.order_by(*order, spec.model.id.asc())
    try:
        page = parse_page(request.args.get("page"))
        per_page = parse_per_page(request.args.get("perPage"))
    except ValueError as exc:
        return _invalid(str(exc))
    items, meta = apply_page(query, page=page, per_page=per_page)
    payload = {"items": [spec.payload(row) for row in items]}
    if spec.facets:
        payload["facets"] = _facets(spec, term, request.args)
    payload.update(meta)
    return jsonify(**payload)


@registries_bp.route("/counterparties", methods=["GET"])
@login_required
def list_counterparties():
    """Контрагенты — реестр организаций, с которыми ведётся переписка."""
    return _list_response(COUNTERPARTIES)


@registries_bp.route("/software", methods=["GET"])
@login_required
def list_software():
    """Совместимое программное обеспечение."""
    return _list_response(SOFTWARE)


@registries_bp.route("/infrastructure", methods=["GET"])
@login_required
@require_capability("infra.view")
def list_infrastructure():
    """Серверная инфраструктура — по полномочию infra.view."""
    return _list_response(INFRASTRUCTURE)


@registries_bp.route("/media", methods=["GET"])
@login_required
def list_media():
    """Контроль СМИ — упоминания компании в прессе."""
    return _list_response(MEDIA)


@registries_bp.route("/stands", methods=["GET"])
@login_required
def list_stands():
    """Демо-стенды продуктов линейки."""
    return _list_response(STANDS)


# --- записи ---


def _create_response(spec: Registry):
    """Создание записи реестра."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    pairs, error = _collect_values(spec, data, creating=True)
    if error is not None:
        return error
    row = spec.model(**{column: value for _key, column, value in pairs})
    db.session.add(row)
    db.session.commit()
    audit.log(f"{spec.name}.created", spec.entity, row.id,
              details=_audit_details(spec, row))
    return jsonify(item=spec.payload(row)), 201


def _update_response(spec: Registry, row_id: int):
    """Правка записи реестра."""
    row = db.session.get(spec.model, row_id)
    if row is None:
        return _not_found()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    pairs, error = _collect_values(spec, data, creating=False)
    if error is not None:
        return error
    changed = []
    for key, column, value in pairs:
        if getattr(row, column) != value:
            changed.append(key)
        setattr(row, column, value)
    db.session.commit()
    audit.log(f"{spec.name}.updated", spec.entity, row.id,
              details={"fields": changed or ["-"]})
    return jsonify(item=spec.payload(row))


def _delete_response(spec: Registry, row_id: int):
    """Удаление записи реестра."""
    row = db.session.get(spec.model, row_id)
    if row is None:
        return _not_found()
    details = _audit_details(spec, row)
    db.session.delete(row)
    db.session.commit()
    audit.log(f"{spec.name}.deleted", spec.entity, row_id, details=details)
    return jsonify(ok=True)


@registries_bp.route("/counterparties", methods=["POST"])
@require_capability("registries.manage")
def create_counterparty():
    """Новый контрагент."""
    return _create_response(COUNTERPARTIES)


@registries_bp.route("/counterparties/<int:row_id>", methods=["PATCH"])
@require_capability("registries.manage")
def update_counterparty(row_id):
    """Правка контрагента."""
    return _update_response(COUNTERPARTIES, row_id)


@registries_bp.route("/counterparties/<int:row_id>", methods=["DELETE"])
@require_capability("registries.manage")
def delete_counterparty(row_id):
    """Удаление контрагента."""
    return _delete_response(COUNTERPARTIES, row_id)


@registries_bp.route("/software", methods=["POST"])
@require_capability("registries.manage")
def create_software():
    """Новая запись о программном обеспечении."""
    return _create_response(SOFTWARE)


@registries_bp.route("/software/<int:row_id>", methods=["PATCH"])
@require_capability("registries.manage")
def update_software(row_id):
    """Правка записи о программном обеспечении."""
    return _update_response(SOFTWARE, row_id)


@registries_bp.route("/software/<int:row_id>", methods=["DELETE"])
@require_capability("registries.manage")
def delete_software(row_id):
    """Удаление записи о программном обеспечении."""
    return _delete_response(SOFTWARE, row_id)


@registries_bp.route("/infrastructure", methods=["POST"])
@require_capability("registries.manage")
def create_infrastructure():
    """Новый сервер в реестре инфраструктуры."""
    return _create_response(INFRASTRUCTURE)


@registries_bp.route("/infrastructure/<int:row_id>", methods=["PATCH"])
@require_capability("registries.manage")
def update_infrastructure(row_id):
    """Правка записи о сервере."""
    return _update_response(INFRASTRUCTURE, row_id)


@registries_bp.route("/infrastructure/<int:row_id>", methods=["DELETE"])
@require_capability("registries.manage")
def delete_infrastructure(row_id):
    """Удаление записи о сервере."""
    return _delete_response(INFRASTRUCTURE, row_id)


@registries_bp.route("/media", methods=["POST"])
@require_capability("registries.manage")
def create_media():
    """Новое упоминание в прессе."""
    return _create_response(MEDIA)


@registries_bp.route("/media/<int:row_id>", methods=["PATCH"])
@require_capability("registries.manage")
def update_media(row_id):
    """Правка упоминания в прессе."""
    return _update_response(MEDIA, row_id)


@registries_bp.route("/media/<int:row_id>", methods=["DELETE"])
@require_capability("registries.manage")
def delete_media(row_id):
    """Удаление упоминания в прессе."""
    return _delete_response(MEDIA, row_id)


@registries_bp.route("/stands", methods=["POST"])
@require_capability("registries.manage")
def create_stand():
    """Новый демо-стенд."""
    return _create_response(STANDS)


@registries_bp.route("/stands/<int:row_id>", methods=["PATCH"])
@require_capability("registries.manage")
def update_stand(row_id):
    """Правка демо-стенда."""
    return _update_response(STANDS, row_id)


@registries_bp.route("/stands/<int:row_id>", methods=["DELETE"])
@require_capability("registries.manage")
def delete_stand(row_id):
    """Удаление демо-стенда."""
    return _delete_response(STANDS, row_id)

"""Журнал регистрации корреспонденции: входящая/исходящая."""

import datetime as dt
import os
from urllib.parse import quote

from flask import jsonify, request
from sqlalchemy import and_, or_

from app.correspondence import correspondence_bp
from app.extensions import db
from app.models import CorrespondenceRecord
from app.services import audit
from app.services.permission_service import require_capability
from app.text_utils import normalize_text


def _payload(r: CorrespondenceRecord) -> dict:
    return {
        "id": r.id,
        "direction": r.direction,
        "regNumber": r.reg_number,
        "regDate": r.reg_date.isoformat(),
        "correspondent": r.correspondent,
        "counterpartyId": r.counterparty_id,
        "counterpartyPerson": r.counterparty_person,
        "subject": r.subject,
        "docNumber": r.doc_number,
        "docDate": r.doc_date.isoformat() if r.doc_date else None,
        "deliveryMethod": r.delivery_method,
        "responsible": r.responsible,
        "executor": r.executor,
        "phone": r.phone,
        # сканы письма: загрузка — correspondence.manage, просмотр — всем
        "attachments": [{"id": f.id, "title": f.title, "fileName": f.file_name,
                         "mimeType": f.mime_type, "size": f.size,
                         "contentUrl": f"/api/documents/{f.id}/content"}
                        for f in (r.files or [])],
    }


def _parse_date(value):
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _parse_counterparty_id(value):
    """Ссылка на контрагента: None (не выбран) или id существующей записи.

    Возвращает пару (id, ошибка): ошибка — текст сообщения, если контрагент
    не найден. Пустое значение ошибки не вызывает — корреспондент мог быть
    введён вручную.
    """
    if value in (None, "", 0, "0"):
        return None, None
    try:
        counterparty_id = int(value)
    except (TypeError, ValueError):
        return None, "Некорректный идентификатор контрагента"
    from app.models import Counterparty

    if db.session.get(Counterparty, counterparty_id) is None:
        return None, "Контрагент не найден в справочнике"
    return counterparty_id, None


def _notify_registered(record: CorrespondenceRecord, author_id: int | None) -> None:
    """Уведомить держателей полномочия о новой записи журнала.

    Автор записи уведомление не получает. Ссылка ведёт в раздел
    корреспонденции с поиском по регистрационному номеру; направление
    письма тоже указываем — раздел по умолчанию показывает входящие,
    и исходящее письмо иначе не нашлось бы.
    """
    from app.services import notification_service

    body = (f"{record.correspondent} · {record.subject}" if record.subject
            else record.correspondent)
    link = (f"/correspondence?q={quote(str(record.reg_number), safe='')}"
            f"&direction={record.direction}")
    notification_service.notify_capability_holders(
        "correspondence.registered",
        f"Зарегистрировано письмо №{record.reg_number}",
        body,
        capability="correspondence.manage",
        link=link,
        exclude_user_id=author_id,
    )


@correspondence_bp.route("", methods=["GET"])
def list_records():
    from app.auth.security import login_required

    return login_required(_list_impl)()


def _list_impl():
    """Журнал постранично: сортировка и отбор выполняются в базе.

    Два режима:
      * страничный (по умолчанию) — в ответе общее число записей, номер
        и размер страницы; параметры page/perPage/sort/dir;
      * курсорный (legacy) — если передан pageSize или cursor: подписанный
        курсор, стабильный порядок по дате по убыванию. Сохранён для
        клиентов, которые листают журнал кнопкой «Показать ещё».
    """
    from app.auth.security import current_user_id
    from app.pagination import (
        PaginationError, decode_cursor, encode_cursor,
        normalize_search, parse_page_size, query_fingerprint,
    )
    from app.table_query import (
        apply_page, natural_number_key, parse_page, parse_per_page, parse_sort,
    )

    try:
        user_id = current_user_id()
        direction = (request.args.get("direction") or "").strip()
        q = normalize_search(request.args.get("q"))
        date_from = _parse_date(request.args.get("from"))
        date_to = _parse_date(request.args.get("to"))
        if direction and direction not in ("incoming", "outgoing"):
            raise PaginationError("direction должен быть incoming или outgoing")

        query = CorrespondenceRecord.query
        if direction:
            query = query.filter_by(direction=direction)
        if q:
            like = f"%{q}%"
            query = query.filter(
                CorrespondenceRecord.correspondent.ilike(like)
                | CorrespondenceRecord.subject.ilike(like)
                | CorrespondenceRecord.reg_number.ilike(like)
            )
        if date_from:
            query = query.filter(CorrespondenceRecord.reg_date >= date_from)
        if date_to:
            query = query.filter(CorrespondenceRecord.reg_date <= date_to)

        sort_columns = {
            "regNumber": natural_number_key(CorrespondenceRecord.reg_number),
            "regDate": CorrespondenceRecord.reg_date,
            "correspondent": CorrespondenceRecord.correspondent,
            "subject": CorrespondenceRecord.subject,
            "executor": CorrespondenceRecord.executor,
        }
        order, sort_key, sort_dir = parse_sort(
            request.args, sort_columns, default_key="regDate", default_dir="desc")

        cursor_token = request.args.get("cursor")
        legacy_cursor = bool(cursor_token) or "pageSize" in request.args
        if legacy_cursor:
            # курсорный режим (фаза 12): порядок строго по (дата, номер, id)
            # по убыванию; курсор подписан и привязан к пользователю и фильтрам
            if sort_key != "regDate" or sort_dir != "desc":
                raise PaginationError(
                    "Курсорная пагинация доступна только при сортировке по дате по убыванию")
            query_hash = query_fingerprint({
                "filters": {"direction": direction, "q": q,
                            "from": date_from.isoformat() if date_from else None,
                            "to": date_to.isoformat() if date_to else None},
            })
            if cursor_token:
                cursor = decode_cursor(cursor_token, resource="correspondence",
                                       user_id=user_id, query_hash=query_hash)
                key = cursor["k"]  # составной ключ [рег. дата ISO, рег. номер]
                if not isinstance(key, list) or len(key) != 2:
                    raise PaginationError("Курсор не содержит позиции сортировки")
                try:
                    cursor_date = dt.date.fromisoformat(str(key[0])[:10])
                except ValueError as exc:
                    raise PaginationError("Курсор содержит некорректную дату") from exc
                cursor_number = str(key[1])
                cursor_id = int(cursor["id"])
                query = query.filter(
                    or_(
                        CorrespondenceRecord.reg_date < cursor_date,
                        and_(CorrespondenceRecord.reg_date == cursor_date,
                             CorrespondenceRecord.reg_number < cursor_number),
                        and_(CorrespondenceRecord.reg_date == cursor_date,
                             CorrespondenceRecord.reg_number == cursor_number,
                             CorrespondenceRecord.id < cursor_id),
                    ))
            page_size = parse_page_size(request.args.get("pageSize"))
            rows = (query.order_by(CorrespondenceRecord.reg_date.desc(),
                                   CorrespondenceRecord.reg_number.desc(),
                                   CorrespondenceRecord.id.desc())
                    .limit(page_size + 1).all())
            has_more = len(rows) > page_size
            items = rows[:page_size]
            next_cursor = None
            if has_more and items:
                last = items[-1]
                next_cursor = encode_cursor(
                    resource="correspondence", user_id=user_id,
                    last_value=[last.reg_date.isoformat(), last.reg_number],
                    last_id=last.id,
                    query_hash=query_hash,
                )
            return jsonify(items=[_payload(r) for r in items],
                           nextCursor=next_cursor, hasMore=has_more)

        page = parse_page(request.args.get("page"))
        per_page = parse_per_page(request.args.get("perPage"))
        query = query.order_by(*order, CorrespondenceRecord.reg_number.asc(),
                               CorrespondenceRecord.id.asc())
        items, meta = apply_page(query, page=page, per_page=per_page)
        return jsonify(items=[_payload(r) for r in items], **meta)
    except PaginationError as exc:
        return jsonify(error="pagination_error", message=str(exc)), 400


@correspondence_bp.route("/export", methods=["GET"])
def export_records():
    from app.auth.security import login_required

    return login_required(_export_impl)()


def _export_impl():
    from app.portal.routes import _csv_response

    direction = request.args.get("direction")
    query = CorrespondenceRecord.query
    if direction in ("incoming", "outgoing"):
        query = query.filter_by(direction=direction)
    items = query.order_by(CorrespondenceRecord.reg_date.desc()).all()
    rows = [
        ["Входящее" if r.direction == "incoming" else "Исходящее",
         r.reg_number, r.reg_date.strftime("%d.%m.%Y"), r.correspondent,
         r.counterparty_person or "", r.subject or "", r.doc_number or "",
         r.doc_date.strftime("%d.%m.%Y") if r.doc_date else "",
         r.delivery_method or "", r.responsible or "", r.executor or ""]
        for r in items
    ]
    return _csv_response(rows, ["Направление", "Рег. №", "Дата регистрации",
                                "Корреспондент", "Автор/Получатель", "Тема",
                                "Исх. №", "Дата документа", "Способ",
                                "Ответственный", "Исполнитель"], "correspondence.csv")


@correspondence_bp.route("/next-number", methods=["GET"])
@require_capability("correspondence.manage")
def next_number():
    """Следующий регистрационный номер для направления (по максимуму за год)."""
    direction = "incoming" if request.args.get("direction") == "incoming" else "outgoing"
    year = dt.date.today().year
    rows = CorrespondenceRecord.query.filter_by(direction=direction).all()
    max_num = 0
    for r in rows:
        if r.reg_date and r.reg_date.year == year:
            try:
                max_num = max(max_num, int(float(r.reg_number)))
            except (TypeError, ValueError):
                continue
    return jsonify(nextNumber=str(max_num + 1))


@correspondence_bp.route("", methods=["POST"])
@require_capability("correspondence.manage")
def create_record():
    data = request.get_json(silent=True) or {}
    reg_date = _parse_date(data.get("regDate")) or dt.date.today()
    correspondent = normalize_text(data.get("correspondent"))
    if not correspondent:
        return jsonify(error="invalid_request", message="Укажите корреспондента"), 400
    reg_number = normalize_text(data.get("regNumber"))
    if not reg_number:
        return jsonify(error="invalid_request", message="Укажите регистрационный номер"), 400
    counterparty_id, error = _parse_counterparty_id(data.get("counterpartyId"))
    if error:
        return jsonify(error="invalid_request", message=error), 400
    r = CorrespondenceRecord(
        direction="incoming" if data.get("direction") == "incoming" else "outgoing",
        reg_number=reg_number[:32],
        reg_date=reg_date,
        correspondent=correspondent[:250],
        counterparty_id=counterparty_id,
        counterparty_person=normalize_text(data.get("counterpartyPerson")) or None,
        subject=normalize_text(data.get("subject")) or None,
        doc_number=normalize_text(data.get("docNumber")) or None,
        doc_date=_parse_date(data.get("docDate")),
        delivery_method=normalize_text(data.get("deliveryMethod")) or None,
        responsible=normalize_text(data.get("responsible")) or None,
        executor=normalize_text(data.get("executor")) or None,
        phone=normalize_text(data.get("phone")) or None,
    )
    db.session.add(r)
    db.session.commit()
    audit.log("correspondence.created", "correspondence", r.id,
              details={"direction": r.direction, "reg": r.reg_number})
    # Уведомление не должно ломать ответ: создание записи важнее.
    try:
        from flask import session

        _notify_registered(r, session.get("user_id"))
    except Exception:  # noqa: BLE001 — создание записи важнее уведомления
        db.session.rollback()
    return jsonify(_payload(r)), 201


@correspondence_bp.route("/<int:record_id>", methods=["PATCH"])
@require_capability("correspondence.manage")
def update_record(record_id):
    """Правка реквизитов записи журнала.

    Направление и регистрационный номер не меняются: по ним ведётся
    учёт и ссылаются вложения. Остальные реквизиты редактируются —
    письмо могло прийти с опечаткой или уточнёнными данными.
    """
    r = db.session.get(CorrespondenceRecord, record_id)
    if r is None:
        return jsonify(error="not_found", message="Запись не найдена"), 404
    data = request.get_json(silent=True) or {}

    correspondent = normalize_text(data.get("correspondent"))
    if "correspondent" in data and not correspondent:
        return jsonify(error="invalid_request", message="Укажите корреспондента"), 400

    changed = []
    if "regDate" in data:
        reg_date = _parse_date(data.get("regDate"))
        if reg_date is None:
            return jsonify(error="invalid_request", message="Некорректная дата регистрации"), 400
        if reg_date != r.reg_date:
            changed.append("regDate")
        r.reg_date = reg_date
    if "correspondent" in data and correspondent != r.correspondent:
        changed.append("correspondent")
        r.correspondent = correspondent[:250]
    for key, column, limit in (
        ("counterpartyPerson", "counterparty_person", 250),
        ("subject", "subject", 500),
        ("docNumber", "doc_number", 64),
        ("deliveryMethod", "delivery_method", 48),
        ("responsible", "responsible", 160),
        ("executor", "executor", 160),
        ("phone", "phone", 48),
    ):
        if key not in data:
            continue
        value = normalize_text(data.get(key)) or None
        if value != getattr(r, column):
            changed.append(key)
        setattr(r, column, value[:limit] if value else None)
    if "docDate" in data:
        doc_date = _parse_date(data.get("docDate"))
        if doc_date != r.doc_date:
            changed.append("docDate")
        r.doc_date = doc_date
    if "counterpartyId" in data:
        counterparty_id, error = _parse_counterparty_id(data.get("counterpartyId"))
        if error:
            return jsonify(error="invalid_request", message=error), 400
        if counterparty_id != r.counterparty_id:
            changed.append("counterpartyId")
        r.counterparty_id = counterparty_id

    db.session.commit()
    audit.log("correspondence.updated", "correspondence", r.id,
              details={"fields": ",".join(changed) or "-"})
    return jsonify(_payload(r))


@correspondence_bp.route("/<int:record_id>", methods=["DELETE"])
@require_capability("correspondence.manage")
def delete_record(record_id):
    r = db.session.get(CorrespondenceRecord, record_id)
    if r is None:
        return jsonify(error="not_found", message="Запись не найдена"), 404
    audit.log("correspondence.deleted", "correspondence", r.id,
              details={"direction": r.direction, "reg": r.reg_number})
    db.session.delete(r)
    db.session.commit()
    return "", 204


# --- Вложения записи журнала: сканы писем (correspondence.manage грузит, все смотрят) ---

@correspondence_bp.route("/<int:record_id>/attachments", methods=["POST"])
@require_capability("correspondence.manage")
def upload_attachment(record_id):
    from flask import session

    from app.models import DocumentFile, User
    from app.services import document_service

    record = db.session.get(CorrespondenceRecord, record_id)
    if record is None:
        return jsonify(error="not_found", message="Запись не найдена"), 404
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify(error="invalid_request", message="Файл не передан"), 400
    uid = session.get("user_id")
    uploader = db.session.get(User, uid) if uid else None
    try:
        doc = document_service.save_document(
            title=os.path.splitext(file.filename)[0],
            file_name=file.filename,
            content=file.read(),
            category=f"Корреспонденция {record.reg_number}",
            uploaded_by=uploader.login if uploader else None,
        )
    except document_service.DocumentStorageError as exc:
        return jsonify(error="invalid_request", message=str(exc)), 400
    doc.correspondence_id = record.id
    db.session.commit()
    audit.log("correspondence.attachment", "correspondence_record", record.id)
    return jsonify(id=doc.id, title=doc.title, fileName=doc.file_name,
                   mimeType=doc.mime_type, size=doc.size,
                   contentUrl=f"/api/documents/{doc.id}/content"), 201


@correspondence_bp.route("/attachments/<int:file_id>", methods=["DELETE"])
@require_capability("correspondence.manage")
def delete_attachment(file_id):
    from app.models import DocumentFile

    doc = db.session.get(DocumentFile, file_id)
    if doc is None or doc.correspondence_id is None:
        return jsonify(error="not_found", message="Вложение не найдено"), 404
    db.session.delete(doc)
    db.session.commit()
    audit.log("correspondence.attachment_deleted", "correspondence_record",
              doc.correspondence_id)
    return "", 204

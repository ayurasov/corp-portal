"""Данные портала: извещения, сотрудники, реестры, справочники."""

import datetime as dt
import inspect
import json
import os

from flask import current_app, jsonify, request, send_from_directory
from sqlalchemy import false, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.auth.security import current_user_id, login_required
from app.services import audit, notification_service
from app.services.document_text_index import content_snippet
from app.services.permission_service import has_capability, require_capability
from app.extensions import db
from app.models import (ActingAssignment, Announcement, AnnouncementRead,
                        CorrespondenceRecord, Department, DepartmentLead, Duty,
                        Employee, PolicyDocument, Position, ReportingLine, User)
from app.org import rules
from app.org import importer
from app.org import lines as line_rules
from app.org import transfer
from app.org import employee_transfer
from app.org.departments import AMBIGUOUS, has_sibling_name, ids_by_names, resolve_by_name
from app.org.snapshot import flat_departments, get_structure_snapshot
from app.org.state import bump_structure_version
from app.portal import portal_bp
from app.settings.routes import get_setting
from app.table_query import (
    apply_page, natural_number_key, parse_page, parse_per_page, parse_sort,
)
from app.text_utils import normalize_like, normalize_text

# Белые списки сортировки реестров: ключ фронта → колонка базы.
# Сортировка выполняется в базе — так она охватывает весь набор данных.
# Руководитель сотрудника — тот же справочник employees, но с псевдонимом:
# без него соединение «сотрудник → руководитель» конфликтует с основным.
ManagerAlias = aliased(Employee)

EMPLOYEE_SORT = {
    "fullName": Employee.full_name,
    "position": Position.name,
    "department": Department.name,
    "manager": ManagerAlias.full_name,
    "phoneExt": Employee.phone_ext,
    "email": Employee.email,
    "workFormat": Employee.work_mode,
    "location": Employee.location,
}

DUTY_SORT = {
    "title": Duty.title,
    "department": Duty.department_name,
    "responsiblePosition": Duty.responsible_position,
    "status": Duty.status,
    "version": Duty.version,
}

POLICY_SORT = {
    "number": natural_number_key(PolicyDocument.number),
    "docType": PolicyDocument.doc_type,
    "title": PolicyDocument.title,
    "actionStatus": PolicyDocument.action_status,
    "responsible": PolicyDocument.responsible,
    "version": PolicyDocument.version,
}

ANNOUNCEMENT_SORT = {
    "title": Announcement.title,
    "publishedAt": Announcement.published_at,
    "author": Announcement.author_name,
    "important": Announcement.is_important,
}


def _int_values(value) -> list[int]:
    """Целые значения параметра запроса: одно число или список через запятую.

    Принимает и строку («1,2»), и уже разобранный список значений. Значения,
    которые не являются целым числом, игнорируются: параметр фильтра не
    должен приводить к ошибке из-за опечатки в ссылке.
    """
    if isinstance(value, (list, tuple, set)):
        parts = [str(item).strip() for item in value]
    else:
        parts = [part.strip() for part in str(value or "").split(",")]
    return [int(part) for part in parts if part.isdigit()]


def _employee_payload(e: Employee) -> dict:
    return {
        "id": e.id,
        "fullName": e.full_name,
        "department": e.department.name if e.department else None,
        # идентификатор отдела — основной ключ контура: название отдела
        # больше не уникально и остаётся обратной совместимостью
        "departmentId": e.department_id,
        "position": e.position.name if e.position else None,
        "email": e.email,
        "phone": e.phone,
        "phoneExt": e.phone_ext,
        "telegram": e.telegram,
        "birthDate": e.birth_date.isoformat() if e.birth_date else None,
        "workMode": e.work_mode,
        "location": e.location,
        "photoUrl": f"/api/photos/{e.id}.jpg" if e.photo_file else None,
        "workFormat": work_format_of(e.work_mode),
        "isActive": e.is_active,
        "managerId": e.manager_id,
        "managerName": e.manager.full_name if e.manager else None,
    }


def _policy_payload(p: PolicyDocument) -> dict:
    return {
        "id": p.id,
        "number": p.number,
        "docType": p.doc_type,
        "section": p.section,
        "title": p.title,
        "description": p.description,
        "actionStatus": p.action_status,
        "approvalStatus": p.approval_status,
        "focusGroups": [g for g in p.focus_groups.split(";") if g],
        "responsible": p.responsible,
        "version": p.version,
        "updatedAt": p.updated_at.isoformat() if p.updated_at else None,
    }


def _duty_payload(d: Duty) -> dict:
    return {
        "id": d.id,
        "title": d.title,
        "department": d.department_name,
        "responsiblePosition": d.responsible_position,
        "status": d.status,
        "version": d.version,
        "description": d.description,
    }


@portal_bp.route("/announcements", methods=["GET"])
@login_required
def list_announcements():
    """Лента извещений.

    Порядок: сначала закреплённые, затем новые по дате публикации.
    Параметр limit — обратная совместимость (лента главной страницы).
    Если задана постраничная выдача (page/perPage), сортировка и
    отбор выполняются в базе, а ответ содержит общее число записей.
    Параметр unread=1 оставляет только непрочитанные текущим пользователем.
    """
    read_ids = _read_announcement_ids(current_user_id())
    query = Announcement.query
    if _unread_requested() and read_ids:
        query = query.filter(Announcement.id.notin_(read_ids))

    if request.args.get("page") or request.args.get("perPage"):
        order, _sort_key, _sort_dir = parse_sort(
            request.args, ANNOUNCEMENT_SORT, default_key="publishedAt",
            default_dir="desc")
        query = query.order_by(Announcement.is_pinned.desc(), *order,
                               Announcement.id.asc())
        page = parse_page(request.args.get("page"))
        per_page = parse_per_page(request.args.get("perPage"))
        items, meta = apply_page(query, page=page, per_page=per_page)
        return jsonify(items=[_announcement_payload(a, read_ids) for a in items], **meta)

    limit = min(int(request.args.get("limit", 20) or 20), 100)
    items = (query.order_by(Announcement.is_pinned.desc(),
                            Announcement.published_at.desc(),
                            Announcement.id.asc()).limit(limit).all())
    return jsonify(items=[_announcement_payload(a, read_ids) for a in items])


def _unread_requested() -> bool:
    """Запрошен ли отбор непрочитанных извещений (?unread=1)."""
    return (request.args.get("unread") or "").strip().lower() in ("1", "true")


def _read_announcement_ids(user_id) -> set[int]:
    """Идентификаторы извещений, отмеченных прочитанными пользователем."""
    if not user_id:
        return set()
    rows = (AnnouncementRead.query
            .with_entities(AnnouncementRead.announcement_id)
            .filter_by(user_id=user_id).all())
    return {aid for (aid,) in rows}


def _announcement_payload(a: Announcement, read_ids: set[int] | None = None) -> dict:
    return {
        "id": a.id,
        "title": a.title,
        "body": a.body,
        "isImportant": a.is_important,
        "isPinned": bool(a.is_pinned),
        "isRead": bool(read_ids and a.id in read_ids),
        "authorName": a.author_name,
        "publishedAt": a.published_at.isoformat(),
    }


@portal_bp.route("/announcements/<int:announcement_id>/read", methods=["POST"])
@login_required
def mark_announcement_read(announcement_id):
    """Отметить извещение прочитанным. Повторный вызов ничего не меняет."""
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        return jsonify(error="not_found", message="Извещение не найдено"), 404
    user_id = current_user_id()
    mark = AnnouncementRead.query.filter_by(user_id=user_id,
                                            announcement_id=announcement_id).first()
    if mark is None:
        db.session.add(AnnouncementRead(user_id=user_id, announcement_id=announcement_id))
        db.session.commit()
    return jsonify(ok=True)


@portal_bp.route("/announcements/read-all", methods=["POST"])
@login_required
def mark_all_announcements_read():
    """Отметить прочитанными все извещения текущего пользователя."""
    user_id = current_user_id()
    read_ids = _read_announcement_ids(user_id)
    marked = 0
    for a in Announcement.query.order_by(Announcement.id.asc()).all():
        if a.id in read_ids:
            continue
        db.session.add(AnnouncementRead(user_id=user_id, announcement_id=a.id))
        marked += 1
    if marked:
        db.session.commit()
    return jsonify(marked=marked)


@portal_bp.route("/announcements/unread-count", methods=["GET"])
@login_required
def announcements_unread_count():
    """Счётчик непрочитанных извещений текущего пользователя."""
    read_ids = _read_announcement_ids(current_user_id())
    total = Announcement.query.count()
    return jsonify(count=max(0, total - len(read_ids)))


@portal_bp.route("/announcements", methods=["POST"])
@require_capability("news.manage")
def create_announcement():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    body = (data.get("body") or "").strip()
    if not title:
        return jsonify(error="invalid_request", message="Заголовок обязателен"), 400
    a = Announcement(
        title=title[:200],
        body=body,
        is_important=bool(data.get("isImportant")),
        is_pinned=bool(data.get("isPinned")),
        author_name=data.get("authorName") or "Администрация",
    )
    db.session.add(a)
    db.session.commit()
    audit.log("news.created", "announcement", a.id, details={"title": a.title})
    _notify_announcement_published(a)
    return jsonify(id=a.id), 201


def _notify_announcement_published(a: Announcement) -> int:
    """Уведомить подписчиков о публикации извещения.

    В уведомлении — ссылка на раздел извещений портала. Параметр link
    в сигнатуре notify_all появляется вместе с поддержкой переходов;
    пока его нет — уведомление уходит без ссылки.
    """
    kwargs = {}
    if "link" in inspect.signature(notification_service.notify_all).parameters:
        kwargs["link"] = "/announcements"
    return notification_service.notify_all("news.published", a.title, a.body[:300],
                                           **kwargs)


@portal_bp.route("/announcements/<int:announcement_id>", methods=["PATCH"])
@require_capability("news.manage")
def update_announcement(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        return jsonify(error="not_found", message="Извещение не найдено"), 404
    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify(error="invalid_request", message="Заголовок не может быть пустым"), 400
        a.title = normalize_text(title)[:200]
    if "body" in data:
        a.body = normalize_text(data.get("body"))
    if "isImportant" in data:
        a.is_important = bool(data.get("isImportant"))
    if "isPinned" in data:
        a.is_pinned = bool(data.get("isPinned"))
    db.session.commit()
    audit.log("news.updated", "announcement", a.id)
    return "", 204


@portal_bp.route("/announcements/<int:announcement_id>", methods=["DELETE"])
@require_capability("news.manage")
def delete_announcement(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        return jsonify(error="not_found", message="Извещение не найдено"), 404
    audit.log("news.deleted", "announcement", a.id)
    # отметки о прочтении живут своей таблицей — чистим их вместе с извещением
    AnnouncementRead.query.filter_by(announcement_id=announcement_id).delete(
        synchronize_session=False)
    db.session.delete(a)
    db.session.commit()
    return "", 204


@portal_bp.route("/employees", methods=["GET"])
@login_required
def list_employees():
    q = normalize_like(request.args.get("q"))
    department = (request.args.get("department") or "").strip()
    departments = [d.strip() for d in (request.args.get("departments") or "").split(",") if d.strip()]
    department_id = (request.args.get("departmentId") or "").strip()
    department_ids = [d.strip() for d in (request.args.get("departmentIds") or "").split(",") if d.strip()]
    location = (request.args.get("location") or "").strip()
    work_format = (request.args.get("workFormat") or "").strip()
    manager_id = (request.args.get("managerId") or "").strip()
    include_inactive = (request.args.get("includeInactive") or "").strip() in ("1", "true")
    query = Employee.query
    # скрытые сотрудники видны только управляющим структурой
    if not (include_inactive and has_capability(current_user_id(), "org.manage")):
        query = query.filter_by(is_active=True)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Employee.full_name.ilike(like),
                                 Employee.email.ilike(like),
                                 Employee.phone.ilike(like)))
    # внешние соединения — нужны и для сортировки по справочникам
    query = query.outerjoin(Employee.position).outerjoin(Employee.department)
    # руководитель — тот же справочник employees, но с псевдонимом
    query = query.outerjoin(ManagerAlias, Employee.manager_id == ManagerAlias.id)
    if location:
        query = query.filter(Employee.location == location)
    if manager_id.isdigit():
        query = query.filter(Employee.manager_id == int(manager_id))
    # Отбор по подразделению: сначала идентификаторы, потом названия.
    # Название сопоставляется без учёта регистра, и одному названию могут
    # соответствовать несколько отделов (тёзки в разных ветках) — в выборку
    # попадают все они. Если заданы идентификаторы, названия игнорируются.
    wanted_ids = _int_values(department_id) + _int_values(department_ids)
    if wanted_ids:
        query = query.filter(Employee.department_id.in_(wanted_ids))
    else:
        names = ([department] if department else []) + departments
        if names:
            query = query.filter(Employee.department_id.in_(ids_by_names(names)))
    if work_format in ("office", "hybrid", "remote"):
        # «Офис…», «Гибрид…», «Удаленный формат…» — префиксы значений режима
        prefix = {"office": "Офис", "hybrid": "Гибрид", "remote": "Удален"}[work_format]
        query = query.filter(or_(Employee.work_mode.ilike(f"{prefix}%"),
                                 Employee.work_mode.ilike(f"{'Удалён' if work_format == 'remote' else prefix}%")))
    order, _sort_key, _sort_dir = parse_sort(request.args, EMPLOYEE_SORT, default_key="fullName")
    query = query.order_by(*order, Employee.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[_employee_payload(e) for e in items], **meta)


@portal_bp.route("/employees/directory", methods=["GET"])
@login_required
def employees_directory():
    """Компактный справочник сотрудников — весь состав без постраничной выдачи.

    Нужен там, где показывается не реестр, а полный список: главная страница
    (дни рождения, счётчик), привязка сотрудника к учётной записи.
    """
    query = (Employee.query
             .outerjoin(Employee.department)
             .outerjoin(Employee.position)
             .filter(Employee.is_active.is_(True))
             .order_by(Employee.full_name))
    items = [{
        "id": e.id,
        "fullName": e.full_name,
        "department": e.department.name if e.department else None,
        "departmentId": e.department_id,
        "position": e.position.name if e.position else None,
        "photoUrl": f"/api/photos/{e.id}.jpg" if e.photo_file else None,
        "birthDate": e.birth_date.isoformat() if e.birth_date else None,
        "managerId": e.manager_id,
        "managerName": e.manager.full_name if e.manager else None,
    } for e in query.all()]
    return jsonify(items=items, total=len(items))


@portal_bp.route("/search", methods=["GET"])
@login_required
def global_search():
    """Глобальный поиск топбара: сотрудники, положения, файлы библиотеки,
    обязанности, извещения, корреспонденция, календарь — группами по 5.
    Реестры и журнал видны всем аутентифицированным (как в своих разделах);
    фокус-группы ограничивают только файлы положений — файлы библиотеки
    дополнительно прогоняются через can_see_document.
    Файлы находятся и по тексту содержимого (индекс document_texts):
    в ответе группы files у таких записей есть matchedIn и snippet."""
    from app.models import CalendarEvent, DocumentFile, DocumentText
    from app.services.document_service import can_see_document

    q = normalize_like(request.args.get("q"))
    empty = jsonify(employees=[], policies=[], files=[], duties=[],
                    announcements=[], correspondence=[], events=[],
                    counterparties=[], software=[], infrastructure=[],
                    media=[], stands=[])
    if len(normalize_text(request.args.get("q"))) < 2:
        return empty
    like = f"%{q}%"

    employees = (Employee.query.filter_by(is_active=True)
                 .outerjoin(Department).outerjoin(Position)
                 .filter(or_(Employee.full_name.ilike(like),
                             Employee.email.ilike(like),
                             Employee.phone.ilike(like),
                             Department.name.ilike(like),
                             Position.name.ilike(like)))
                 .order_by(Employee.full_name).limit(5).all())

    policies = (PolicyDocument.query
                .filter(or_(PolicyDocument.title.ilike(like),
                            PolicyDocument.number.ilike(like),
                            PolicyDocument.section.ilike(like)))
                .order_by(PolicyDocument.title).limit(5).all())

    from flask import session

    from app.models import User
    uid = session.get("user_id")
    user = db.session.get(User, uid) if uid else None
    # Файлы библиотеки: по карточке (название, имя файла, категория) и по
    # тексту содержимого (индекс текста, release 1.6.1).
    needle = normalize_text(request.args.get("q")).lower()
    content_needle = normalize_like(request.args.get("q")).lower()
    candidates = list(DocumentFile.query
                      .filter(or_(DocumentFile.title.ilike(like),
                                  DocumentFile.file_name.ilike(like),
                                  DocumentFile.category.ilike(like)))
                      .order_by(DocumentFile.created_at.desc()).limit(30).all())
    if content_needle:
        by_content = (DocumentFile.query
                      .filter(DocumentFile.text.has(
                          DocumentText.text_norm.like(f"%{content_needle}%", escape="\\")))
                      .order_by(DocumentFile.created_at.desc()).limit(30).all())
        known = {d.id for d in candidates}
        candidates.extend(d for d in by_content if d.id not in known)
    # тексты содержимого кандидатов — одним запросом
    texts = {}
    if candidates:
        rows = (DocumentText.query
                .filter(DocumentText.file_id.in_([d.id for d in candidates]))
                .all())
        texts = {row.file_id: row for row in rows}
    files = []
    for d in candidates:
        if not can_see_document(user, d):
            continue
        matched = []
        if needle:
            if needle in (d.title or "").lower():
                matched.append("title")
            if needle in (d.file_name or "").lower():
                matched.append("fileName")
            if needle in (d.category or "").lower():
                matched.append("category")
        snippet = None
        record = texts.get(d.id)
        if record is not None and needle and needle in (record.text_norm or ""):
            matched.append("content")
            snippet = content_snippet(record.text_norm, needle)
        files.append({"id": d.id, "title": d.title, "fileName": d.file_name,
                      "mimeType": d.mime_type,
                      "contentUrl": f"/api/documents/{d.id}/content",
                      "matchedIn": matched, "snippet": snippet})
        if len(files) == 5:
            break

    duties = (Duty.query
              .filter(or_(Duty.title.ilike(like),
                          Duty.description.ilike(like),
                          Duty.responsible_position.ilike(like)))
              .order_by(Duty.title).limit(5).all())

    announcements = (Announcement.query
                     .filter(or_(Announcement.title.ilike(like),
                                 Announcement.body.ilike(like)))
                     .order_by(Announcement.published_at.desc()).limit(5).all())

    correspondence = (CorrespondenceRecord.query
                      .filter(or_(CorrespondenceRecord.correspondent.ilike(like),
                                  CorrespondenceRecord.subject.ilike(like),
                                  CorrespondenceRecord.reg_number.ilike(like)))
                      .order_by(CorrespondenceRecord.reg_date.desc()).limit(5).all())

    events = (CalendarEvent.query
              .filter(or_(CalendarEvent.title.ilike(like),
                          CalendarEvent.description.ilike(like)))
              .order_by(CalendarEvent.starts_on).limit(5).all())

    # --- Корпоративные реестры (v1.5.0) ---
    from app.models import (Counterparty, DemoStand, MediaMention, ServerNode,
                            SoftwareItem)
    from app.services.permission_service import user_has_capability

    counterparties = (Counterparty.query
                      .filter(or_(Counterparty.name.ilike(like),
                                  Counterparty.contact_person.ilike(like),
                                  Counterparty.phone.ilike(like),
                                  Counterparty.email.ilike(like)))
                      .order_by(Counterparty.name).limit(5).all())

    software = (SoftwareItem.query
                .filter(or_(SoftwareItem.name.ilike(like),
                            SoftwareItem.category.ilike(like),
                            SoftwareItem.technology.ilike(like)))
                .order_by(SoftwareItem.name).limit(5).all())

    # Инфраструктура содержит адреса серверов — только по полномочию infra.view.
    infrastructure = []
    if user_has_capability(user, "infra.view"):
        infrastructure = (ServerNode.query
                          .filter(or_(ServerNode.internal_ip.ilike(like),
                                      ServerNode.external_ip.ilike(like),
                                      ServerNode.purpose.ilike(like),
                                      ServerNode.platform.ilike(like),
                                      ServerNode.vms.ilike(like)))
                          .order_by(ServerNode.internal_ip).limit(5).all())

    media = (MediaMention.query
             .filter(or_(MediaMention.title.ilike(like),
                         MediaMention.source.ilike(like),
                         MediaMention.url.ilike(like),
                         MediaMention.comment.ilike(like)))
             .order_by(MediaMention.published_at.desc().nulls_last()).limit(5).all())

    stands = (DemoStand.query
              .filter(or_(DemoStand.product.ilike(like),
                          DemoStand.contact.ilike(like),
                          DemoStand.url.ilike(like)))
              .order_by(DemoStand.product).limit(5).all())

    return jsonify(
        employees=[{"id": e.id, "fullName": e.full_name,
                    "position": e.position.name if e.position else None,
                    "department": e.department.name if e.department else None,
                    "departmentId": e.department_id,
                    "photoUrl": f"/api/photos/{e.id}.jpg" if e.photo_file else None}
                   for e in employees],
        policies=[{"id": p.id, "title": p.title, "docType": p.doc_type,
                   "number": p.number, "actionStatus": p.action_status}
                  for p in policies],
        files=files,
        duties=[{"id": d.id, "title": d.title, "department": d.department_name}
                for d in duties],
        announcements=[{"id": a.id, "title": a.title,
                        "publishedAt": a.published_at.isoformat()}
                       for a in announcements],
        correspondence=[{"id": r.id, "direction": r.direction, "regNumber": r.reg_number,
                         "regDate": r.reg_date.isoformat(), "correspondent": r.correspondent,
                         "subject": r.subject}
                        for r in correspondence],
        events=[{"id": ev.id, "title": ev.title, "kind": ev.kind,
                 "startsOn": ev.starts_on.isoformat()}
                for ev in events],
        counterparties=[{"id": c.id, "name": c.name,
                         "contactPerson": c.contact_person, "phone": c.phone}
                        for c in counterparties],
        software=[{"id": s.id, "name": s.name, "category": s.category,
                   "status": s.status}
                  for s in software],
        infrastructure=[{"id": n.id, "internalIp": n.internal_ip,
                         "purpose": n.purpose, "platform": n.platform}
                        for n in infrastructure],
        media=[{"id": m.id, "title": m.title, "source": m.source, "url": m.url,
                "publishedAt": m.published_at.isoformat() if m.published_at else None}
               for m in media],
        stands=[{"id": s.id, "product": s.product, "status": s.status,
                 "url": s.url}
                for s in stands],
    )


@portal_bp.route("/employees/<int:employee_id>", methods=["GET"])
@login_required
def get_employee(employee_id):
    e = db.session.get(Employee, employee_id)
    if e is None:
        return jsonify(error="not_found", message="Сотрудник не найден"), 404
    payload = _employee_payload(e)
    # функциональные линии и замещения добавляются только в карточку:
    # в списке сотрудников они были бы лишними запросами на каждого
    payload.update(_employee_lines_payload(e))
    return jsonify(payload)


def _employee_lines_payload(e: Employee) -> dict:
    """Функциональные линии и замещения сотрудника (релиз 1.8.0, порция 2б).

    * ``functionalManagers`` — кому сотрудник функционально подчиняется;
    * ``functionalReports`` — сколько активных функциональных подчинённых;
    * ``actingFor`` — кого сотрудник замещает;
    * ``actingBy`` — кто замещает сотрудника.
    """
    now = dt.datetime.utcnow()

    functional_managers = []
    for line in ReportingLine.query.filter_by(employee_id=e.id).order_by(ReportingLine.id).all():
        manager = line.manager
        functional_managers.append({
            "id": manager.id if manager is not None else line.manager_id,
            "fullName": manager.full_name if manager is not None else "",
            "position": manager.position.name if manager is not None and manager.position else None,
            "startsAt": line.starts_at.isoformat() if line.starts_at else None,
            "endsAt": line.ends_at.isoformat() if line.ends_at else None,
            "comment": line.comment or "",
            "active": line_rules.is_period_active(line.starts_at, line.ends_at, now),
            "lineId": line.id,
        })

    # активные функциональные подчинённые считаются по сотрудникам, а не по
    # строкам: у сотрудника может быть несколько функциональных руководителей
    active_reports = {row[0] for row in db.session.query(
        ReportingLine.employee_id).filter(
        ReportingLine.manager_id == e.id,
        db.or_(ReportingLine.starts_at.is_(None), ReportingLine.starts_at <= now),
        db.or_(ReportingLine.ends_at.is_(None), ReportingLine.ends_at > now),
    ).all()}

    acting_for = []
    for assignment in ActingAssignment.query.filter_by(acting_employee_id=e.id) \
            .order_by(ActingAssignment.id).all():
        target = assignment.target
        acting_for.append({
            "id": assignment.id,
            "employeeId": assignment.for_employee_id,
            "fullName": target.full_name if target is not None else "",
            "position": target.position.name if target is not None and target.position else None,
            "startsAt": assignment.starts_at.isoformat() if assignment.starts_at else None,
            "endsAt": assignment.ends_at.isoformat() if assignment.ends_at else None,
            "comment": assignment.comment or "",
            "active": line_rules.is_period_active(assignment.starts_at, assignment.ends_at, now),
        })

    acting_by = []
    for assignment in ActingAssignment.query.filter_by(for_employee_id=e.id) \
            .order_by(ActingAssignment.id).all():
        acting = assignment.acting
        acting_by.append({
            "id": assignment.id,
            "employeeId": assignment.acting_employee_id,
            "fullName": acting.full_name if acting is not None else "",
            "position": acting.position.name if acting is not None and acting.position else None,
            "startsAt": assignment.starts_at.isoformat() if assignment.starts_at else None,
            "endsAt": assignment.ends_at.isoformat() if assignment.ends_at else None,
            "comment": assignment.comment or "",
            "active": line_rules.is_period_active(assignment.starts_at, assignment.ends_at, now),
        })

    return {
        "functionalManagers": functional_managers,
        "functionalReports": len(active_reports),
        "actingFor": acting_for,
        "actingBy": acting_by,
    }


# --- Управление сотрудниками (org.manage): создание, изменение, скрытие, удаление ---

def _resolve_position(name: str):
    name = name.strip()
    # lower() SQLite не умеет кириллицу — сравниваем на стороне Python
    position = next((p for p in Position.query.all()
                     if (p.name or "").lower() == name.lower()), None)
    if position is None:
        position = Position(name=name)
        db.session.add(position)
        db.session.flush()
    return position


def _manager_map() -> dict[int, int | None]:
    """Текущее подчинение: ``{сотрудник: руководитель}`` — для проверки циклов."""
    rows = db.session.query(Employee.id, Employee.manager_id).all()
    return {row[0]: row[1] for row in rows}


def _apply_employee_fields(e: Employee, data: dict):
    """Заполняет поля из payload.

    Возвращает ``None`` или пару ``(текст ошибки, код ответа)``: цикл
    подчинения и неоднозначное название отдела — это 409, остальное — 400.
    """
    if "fullName" in data:
        full_name = normalize_text(data.get("fullName"))
        if not full_name or len(full_name) > 160:
            return "ФИО: от 1 до 160 символов", 400
        e.full_name = full_name
    if "departmentId" in data:
        # отдел задаётся идентификатором — это основной способ указать отдел
        raw = data.get("departmentId")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            # явная пустота — сотрудник остаётся без отдела
            e.department_id = None
        else:
            try:
                department_id = int(raw)
            except (TypeError, ValueError):
                return "Подразделение: некорректный идентификатор", 400
            if db.session.get(Department, department_id) is None:
                return "Подразделение не найдено", 400
            e.department_id = department_id
    elif "department" in data:
        # название отдела — обратная совместимость: сопоставляется без учёта
        # регистра; однозначное название применяется, неоднозначное — ошибка
        dept_name = normalize_text(data.get("department"))
        e.department_id = None
        if dept_name:
            department_id, reason = resolve_by_name(dept_name)
            if reason == AMBIGUOUS:
                return ("Название подразделения неоднозначно: укажите departmentId"), 409
            if reason:
                return f"Подразделение «{dept_name}» не найдено", 400
            e.department_id = department_id
    if "position" in data:
        pos_name = normalize_text(data.get("position"))
        e.position_id = None
        if pos_name:
            if len(pos_name) > 160:
                return "Должность: не длиннее 160 символов", 400
            e.position_id = _resolve_position(pos_name).id
    for field, column, limit in (("email", "email", 160), ("phone", "phone", 48),
                                 ("phoneExt", "phone_ext", 16), ("telegram", "telegram", 64),
                                 ("workMode", "work_mode", 80), ("location", "location", 120)):
        if field in data:
            value = normalize_text(data.get(field))
            if len(value) > limit:
                return f"{field}: не длиннее {limit} символов", 400
            setattr(e, column, value or None)
    if "birthDate" in data:
        raw = (data.get("birthDate") or "").strip()
        if not raw:
            e.birth_date = None
        else:
            try:
                e.birth_date = dt.date.fromisoformat(raw[:10])
            except ValueError:
                return "Дата рождения: ГГГГ-ММ-ДД", 400
    if "isActive" in data:
        e.is_active = bool(data.get("isActive"))
    if "managerId" in data:
        raw = data.get("managerId")
        if raw in (None, "", 0):
            e.manager_id = None
        else:
            try:
                manager_id = int(raw)
            except (TypeError, ValueError):
                return "Руководитель: некорректный идентификатор", 400
            if manager_id == e.id:
                return "Сотрудник не может быть руководителем самого себя", 400
            if db.session.get(Employee, manager_id) is None:
                return "Руководитель не найден", 400
            # руководитель не может оказаться в цепочке подчинения самого
            # сотрудника — иначе подчинение замкнётся
            if rules.has_reporting_cycle(e.id, manager_id, _manager_map()):
                return ("Нельзя назначить руководителем сотрудника, который "
                        "подчиняется самому сотруднику"), 409
            e.manager_id = manager_id
    return None


def _employee_snapshot(e: Employee) -> dict:
    """Значения полей сотрудника — для журнала аудита."""
    return {
        "fullName": e.full_name,
        "departmentId": e.department_id,
        "positionId": e.position_id,
        "managerId": e.manager_id,
        "email": e.email,
        "phone": e.phone,
        "phoneExt": e.phone_ext,
        "telegram": e.telegram,
        "workMode": e.work_mode,
        "location": e.location,
        "birthDate": e.birth_date.isoformat() if e.birth_date else None,
        "isActive": bool(e.is_active),
    }


def _employee_changes(before: dict, after: dict) -> dict:
    """Что именно изменилось: ``{поле: {from: было, to: стало}}``."""
    return {key: {"from": before.get(key), "to": after.get(key)}
            for key in before if before.get(key) != after.get(key)}


@portal_bp.route("/employees", methods=["POST"])
@require_capability("org.manage")
def create_employee():
    data = request.get_json(silent=True) or {}
    if not (data.get("fullName") or "").strip():
        return jsonify(error="invalid_request", message="ФИО обязательно"), 400
    e = Employee(full_name=normalize_text(data["fullName"])[:160])
    error = _apply_employee_fields(e, data)
    if error:
        return jsonify(error="invalid_request", message=error[0]), error[1]
    db.session.add(e)
    bump_structure_version()
    db.session.commit()
    audit.log("employee.created", "employee", e.id, details=_employee_snapshot(e))
    return jsonify(_employee_payload(e)), 201


@portal_bp.route("/employees/<int:employee_id>", methods=["PATCH"])
@require_capability("org.manage")
def update_employee(employee_id):
    e = db.session.get(Employee, employee_id)
    if e is None:
        return jsonify(error="not_found", message="Сотрудник не найден"), 404
    data = request.get_json(silent=True) or {}
    before = _employee_snapshot(e)
    error = _apply_employee_fields(e, data)
    if error:
        return jsonify(error="invalid_request", message=error[0]), error[1]
    after = _employee_snapshot(e)
    bump_structure_version()
    db.session.commit()
    changes = _employee_changes(before, after)
    audit.log("employee.updated", "employee", e.id, details=changes)
    if "managerId" in changes:
        audit.log("employee.manager_changed", "employee", e.id,
                  details={"oldManagerId": before.get("managerId"),
                           "newManagerId": after.get("managerId")})
    return jsonify(_employee_payload(e))


@portal_bp.route("/employees/<int:employee_id>/photo", methods=["POST"])
@require_capability("org.manage")
def upload_employee_photo(employee_id):
    import uuid

    from werkzeug.utils import secure_filename

    e = db.session.get(Employee, employee_id)
    if e is None:
        return jsonify(error="not_found", message="Сотрудник не найден"), 404
    file = request.files.get("photo")
    if file is None or not file.filename:
        return jsonify(error="invalid_request", message="Файл фото не передан"), 400
    if not file.mimetype.startswith("image/"):
        return jsonify(error="invalid_request", message="Только изображения"), 400
    photos_dir = current_app.config["PHOTOS_DIR"]
    os.makedirs(photos_dir, exist_ok=True)
    ext = ".jpg"
    if file.mimetype == "image/png":
        ext = ".png"
    name = f"emp_{employee_id}_{uuid.uuid4().hex[:8]}{ext}"
    file.save(os.path.join(photos_dir, secure_filename(name)))
    if e.photo_file:
        old = os.path.join(photos_dir, e.photo_file)
        if os.path.isfile(old):
            os.remove(old)
    e.photo_file = name
    # снимок структуры отдаёт ссылку на фото — без роста версии он останется
    # со старым значением до следующего изменения структуры
    bump_structure_version()
    db.session.commit()
    audit.log("employee.photo", "employee", e.id, details={"fileName": name})
    return jsonify(photoUrl=f"/api/photos/{e.id}.jpg"), 201


@portal_bp.route("/employees/<int:employee_id>", methods=["DELETE"])
@require_capability("org.manage")
def delete_employee(employee_id):
    e = db.session.get(Employee, employee_id)
    if e is None:
        return jsonify(error="not_found", message="Сотрудник не найден"), 404
    if e.user:
        return jsonify(error="invalid_request",
                       message="К сотруднику привязана учётная запись — сначала отвяжите её"), 409
    if e.photo_file:
        old = os.path.join(current_app.config["PHOTOS_DIR"], e.photo_file)
        if os.path.isfile(old):
            os.remove(old)
    details = _employee_snapshot(e)
    db.session.delete(e)
    bump_structure_version()
    db.session.commit()
    audit.log("employee.deleted", "employee", employee_id, details=details)
    return "", 204


def _csv_response(rows, headers, file_name):
    """CSV для Excel (RU): разделитель ';' + BOM."""
    import csv
    import io

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    data = "\ufeff" + buf.getvalue()
    return current_app.response_class(data, mimetype="text/csv; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename={file_name}",
    })


@portal_bp.route("/employees/export", methods=["GET"])
@login_required
def export_employees():
    rows = [
        [e.full_name, e.department.name if e.department else "",
         e.position.name if e.position else "", e.email or "", e.phone or "",
         e.phone_ext or "", e.telegram or "", e.work_mode or "", e.location or ""]
        for e in Employee.query.filter_by(is_active=True)
        .order_by(Employee.full_name).all()
    ]
    return _csv_response(rows, ["ФИО", "Подразделение", "Должность", "Email",
                                "Телефон", "Вн. номер", "Telegram", "Режим", "Город"],
                          "employees.csv")


@portal_bp.route("/photos/<int:employee_id>.jpg", methods=["GET"])
@login_required
def employee_photo(employee_id):
    """Фото сотрудника (ПДн) — только аутентифицированным пользователям портала."""
    e = db.session.get(Employee, employee_id)
    if e is None or not e.photo_file:
        return jsonify(error="not_found", message="Фото не найдено"), 404
    photos_dir = current_app.config["PHOTOS_DIR"]
    if not os.path.isfile(os.path.join(photos_dir, e.photo_file)):
        return jsonify(error="not_found", message="Файл фото отсутствует"), 404
    resp = send_from_directory(photos_dir, e.photo_file, mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


@portal_bp.route("/policies", methods=["GET"])
@login_required
def list_policies():
    query = PolicyDocument.query
    action = (request.args.get("actionStatus") or "").strip()
    doc_type = (request.args.get("docType") or "").strip()
    q = (request.args.get("q") or "").strip()
    if action:
        query = query.filter_by(action_status=action)
    if doc_type:
        query = query.filter_by(doc_type=doc_type)
    if q:
        query = query.filter(PolicyDocument.title.ilike(f"%{q}%"))
    order, _sort_key, _sort_dir = parse_sort(request.args, POLICY_SORT, default_key="title")
    query = query.order_by(*order, PolicyDocument.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[_policy_payload(p) for p in items], **meta)


@portal_bp.route("/policies/facets", methods=["GET"])
@login_required
def policy_facets():
    """Счётчики реестра положений: сколько записей по статусу и типу.

    Нужны панели быстрых фильтров (QuickFiltersBar) — количество по каждому
    значению, иначе фильтр показывает пустые кнопки.
    """
    statuses = {}
    for (value,) in db.session.query(PolicyDocument.action_status).group_by(
            PolicyDocument.action_status).all():
        statuses[value] = db.session.query(PolicyDocument).filter(
            PolicyDocument.action_status == value).count()
    types = {}
    for (value,) in db.session.query(PolicyDocument.doc_type).group_by(
            PolicyDocument.doc_type).all():
        types[value] = db.session.query(PolicyDocument).filter(
            PolicyDocument.doc_type == value).count()
    return jsonify(
        actionStatus=[{"value": k, "count": v} for k, v in
                      sorted(statuses.items(), key=lambda kv: -kv[1])],
        docType=[{"value": k, "count": v} for k, v in
                 sorted(types.items(), key=lambda kv: -kv[1])],
    )


@portal_bp.route("/policies/<int:policy_id>", methods=["GET"])
@login_required
def get_policy(policy_id):
    p = db.session.get(PolicyDocument, policy_id)
    if p is None:
        return jsonify(error="not_found", message="Положение не найдено"), 404
    return jsonify(_policy_payload(p))


@portal_bp.route("/duties", methods=["GET"])
@login_required
def list_duties():
    query = Duty.query
    department = (request.args.get("department") or "").strip()
    department_id = (request.args.get("departmentId") or "").strip()
    q = (request.args.get("q") or "").strip()
    if department_id:
        # отдел задаётся идентификатором; у обязанности отдел хранится
        # свободным текстом, поэтому сверяется название подразделения
        department_row = (db.session.get(Department, int(department_id))
                          if department_id.isdigit() else None)
        if department_row is None:
            # подразделения нет — обязанностей по нему тоже нет
            query = query.filter(false())
        else:
            query = query.filter(Duty.department_name == department_row.name)
    elif department:
        query = query.filter_by(department_name=department)
    if q:
        query = query.filter(Duty.title.ilike(f"%{q}%"))
    order, _sort_key, _sort_dir = parse_sort(request.args, DUTY_SORT, default_key="title")
    query = query.order_by(*order, Duty.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    return jsonify(items=[_duty_payload(d) for d in items], **meta)


# --- Реестр обязанностей: CRUD (documents.manage) ---

DUTY_STATUSES = ("ДЕЙСТВУЕТ", "НЕ ДЕЙСТВУЕТ", "УТВЕРЖДЕН", "НА УТВЕРЖДЕНИИ",
                 "ГОТОВИТСЯ", "ТРЕБУЕТ ОБНОВЛЕНИЯ")


def _duty_values(data: dict) -> dict:
    """Значения полей обязанности из тела запроса.

    Возвращаются только те поля, которые действительно присутствуют в
    запросе: при правке незаданные поля сохраняются, а не затираются.
    """
    if "title" in data:
        title = normalize_text(data.get("title"))
        if not title:
            return {}
    values: dict = {}
    if "title" in data:
        values["title"] = title[:250]
    if "department" in data:
        values["department_name"] = normalize_text(data.get("department"))[:160] or None
    if "responsiblePosition" in data:
        values["responsible_position"] = normalize_text(data.get("responsiblePosition"))[:160] or None
    if "status" in data:
        status = normalize_text(data.get("status")) or "ДЕЙСТВУЕТ"
        values["status"] = status if status in DUTY_STATUSES else "ДЕЙСТВУЕТ"
    if "version" in data:
        values["version"] = normalize_text(data.get("version"))[:16] or None
    if "description" in data:
        values["description"] = (data.get("description") or "").strip()
    return values


@portal_bp.route("/duties", methods=["POST"])
@require_capability("documents.manage")
def create_duty():
    data = request.get_json(silent=True) or {}
    values = _duty_values(data)
    if not values.get("title"):
        return jsonify(error="invalid_request", message="Укажите название обязанности"), 400
    d = Duty(**values)
    db.session.add(d)
    db.session.commit()
    audit.log("duties.created", "duty", d.id, details={"title": d.title})
    return jsonify(_duty_payload(d)), 201


@portal_bp.route("/duties/<int:duty_id>", methods=["PATCH"])
@require_capability("documents.manage")
def update_duty(duty_id):
    d = db.session.get(Duty, duty_id)
    if d is None:
        return jsonify(error="not_found", message="Обязанность не найдена"), 404
    data = request.get_json(silent=True) or {}
    values = _duty_values(data)
    if "title" in data and not values.get("title"):
        return jsonify(error="invalid_request", message="Название не может быть пустым"), 400
    for key, value in values.items():
        setattr(d, key, value)
    db.session.commit()
    audit.log("duties.updated", "duty", d.id, details={"fields": sorted(values.keys())})
    return jsonify(_duty_payload(d))


@portal_bp.route("/duties/<int:duty_id>", methods=["DELETE"])
@require_capability("documents.manage")
def delete_duty(duty_id):
    d = db.session.get(Duty, duty_id)
    if d is None:
        return jsonify(error="not_found", message="Обязанность не найдена"), 404
    audit.log("duties.deleted", "duty", d.id, details={"title": d.title})
    db.session.delete(d)
    db.session.commit()
    return "", 204



# --- Реестр положений: CRUD (documents.manage) ---

POLICY_STATUSES_ACTION = ("ДЕЙСТВУЕТ", "НЕ ДЕЙСТВУЕТ")
POLICY_STATUSES_APPROVAL = ("УТВЕРЖДЕН", "НА УТВЕРЖДЕНИИ", "ГОТОВИТСЯ")


@portal_bp.route("/policies", methods=["POST"])
@require_capability("documents.manage")
def create_policy():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify(error="invalid_request", message="Укажите название"), 400
    doc_type = (data.get("docType") or "Положение").strip()
    action = data.get("actionStatus") if data.get("actionStatus") in POLICY_STATUSES_ACTION else "НЕ ДЕЙСТВУЕТ"
    approval = data.get("approvalStatus") if data.get("approvalStatus") in POLICY_STATUSES_APPROVAL else "ГОТОВИТСЯ"
    groups = [g.strip() for g in (data.get("focusGroups") or []) if g.strip()]
    p = PolicyDocument(
        number=(data.get("number") or "").strip()[:32] or None,
        doc_type=doc_type[:48],
        section=(data.get("section") or "").strip() or None,
        title=title[:250],
        description=(data.get("description") or "").strip(),
        action_status=action,
        approval_status=approval,
        focus_groups=";".join(groups),
        responsible=(data.get("responsible") or "").strip() or None,
        version=(data.get("version") or "").strip()[:16] or None,
    )
    db.session.add(p)
    db.session.commit()
    audit.log("policies.created", "policy", p.id, details={"title": p.title})
    return jsonify(_policy_payload(p)), 201


@portal_bp.route("/policies/<int:policy_id>", methods=["PATCH"])
@require_capability("documents.manage")
def update_policy(policy_id):
    p = db.session.get(PolicyDocument, policy_id)
    if p is None:
        return jsonify(error="not_found", message="Положение не найдено"), 404
    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify(error="invalid_request", message="Название не может быть пустым"), 400
        p.title = normalize_text(title)[:250]
    for field, column in (("number", "number"), ("section", "section"),
                          ("description", "description"), ("responsible", "responsible"),
                          ("version", "version"), ("docType", "doc_type")):
        if field in data:
            value = normalize_text(data.get(field))
            setattr(p, column, value or None if field != "description" else value)
    if "actionStatus" in data and data["actionStatus"] in POLICY_STATUSES_ACTION:
        p.action_status = data["actionStatus"]
    if "approvalStatus" in data and data["approvalStatus"] in POLICY_STATUSES_APPROVAL:
        p.approval_status = data["approvalStatus"]
    if "focusGroups" in data:
        groups = [g.strip() for g in (data.get("focusGroups") or []) if g.strip()]
        p.focus_groups = ";".join(groups)
    db.session.commit()
    audit.log("policies.updated", "policy", p.id, details={"fields": sorted(data.keys())})
    return jsonify(_policy_payload(p))


@portal_bp.route("/policies/<int:policy_id>", methods=["DELETE"])
@require_capability("documents.manage")
def delete_policy(policy_id):
    p = db.session.get(PolicyDocument, policy_id)
    if p is None:
        return jsonify(error="not_found", message="Положение не найдено"), 404
    from app.models import DocumentFile

    for f in DocumentFile.query.filter_by(policy_id=policy_id).all():
        f.policy_id = None  # файлы остаются в библиотеке без привязки
    audit.log("policies.deleted", "policy", p.id, details={"title": p.title})
    db.session.delete(p)
    db.session.commit()
    return "", 204


def work_format_of(work_mode: str | None) -> str:
    """Формат работы из строки режима: «Офис, 9–18» → office, «Гибрид…» → hybrid,
    «Удаленный формат…» → remote; пусто/неизвестно → unknown."""
    mode = (work_mode or "").strip().lower().replace("ё", "е")
    if mode.startswith("офис"):
        return "office"
    if mode.startswith("гибрид"):
        return "hybrid"
    if mode.startswith("удален"):
        return "remote"
    return "unknown"


@portal_bp.route("/structure", methods=["GET"])
@login_required
def company_structure():
    """Дерево структуры компании: службы и отделы с прямыми и суммарными
    счётчиками сотрудников, список людей и вычисленные руководители.

    Ответ собирается из снимка структуры (``app.org.snapshot``): снимок
    пересобирается только когда изменилась версия структуры, поэтому
    страница не делает десятки запросов на каждое открытие.

    Руководитель отдела берётся из назначений (``department_leads``):
    основной (``is_primary``) показывается в поле ``lead`` как раньше, все
    назначения — в поле ``leads``.

    Люди (порция 4) нужны представлениям «Оргсхема» и «Люди» и поиску по
    структуре: у каждого сотрудника отдаётся подразделение, руководитель по
    правилам структуры и действующие функциональные линии. Видимость линий —
    та же, что у ``/api/reporting-lines``: управляющий структурой видит все,
    остальные — только свои.
    """
    snapshot = get_structure_snapshot()
    positions_count = Position.query.count()
    # предел глубины берём из настроек на каждый запрос: он не входит в
    # отпечаток структуры, а администратор может поменять его в любой момент
    from app.settings.routes import get_setting

    try:
        max_depth = int(get_setting("org_max_depth", "10") or 10)
    except (TypeError, ValueError):
        max_depth = 10
    return jsonify(items=snapshot["items"], positions=positions_count,
                   people=_visible_people(snapshot.get("people") or []),
                   version=snapshot.get("version"),
                   fingerprint=snapshot.get("fingerprint"),
                   depth=snapshot.get("depth"),
                   maxDepth=max_depth)


def _visible_people(people: list[dict]) -> list[dict]:
    """Люди снимка с учётом видимости функциональных линий.

    Управляющий структурой (``org.manage``) видит все линии. Остальные видят
    только те, где участвует их собственный сотрудник: иначе через структуру
    можно было бы узнать о линиях, которые ``/api/reporting-lines`` этому
    пользователю не показывает. Скрытые линии отдаются пустым списком, а
    счётчик функциональных подчинённых — нулём.
    """
    if has_capability(current_user_id(), "org.manage"):
        return people
    own = _current_employee_id()
    if not own:
        return [{**person, "functionalManagerIds": [], "functionalReports": 0}
                for person in people]
    visible = []
    for person in people:
        lines = person.get("functionalManagerIds") or []
        if not lines and not person.get("functionalReports"):
            visible.append(person)
        elif person.get("id") == own:
            visible.append(person)
        elif own in lines:
            # пользователь — функциональный руководитель этого сотрудника
            visible.append(person)
        else:
            visible.append({**person, "functionalManagerIds": [], "functionalReports": 0})
    return visible


@portal_bp.route("/structure/export", methods=["GET"])
@login_required
def export_structure():
    """Выгрузка подразделений в CSV (представление «Таблица»).

    Строки идут в порядке дерева, как на экране. Параметры ``kind`` (тип
    уровня) и ``q`` (подстрока по пути, руководителю и типу) повторяют
    фильтры таблицы, чтобы файл совпадал с тем, что видит пользователь.
    """
    rows = flat_departments(get_structure_snapshot())
    kind = (request.args.get("kind") or "").strip()
    if kind:
        rows = [row for row in rows if row["kind"] == kind]
    needle = normalize_text(request.args.get("q") or "").lower()
    if needle:
        rows = [row for row in rows
                if any(needle in normalize_text(str(row[field] or "")).lower()
                       for field in ("path", "leadName", "kind"))]
    table = [
        [row["path"], row["name"], row["kind"], row["level"],
         row["leadName"], row["leadPosition"], row["directCount"],
         row["totalCount"], row["childCount"], row["branchUnitCount"],
         row["directReports"], row["staffWithoutLead"]]
        for row in rows
    ]
    return _csv_response(table, [
        "Путь", "Название", "Тип", "Уровень", "Руководитель",
        "Должность руководителя", "Сотрудников в отделе", "Всего в ветке",
        "Вложенных подразделений", "Подразделений в ветке",
        "Прямых подчинённых у руководителя", "Сотрудников без руководителя",
    ], "structure.csv")


@portal_bp.route("/directories", methods=["GET"])
@login_required
def directories():
    departments = Department.query.order_by(Department.name).all()
    positions = Position.query.order_by(Position.name).all()
    # отделы по идентификатору — из них строится путь от корня
    by_id = {d.id: d for d in departments}
    # Фасеты каталога сотрудников: города и форматы работы с счётчиками
    locations = [loc for (loc,) in (db.session.query(Employee.location)
                                    .filter(Employee.is_active.is_(True),
                                            Employee.location.isnot(None),
                                            Employee.location != "")
                                    .distinct().order_by(Employee.location).all())]
    fmt_counts: dict[str, int] = {}
    for (mode,) in (Employee.query.filter_by(is_active=True)
                    .with_entities(Employee.work_mode).all()):
        fmt = work_format_of(mode)
        fmt_counts[fmt] = fmt_counts.get(fmt, 0) + 1
    work_formats = [
        {"value": value, "label": label, "count": fmt_counts.get(value, 0)}
        for value, label in (("office", "Офис"), ("hybrid", "Гибрид"),
                             ("remote", "Удалённо"), ("unknown", "Не указан"))
        if fmt_counts.get(value, 0)
    ]
    return jsonify(
        departments=[{"id": d.id, "name": d.name, "description": d.description,
                      "parentId": d.parent_id,
                      # полный путь от корня: «Служба персонала / Отдел кадров»
                      "path": rules.department_path(d.id, by_id)}
                     for d in departments],
        positions=[{"id": p.id, "name": p.name} for p in positions],
        locations=locations,
        workFormats=work_formats,
    )


# --- Структура компании: CRUD отделов и должностей (org.manage) ---

def _org_max_depth() -> int:
    """Предельная глубина дерева отделов (настройка org_max_depth)."""
    raw = get_setting("org_max_depth", str(rules.DEFAULT_MAX_DEPTH))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return rules.DEFAULT_MAX_DEPTH
    return max(rules.MIN_MAX_DEPTH, min(rules.MAX_MAX_DEPTH, value))


def _department_maps() -> tuple[dict, dict]:
    """Справочники отделов для правил: ``{отдел: отдел}`` и ``{отдел: родитель}``."""
    departments = Department.query.all()
    by_id = {d.id: d for d in departments}
    parents = {d.id: d.parent_id for d in departments}
    return by_id, parents


def _department_kind(data, current: str | None = None) -> tuple[str | None, str | None]:
    """Проверка типа отдела: строка до 32 символов."""
    if "kind" not in data:
        return current, None
    value = data.get("kind")
    if value is None:
        return "department", None
    if not isinstance(value, str):
        return None, "Тип отдела: строка"
    value = value.strip()
    if len(value) > rules.DEPARTMENT_KIND_MAX:
        return None, f"Тип отдела: не длиннее {rules.DEPARTMENT_KIND_MAX} символов"
    return value or "department", None


def _department_sort_order(data, current: int | None = None) -> tuple[int | None, str | None]:
    """Проверка порядка сортировки отдела: целое число."""
    if "sortOrder" not in data:
        return current, None
    value = data.get("sortOrder")
    if value is None:
        return 100, None
    try:
        return int(value), None
    except (TypeError, ValueError):
        return None, "Порядок сортировки: целое число"


def _department_reports_to_none(data, current: bool = False) -> tuple[bool | None, str | None]:
    """Проверка признака «никому не подчиняется»."""
    if "reportsToNone" not in data:
        return current, None
    value = data.get("reportsToNone")
    if value is None:
        return False, None
    if not isinstance(value, bool):
        return None, "Признак «никому не подчиняется»: true или false"
    return value, None


@portal_bp.route("/departments", methods=["POST"])
@require_capability("org.manage")
def create_department():

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify(error="invalid_request", message="Название отдела обязательно"), 400
    kind, kind_error = _department_kind(data, "department")
    if kind_error:
        return jsonify(error="invalid_request", message=kind_error), 400
    sort_order, sort_error = _department_sort_order(data, 100)
    if sort_error:
        return jsonify(error="invalid_request", message=sort_error), 400
    reports_to_none, reports_error = _department_reports_to_none(data, False)
    if reports_error:
        return jsonify(error="invalid_request", message=reports_error), 400

    parent_id = data.get("parentId")
    if parent_id is not None:
        try:
            parent_id = int(parent_id)
        except (TypeError, ValueError):
            return jsonify(error="invalid_request", message="Родительский отдел не найден"), 400
        parent = db.session.get(Department, parent_id)
        if parent is None:
            return jsonify(error="invalid_request", message="Родительский отдел не найден"), 400

    # название уникально среди соседей — внутри родителя, без учёта регистра
    if has_sibling_name(name, parent_id):
        return jsonify(error="invalid_request",
                       message="В этом подразделении уже есть отдел с таким названием"), 409

    _by_id, parents = _department_maps()
    depth = rules.max_depth_after_insert(parent_id, parents)
    limit = _org_max_depth()
    if depth > limit:
        return jsonify(error="invalid_request",
                       message=f"Глубина структуры превысит предел {limit}: "
                               f"новый отдел окажется на уровне {depth}"), 409

    d = Department(name=name[:rules.DEPARTMENT_NAME_MAX],
                   description=(data.get("description") or "").strip(),
                   parent_id=parent_id, kind=kind, sort_order=sort_order,
                   reports_to_none=reports_to_none)
    db.session.add(d)
    try:
        db.session.flush()
        if rules.has_department_cycle(d.id, parent_id, _by_id):
            db.session.rollback()
            return jsonify(error="invalid_request",
                           message="Отдел не может быть вложен в себя или свой отдел"), 409
        bump_structure_version()
        db.session.commit()
    except IntegrityError:
        # гонка: одноимённый сосед появился между проверкой и записью —
        # индекс базы ловит её, отвечаем так же, как на проверке
        db.session.rollback()
        return jsonify(error="invalid_request",
                       message="В этом подразделении уже есть отдел с таким названием"), 409
    audit.log("department.created", "department", d.id,
              details={"name": d.name, "kind": d.kind, "sortOrder": d.sort_order,
                       "reportsToNone": bool(d.reports_to_none),
                       "parentId": d.parent_id})
    return jsonify(id=d.id, name=d.name), 201


@portal_bp.route("/departments/<int:dept_id>", methods=["PATCH"])
@require_capability("org.manage")
def update_department(dept_id):

    d = db.session.get(Department, dept_id)
    if d is None:
        return jsonify(error="not_found", message="Отдел не найден"), 404
    data = request.get_json(silent=True) or {}
    before = {"name": d.name, "description": d.description or "", "parentId": d.parent_id,
              "kind": d.kind, "sortOrder": d.sort_order,
              "reportsToNone": bool(d.reports_to_none)}
    # Значения сначала вычисляются и проверяются, и только потом
    # присваиваются объекту: иначе автосброс SQLAlchemy на проверке
    # уникальности названия упрётся в индекс базы раньше, чем сработает
    # сама проверка, и клиент получит 500 вместо понятного 409.
    new_name = d.name
    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify(error="invalid_request", message="Название не может быть пустым"), 400
        new_name = normalize_text(name)[:rules.DEPARTMENT_NAME_MAX]
    new_description = d.description
    if "description" in data:
        new_description = normalize_text(data.get("description"))
    kind, kind_error = _department_kind(data, d.kind)
    if kind_error:
        return jsonify(error="invalid_request", message=kind_error), 400
    sort_order, sort_error = _department_sort_order(data, d.sort_order)
    if sort_error:
        return jsonify(error="invalid_request", message=sort_error), 400
    reports_to_none, reports_error = _department_reports_to_none(data, bool(d.reports_to_none))
    if reports_error:
        return jsonify(error="invalid_request", message=reports_error), 400

    new_parent_id = d.parent_id
    if "parentId" in data:
        raw = data.get("parentId")
        if raw in (None, "", 0):
            new_parent_id = None
        else:
            try:
                new_parent_id = int(raw)
            except (TypeError, ValueError):
                return jsonify(error="invalid_request",
                               message="Родительский отдел не найден"), 400
            candidate = db.session.get(Department, new_parent_id)
            if candidate is None:
                return jsonify(error="invalid_request",
                               message="Родительский отдел не найден"), 400

    by_id, parents = _department_maps()
    if rules.has_department_cycle(d.id, new_parent_id, by_id):
        return jsonify(error="invalid_request",
                       message="Отдел не может быть вложен в себя или свой отдел"), 409
    # название уникально среди соседей: и при переименовании, и при переносе
    if has_sibling_name(new_name, new_parent_id, exclude_id=d.id):
        return jsonify(error="invalid_request",
                       message="В этом подразделении уже есть отдел с таким названием"), 409
    depth = rules.max_depth_after_move(d.id, new_parent_id, parents)
    limit = _org_max_depth()
    if depth is not None and depth > limit:
        return jsonify(error="invalid_request",
                       message=f"Глубина структуры превысит предел {limit}: "
                               f"после переноса она станет {depth}"), 409
    d.name = new_name
    d.description = new_description
    d.kind = kind
    d.sort_order = sort_order
    d.reports_to_none = reports_to_none
    d.parent_id = new_parent_id
    bump_structure_version()
    try:
        db.session.commit()
    except IntegrityError:
        # гонка: одноимённый сосед появился между проверкой и записью —
        # индекс базы ловит её, отвечаем так же, как на проверке
        db.session.rollback()
        return jsonify(error="invalid_request",
                       message="В этом подразделении уже есть отдел с таким названием"), 409
    after = {"name": d.name, "description": d.description or "", "parentId": d.parent_id,
             "kind": d.kind, "sortOrder": d.sort_order,
             "reportsToNone": bool(d.reports_to_none)}
    audit.log("department.updated", "department", d.id,
              details={"before": before, "after": after,
                       "changed": [key for key in before if before[key] != after[key]]})
    return "", 204


@portal_bp.route("/departments/<int:dept_id>", methods=["DELETE"])
@require_capability("org.manage")
def delete_department(dept_id):

    d = db.session.get(Department, dept_id)
    if d is None:
        return jsonify(error="not_found", message="Отдел не найден"), 404
    if d.employees:
        return jsonify(error="invalid_request",
                       message=f"В отделе {len(d.employees)} сотрудников — сначала перенесите их"), 400
    details = {"name": d.name, "kind": d.kind, "sortOrder": d.sort_order,
               "reportsToNone": bool(d.reports_to_none), "parentId": d.parent_id}
    db.session.delete(d)
    bump_structure_version()
    db.session.commit()
    audit.log("department.deleted", "department", dept_id, details=details)
    return "", 204


# --- Руководители отделов (релиз 1.8.0) ---

@portal_bp.route("/departments/<int:dept_id>/leads", methods=["GET"])
@require_capability("org.manage")
def list_department_leads(dept_id):
    """Назначения руководителей отдела."""
    d = db.session.get(Department, dept_id)
    if d is None:
        return jsonify(error="not_found", message="Отдел не найден"), 404
    items = []
    for assignment in DepartmentLead.query.filter_by(department_id=d.id).all():
        employee = db.session.get(Employee, assignment.employee_id)
        items.append({
            "id": assignment.id,
            "employeeId": assignment.employee_id,
            "fullName": employee.full_name if employee else "",
            "position": employee.position.name if employee and employee.position else None,
            "isPrimary": bool(assignment.is_primary),
            "createdAt": assignment.created_at.isoformat() if assignment.created_at else None,
        })
    items.sort(key=lambda item: (not item["isPrimary"], item["fullName"], item["id"]))
    return jsonify(items=items)


@portal_bp.route("/departments/<int:dept_id>/leads", methods=["POST"])
@require_capability("org.manage")
def assign_department_lead(dept_id):
    """Назначить руководителя отдела.

    Руководитель может работать в другом отделе — так уже есть в данных.
    Основной руководитель у отдела один: новый основной снимает признак
    с остальных назначений.
    """
    d = db.session.get(Department, dept_id)
    if d is None:
        return jsonify(error="not_found", message="Отдел не найден"), 404
    data = request.get_json(silent=True) or {}
    raw = data.get("employeeId")
    try:
        employee_id = int(raw)
    except (TypeError, ValueError):
        return jsonify(error="invalid_request", message="Сотрудник не указан"), 400
    employee = db.session.get(Employee, employee_id)
    if employee is None:
        return jsonify(error="not_found", message="Сотрудник не найден"), 404
    is_primary = bool(data.get("isPrimary"))

    existing = DepartmentLead.query.filter_by(department_id=d.id,
                                              employee_id=employee_id).first()
    if existing is not None:
        return jsonify(error="invalid_request",
                       message="Этот сотрудник уже назначен руководителем отдела"), 409
    if is_primary:
        for other in DepartmentLead.query.filter_by(department_id=d.id).all():
            if other.is_primary:
                other.is_primary = False
    assignment = DepartmentLead(department_id=d.id, employee_id=employee_id,
                                 is_primary=is_primary, created_by=audit.actor_login())
    db.session.add(assignment)
    bump_structure_version()
    db.session.commit()
    audit.log("department.lead_assigned", "department", d.id,
              details={"employeeId": employee_id, "isPrimary": is_primary})
    return jsonify(id=assignment.id, employeeId=employee_id,
                   isPrimary=is_primary), 201


@portal_bp.route("/departments/<int:dept_id>/leads/<int:employee_id>", methods=["DELETE"])
@require_capability("org.manage")
def remove_department_lead(dept_id, employee_id):
    """Снять назначение руководителя отдела."""
    d = db.session.get(Department, dept_id)
    if d is None:
        return jsonify(error="not_found", message="Отдел не найден"), 404
    assignment = DepartmentLead.query.filter_by(department_id=d.id,
                                                 employee_id=employee_id).first()
    if assignment is None:
        return jsonify(error="not_found", message="Назначение не найдено"), 404
    db.session.delete(assignment)
    bump_structure_version()
    db.session.commit()
    audit.log("department.lead_removed", "department", d.id,
              details={"employeeId": employee_id, "isPrimary": bool(assignment.is_primary)})
    return "", 204


@portal_bp.route("/positions", methods=["POST"])
@require_capability("org.manage")
def create_position():

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify(error="invalid_request", message="Название должности обязательно"), 400
    if Position.query.filter_by(name=name).first() is not None:
        return jsonify(error="invalid_request", message="Такая должность уже есть"), 400
    p = Position(name=name[:160])
    db.session.add(p)
    db.session.commit()
    return jsonify(id=p.id, name=p.name), 201


@portal_bp.route("/positions/<int:pos_id>", methods=["DELETE"])
@require_capability("org.manage")
def delete_position(pos_id):

    p = db.session.get(Position, pos_id)
    if p is None:
        return jsonify(error="not_found", message="Должность не найдена"), 404
    if p.employees:
        return jsonify(error="invalid_request",
                       message=f"Должность занята {len(p.employees)} сотрудниками"), 400
    db.session.delete(p)
    db.session.commit()
    return "", 204


# --- Импорт структуры из CSV (релиз 1.8.0, порция 3) ---

# Значения, которым соответствует «да» во флагах импорта. Строка «false»
# не должна считаться истиной, поэтому bool() здесь недостаточно.
_IMPORT_TRUE = {"1", "true", "yes", "y", "on", "да", "д"}


def _import_flag(value) -> bool:
    """Флаг из JSON или формы: ``true``/``1``/``да`` — истина, всё остальное — ложь."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in _IMPORT_TRUE


@portal_bp.route("/structure/import", methods=["POST"])
@require_capability("org.manage")
def import_structure():
    """Импорт структуры компании из CSV: план и применение.

    Тело — JSON ``{"content" | "csv": текст, "createMissing": bool,
    "apply": bool}`` либо файл ``file`` (multipart). Без ``apply`` возвращается
    только план; с ``apply`` план применяется одной транзакцией.
    """
    create_missing = False
    apply = False
    upload = request.files.get("file")
    if upload is not None:
        content = upload.read().decode("utf-8-sig", errors="replace")
        create_missing = _import_flag(request.form.get("createMissing"))
        apply = _import_flag(request.form.get("apply"))
    else:
        data = request.get_json(silent=True) or {}
        raw = data.get("content")
        if raw is None:
            raw = data.get("csv")
        content = raw if isinstance(raw, str) else ""
        create_missing = _import_flag(data.get("createMissing"))
        apply = _import_flag(data.get("apply"))

    if not content.strip():
        return jsonify(error="invalid_request", message="Файл CSV не передан"), 400

    max_depth = _org_max_depth()
    try:
        if not apply:
            plan = importer.plan_import(content, create_missing=create_missing,
                                        max_depth=max_depth)
            return jsonify(applied=False, **plan.as_dict())
        plan, applied = importer.apply_import(content, create_missing=create_missing,
                                               max_depth=max_depth)
    except importer.ImportFormatError as error:
        return jsonify(error="invalid_request", message=str(error)), 400
    except IntegrityError:
        # гонка: структуру изменили между проверкой и записью
        db.session.rollback()
        return jsonify(error="import_conflict",
                       message="Структура изменилась во время импорта — "
                               "повторите проверку"), 409

    if not applied:
        db.session.rollback()
        return jsonify(error="import_has_errors", message="Исправьте ошибки в файле",
                       applied=False, **plan.as_dict()), 409

    db.session.commit()
    data = plan.as_dict()
    audit.log("structure.imported", "structure", None,
              details={"summary": data["summary"],
                       "departments": [item["path"] for item in data["departments"]][:50]})
    return jsonify(applied=True, **data)


# --- Перенос структуры между окружениями (релиз 1.8.0, порция 5а) ---

@portal_bp.route("/structure/transfer/export", methods=["GET"])
@require_capability("org.manage")
def export_structure_transfer():
    """Файл ``podelu.org-structure`` со структурой компании.

    Файл выгружают на одном стенде и загружают на другом: подразделения
    сопоставляются по пути от корня, сотрудники — по табельному номеру,
    email и логину. Сами сотрудники в файл не попадают.
    """
    payload = transfer.export_structure(max_depth=_org_max_depth())
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    file_name = f"podelu-structure-{dt.date.today().isoformat()}.json"
    return current_app.response_class(text, mimetype="application/json", headers={
        "Content-Disposition": f'attachment; filename="{file_name}"',
        "Cache-Control": "no-store",
    })


@portal_bp.route("/structure/transfer/import", methods=["POST"])
@require_capability("org.manage")
def import_structure_transfer():
    """Загрузка файла ``podelu.org-structure``: план и применение.

    Тело — JSON ``{"content": текст файла, "skipMissingEmployees": bool,
    "replaceLeads": bool, "applySettings": bool, "apply": bool}`` либо файл
    ``file`` (multipart). Без ``apply`` возвращается только план; с ``apply``
    план применяется одной транзакцией.
    """
    flags = {"skipMissingEmployees": False, "replaceLeads": False,
             "applySettings": False, "apply": False}
    upload = request.files.get("file")
    if upload is not None:
        content = upload.read().decode("utf-8-sig", errors="replace")
        for key in flags:
            flags[key] = _import_flag(request.form.get(key))
    else:
        body = request.get_json(silent=True) or {}
        raw = body.get("content")
        content = raw if isinstance(raw, str) else ""
        for key in flags:
            flags[key] = _import_flag(body.get(key))

    if not content.strip():
        return jsonify(error="invalid_request", message="Файл переноса не передан"), 400

    options = {
        "max_depth": _org_max_depth(),
        "skip_missing_employees": flags["skipMissingEmployees"],
        "replace_leads": flags["replaceLeads"],
        "apply_settings": flags["applySettings"],
    }
    try:
        if not flags["apply"]:
            plan = transfer.plan_transfer(content, **options)
            return jsonify(applied=False, **plan.as_dict())
        plan, applied = transfer.apply_transfer(content, **options)
    except transfer.TransferFormatError as error:
        return jsonify(error="invalid_request", message=str(error)), 400
    except IntegrityError:
        # гонка: структуру изменили между проверкой и записью
        db.session.rollback()
        return jsonify(error="import_conflict",
                       message="Структура изменилась во время переноса — "
                               "повторите проверку"), 409

    if not applied:
        db.session.rollback()
        return jsonify(error="import_has_errors", message="Исправьте ошибки в файле",
                       applied=False, **plan.as_dict()), 409

    db.session.commit()
    payload = plan.as_dict()
    audit.log("structure.transferred", "structure", None,
              details={"summary": payload["summary"],
                       "departments": [item["path"] for item in payload["departments"]][:50],
                       "missingInFile": payload["missingInFile"][:50]})
    return jsonify(applied=True, **payload)


# --- Перенос сотрудников между окружениями (релиз 1.8.0, порция 5б) ---

def _employee_photos_for_export() -> dict:
    """Фотографии сотрудников для ZIP-выгрузки: ``{сотрудник: (имя, байты)}``.

    Файла нет на диске — сотрудник выгружается без фотографии: выгрузка от
    этого не падает, карточка просто останется без ссылки на фото.
    """
    photos: dict = {}
    photos_dir = current_app.config["PHOTOS_DIR"]
    for employee in Employee.query.filter(Employee.photo_file.isnot(None)).all():
        path = os.path.join(photos_dir, employee.photo_file)
        try:
            with open(path, "rb") as handle:
                blob = handle.read()
        except OSError:
            continue
        extension = os.path.splitext(employee.photo_file)[1].lower() or ".jpg"
        photos[employee.id] = (f"avatars/{employee.id}{extension}", blob)
    return photos


@portal_bp.route("/employees/transfer/export", methods=["GET"])
@require_capability("org.manage")
def export_employees_transfer():
    """Файл ``podelu.employees`` со всеми карточками сотрудников.

    Формат — ``json`` (по умолчанию), ``csv`` (разделитель «;», русские
    заголовки) или ``zip`` (документ и папка ``avatars/`` с фотографиями).
    Учётные записи в файл не попадают: доступ выдаётся отдельно.
    """
    fmt = (request.args.get("format") or "json").strip().lower()
    stamp = dt.date.today().isoformat()
    headers = {
        "Content-Disposition": f'attachment; filename="podelu-employees-{stamp}.{fmt}"',
        "Cache-Control": "no-store",
    }
    if fmt == "csv":
        # BOM — чтобы табличный редактор не принял кириллицу за другую кодировку
        text = "\ufeff" + employee_transfer.export_csv()
        return current_app.response_class(text, mimetype="text/csv", headers=headers)
    if fmt == "zip":
        blob = employee_transfer.export_zip(_employee_photos_for_export())
        return current_app.response_class(blob, mimetype="application/zip", headers=headers)
    if fmt != "json":
        return jsonify(error="invalid_request",
                       message="Формат выгрузки: json, csv или zip"), 400
    payload = employee_transfer.export_document()
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    return current_app.response_class(text, mimetype="application/json", headers=headers)


@portal_bp.route("/employees/transfer/import", methods=["POST"])
@require_capability("org.manage")
def import_employees_transfer():
    """Загрузка файла ``podelu.employees``: план и применение.

    Тело — JSON ``{"content": текст файла, "decisions": {...},
    "overwritePortalEdits": bool, "apply": bool}`` либо файл ``file``
    (multipart: JSON, CSV или ZIP с фотографиями; решения тогда передаются
    полем ``decisions`` строкой JSON). Без ``apply`` возвращается только план;
    с ``apply`` план применяется одной транзакцией.
    """
    decisions: dict = {}
    upload = request.files.get("file")
    if upload is not None:
        blob = upload.read()
        # ZIP узнаётся по сигнатуре; всё остальное — текст JSON или CSV
        source = blob if blob[:2] == b"PK" else blob.decode("utf-8-sig", errors="replace")
        apply = _import_flag(request.form.get("apply"))
        overwrite = _import_flag(request.form.get("overwritePortalEdits"))
        raw_decisions = request.form.get("decisions")
        if raw_decisions:
            try:
                parsed = json.loads(raw_decisions)
            except ValueError:
                return jsonify(error="invalid_request",
                               message="Решения переданы некорректным JSON"), 400
            decisions = parsed if isinstance(parsed, dict) else {}
    else:
        body = request.get_json(silent=True) or {}
        raw = body.get("content")
        if not isinstance(raw, str):
            return jsonify(error="invalid_request",
                           message="Файл переноса не передан"), 400
        source = raw
        apply = _import_flag(body.get("apply"))
        overwrite = _import_flag(body.get("overwritePortalEdits"))
        raw_decisions = body.get("decisions")
        decisions = raw_decisions if isinstance(raw_decisions, dict) else {}

    options = {
        "max_depth": _org_max_depth(),
        "decisions": decisions,
        "overwrite_portal_edits": overwrite,
        "photos_dir": current_app.config["PHOTOS_DIR"],
    }
    try:
        if not apply:
            plan = employee_transfer.plan_transfer(source, **options)
            return jsonify(applied=False, **plan.as_dict())
        plan, applied = employee_transfer.apply_transfer(source, **options)
    except employee_transfer.TransferFormatError as error:
        db.session.rollback()
        return jsonify(error="invalid_request", message=str(error)), 400
    except IntegrityError:
        # гонка: сотрудника или справочник изменили между проверкой и записью
        db.session.rollback()
        return jsonify(error="import_conflict",
                       message="Данные изменились во время переноса — "
                               "повторите проверку"), 409

    if not applied:
        db.session.rollback()
        return jsonify(error="import_has_errors", message="Исправьте ошибки в файле",
                       applied=False, **plan.as_dict()), 409

    db.session.commit()
    payload = plan.as_dict()
    audit.log("employees.transferred", "employee", None,
              details={"summary": payload["summary"],
                       "employees": [entry["email"] or entry["fullName"]
                                     for entry in payload["employees"]][:50]})
    return jsonify(applied=True, **payload)


# --- Функциональные линии подчинения и замещения (релиз 1.8.0, порция 2б) ---

def _naive_utc(value: dt.datetime) -> dt.datetime:
    """Наивное время в UTC — так даты хранятся во всём портале."""
    if value.tzinfo is not None:
        value = value.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return value


def _parse_datetime(value):
    """Дата-время из тела запроса: ISO 8601 → наивное время в UTC.

    Принимаются и дата («2026-03-01» — начало суток), и полная
    дата-время («2026-03-01T09:00:00»). Возвращает пару
    ``(значение, ошибка)``: значение ``None`` — даты нет, ошибка — текст.
    """
    if value is None:
        return None, None
    if isinstance(value, dt.datetime):
        return _naive_utc(value), None
    raw = str(value).strip()
    if not raw:
        return None, None
    try:
        parsed = dt.datetime.fromisoformat(raw)
    except ValueError:
        return None, "некорректная дата (ожидается ISO 8601)"
    return _naive_utc(parsed), None


def _int_argument(value):
    """Идентификатор из тела запроса: целое число или ``None``."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _reporting_graph() -> tuple[dict[int, int | None], dict[int, list[int]]]:
    """Граф подчинения для проверки цикла: прямой и функциональный.

    Функциональные линии берутся все, независимо от периода: линия,
    которая сейчас не действует, тоже должна не давать замкнуть граф
    (иначе одна и та же пара проскочила бы дважды — в прошлом и в будущем).
    """
    direct = {row[0]: row[1]
              for row in db.session.query(Employee.id, Employee.manager_id).all()}
    functional: dict[int, list[int]] = {}
    for row in db.session.query(ReportingLine.employee_id,
                                ReportingLine.manager_id).all():
        functional.setdefault(row[0], []).append(row[1])
    return direct, functional


def _line_payload(line: ReportingLine, now: dt.datetime) -> dict:
    """Линия функционального подчинения в виде ответа API."""
    employee = line.employee
    manager = line.manager
    return {
        "id": line.id,
        "employeeId": line.employee_id,
        "employeeName": employee.full_name if employee is not None else "",
        "managerId": line.manager_id,
        "managerName": manager.full_name if manager is not None else "",
        "kind": line.kind or "functional",
        "startsAt": line.starts_at.isoformat() if line.starts_at else None,
        "endsAt": line.ends_at.isoformat() if line.ends_at else None,
        "comment": line.comment or "",
        "active": line_rules.is_period_active(line.starts_at, line.ends_at, now),
        "createdAt": line.created_at.isoformat() if line.created_at else None,
    }


def _acting_payload(assignment: ActingAssignment, now: dt.datetime) -> dict:
    """Замещение в виде ответа API."""
    acting = assignment.acting
    target = assignment.target
    return {
        "id": assignment.id,
        "actingEmployeeId": assignment.acting_employee_id,
        "actingName": acting.full_name if acting is not None else "",
        "forEmployeeId": assignment.for_employee_id,
        "forName": target.full_name if target is not None else "",
        "startsAt": assignment.starts_at.isoformat() if assignment.starts_at else None,
        "endsAt": assignment.ends_at.isoformat() if assignment.ends_at else None,
        "comment": assignment.comment or "",
        "active": line_rules.is_period_active(assignment.starts_at, assignment.ends_at, now),
        "createdAt": assignment.created_at.isoformat() if assignment.created_at else None,
    }


def _current_employee_id():
    """Идентификатор сотрудника текущего пользователя (``None`` — нет привязки)."""
    user = db.session.get(User, current_user_id()) if current_user_id() else None
    return getattr(user, "employee_id", None) if user is not None else None


@portal_bp.route("/reporting-lines", methods=["GET"])
@login_required
def list_reporting_lines():
    """Линии функционального подчинения.

    Управляющий структурой видит все линии и может сузить выборку
    параметром ``employeeId`` (сотрудник и как подчинённый, и как
    руководитель). Остальные видят только линии, где их сотрудник —
    подчинённый или функциональный руководитель.
    """
    now = dt.datetime.utcnow()
    query = ReportingLine.query
    if has_capability(current_user_id(), "org.manage"):
        wanted = _int_argument(request.args.get("employeeId"))
        if wanted is not None:
            query = query.filter(or_(ReportingLine.employee_id == wanted,
                                     ReportingLine.manager_id == wanted))
    else:
        own = _current_employee_id()
        if not own:
            return jsonify(items=[])
        query = query.filter(or_(ReportingLine.employee_id == own,
                                 ReportingLine.manager_id == own))
    items = [_line_payload(line, now)
             for line in query.order_by(ReportingLine.id).all()]
    return jsonify(items=items)


@portal_bp.route("/reporting-lines", methods=["POST"])
@require_capability("org.manage")
def create_reporting_line():
    """Завести функциональную линию подчинения."""
    data = request.get_json(silent=True) or {}
    employee_id = _int_argument(data.get("employeeId"))
    manager_id = _int_argument(data.get("managerId"))
    if employee_id is None or manager_id is None:
        return jsonify(error="invalid_request",
                       message="Сотрудник и руководитель обязательны"), 400
    employee = db.session.get(Employee, employee_id)
    manager = db.session.get(Employee, manager_id)
    if employee is None or manager is None:
        return jsonify(error="invalid_request", message="Сотрудник не найден"), 400
    if employee_id == manager_id:
        return jsonify(error="invalid_request",
                       message="Сотрудник не может подчиняться сам себе"), 400
    if ReportingLine.query.filter_by(employee_id=employee_id,
                                     manager_id=manager_id).first() is not None:
        return jsonify(error="invalid_request",
                       message="Такая линия подчинения уже есть"), 409
    if employee.manager_id == manager_id:
        return jsonify(error="invalid_request",
                       message="Это и так непосредственный руководитель сотрудника"), 400

    starts_at, error = _parse_datetime(data.get("startsAt"))
    if error:
        return jsonify(error="invalid_request", message=f"Начало линии: {error}"), 400
    ends_at, error = _parse_datetime(data.get("endsAt"))
    if error:
        return jsonify(error="invalid_request", message=f"Окончание линии: {error}"), 400
    if ends_at is not None and starts_at is not None and ends_at <= starts_at:
        return jsonify(error="invalid_request",
                       message="Окончание линии должно быть позже начала"), 400

    direct, functional = _reporting_graph()
    if line_rules.has_line_cycle(employee_id, manager_id, direct, functional):
        return jsonify(error="invalid_request",
                       message="Линия замкнёт подчинение: руководитель уже "
                               "подчиняется сотруднику"), 409

    comment = (data.get("comment") or "")[:line_rules.COMMENT_MAX]
    line = ReportingLine(employee_id=employee_id, manager_id=manager_id,
                         kind="functional", starts_at=starts_at, ends_at=ends_at,
                         comment=comment, created_by=audit.actor_login())
    db.session.add(line)
    # линия попадает в снимок структуры (представление «Люди»)
    bump_structure_version()
    db.session.commit()
    audit.log("employee.functional_manager_added", "employee", employee_id,
              details={"managerId": manager_id, "managerName": manager.full_name,
                       "startsAt": starts_at.isoformat() if starts_at else None,
                       "endsAt": ends_at.isoformat() if ends_at else None,
                       "comment": comment})
    return jsonify(_line_payload(line, dt.datetime.utcnow())), 201


@portal_bp.route("/reporting-lines/<int:line_id>", methods=["DELETE"])
@require_capability("org.manage")
def delete_reporting_line(line_id):
    """Снять функциональную линию подчинения."""
    line = db.session.get(ReportingLine, line_id)
    if line is None:
        return jsonify(error="not_found", message="Линия подчинения не найдена"), 404
    manager = line.manager
    details = {"managerId": line.manager_id,
               "managerName": manager.full_name if manager is not None else "",
               "startsAt": line.starts_at.isoformat() if line.starts_at else None,
               "endsAt": line.ends_at.isoformat() if line.ends_at else None,
               "comment": line.comment or ""}
    employee_id = line.employee_id
    db.session.delete(line)
    # линия уходит из снимка структуры (представление «Люди»)
    bump_structure_version()
    db.session.commit()
    audit.log("employee.functional_manager_removed", "employee", employee_id,
              details=details)
    return "", 204


@portal_bp.route("/acting", methods=["GET"])
@login_required
def list_acting():
    """Замещения на время отпуска.

    Правило видимости то же, что у линий подчинения: управляющий структурой
    видит все замещения (и может сузить выборку параметром ``employeeId``),
    остальные — только те, где их сотрудник замещает кого-то или его
    замещают.
    """
    now = dt.datetime.utcnow()
    query = ActingAssignment.query
    if has_capability(current_user_id(), "org.manage"):
        wanted = _int_argument(request.args.get("employeeId"))
        if wanted is not None:
            query = query.filter(or_(ActingAssignment.acting_employee_id == wanted,
                                     ActingAssignment.for_employee_id == wanted))
    else:
        own = _current_employee_id()
        if not own:
            return jsonify(items=[])
        query = query.filter(or_(ActingAssignment.acting_employee_id == own,
                                 ActingAssignment.for_employee_id == own))
    items = [_acting_payload(item, now)
             for item in query.order_by(ActingAssignment.id).all()]
    return jsonify(items=items)


@portal_bp.route("/acting", methods=["POST"])
@require_capability("org.manage")
def create_acting():
    """Назначить замещение на время отпуска."""
    data = request.get_json(silent=True) or {}
    acting_id = _int_argument(data.get("actingEmployeeId"))
    for_id = _int_argument(data.get("forEmployeeId"))
    if acting_id is None or for_id is None:
        return jsonify(error="invalid_request",
                       message="Замещающий и замещаемый обязательны"), 400
    acting_employee = db.session.get(Employee, acting_id)
    for_employee = db.session.get(Employee, for_id)
    if acting_employee is None or for_employee is None:
        return jsonify(error="invalid_request", message="Сотрудник не найден"), 400
    if acting_id == for_id:
        return jsonify(error="invalid_request",
                       message="Сотрудник не может замещать сам себя"), 400

    starts_at, error = _parse_datetime(data.get("startsAt"))
    if error:
        return jsonify(error="invalid_request", message=f"Начало замещения: {error}"), 400
    if starts_at is None:
        return jsonify(error="invalid_request", message="Начало замещения обязательно"), 400
    ends_at, error = _parse_datetime(data.get("endsAt"))
    if error:
        return jsonify(error="invalid_request", message=f"Окончание замещения: {error}"), 400
    if ends_at is not None and ends_at <= starts_at:
        return jsonify(error="invalid_request",
                       message="Окончание замещения должно быть позже начала"), 400

    # та же пара не может замещать друг друга дважды в пересекающиеся периоды
    for existing in ActingAssignment.query.filter_by(acting_employee_id=acting_id,
                                                     for_employee_id=for_id).all():
        if line_rules.periods_overlap(starts_at, ends_at,
                                      existing.starts_at, existing.ends_at):
            return jsonify(error="invalid_request",
                           message="Замещение этой пары уже есть на пересекающийся период"), 409

    comment = (data.get("comment") or "")[:line_rules.COMMENT_MAX]
    assignment = ActingAssignment(acting_employee_id=acting_id, for_employee_id=for_id,
                                   starts_at=starts_at, ends_at=ends_at, comment=comment,
                                   created_by=audit.actor_login())
    db.session.add(assignment)
    db.session.commit()
    audit.log("employee.acting_assigned", "employee", for_id,
              details={"actingEmployeeId": acting_id,
                       "actingName": acting_employee.full_name,
                       "startsAt": starts_at.isoformat(),
                       "endsAt": ends_at.isoformat() if ends_at else None,
                       "comment": comment})
    return jsonify(_acting_payload(assignment, dt.datetime.utcnow())), 201


@portal_bp.route("/acting/<int:assignment_id>", methods=["DELETE"])
@require_capability("org.manage")
def delete_acting(assignment_id):
    """Снять замещение."""
    assignment = db.session.get(ActingAssignment, assignment_id)
    if assignment is None:
        return jsonify(error="not_found", message="Замещение не найдено"), 404
    acting = assignment.acting
    details = {"actingEmployeeId": assignment.acting_employee_id,
               "actingName": acting.full_name if acting is not None else "",
               "startsAt": assignment.starts_at.isoformat() if assignment.starts_at else None,
               "endsAt": assignment.ends_at.isoformat() if assignment.ends_at else None,
               "comment": assignment.comment or ""}
    for_id = assignment.for_employee_id
    db.session.delete(assignment)
    db.session.commit()
    audit.log("employee.acting_removed", "employee", for_id, details=details)
    return "", 204

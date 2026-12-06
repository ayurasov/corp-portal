"""Данные портала: извещения, сотрудники, реестры, справочники."""

import os

from flask import current_app, jsonify, request, send_from_directory
from sqlalchemy import or_

from app.auth.security import admin_required, login_required
from app.services import audit, notification_service
from app.services.permission_service import require_capability
from app.extensions import db
from app.models import (Announcement, CorrespondenceRecord, Department, Duty,
                        Employee, PolicyDocument, Position)
from app.portal import portal_bp


def _employee_payload(e: Employee) -> dict:
    return {
        "id": e.id,
        "fullName": e.full_name,
        "department": e.department.name if e.department else None,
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
    limit = min(int(request.args.get("limit", 20) or 20), 100)
    items = Announcement.query.order_by(Announcement.published_at.desc()).limit(limit).all()
    return jsonify(
        items=[
            {
                "id": a.id,
                "title": a.title,
                "body": a.body,
                "isImportant": a.is_important,
                "authorName": a.author_name,
                "publishedAt": a.published_at.isoformat(),
            }
            for a in items
        ]
    )


@portal_bp.route("/announcements", methods=["POST"])
@admin_required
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
        author_name=data.get("authorName") or "Администрация",
    )
    db.session.add(a)
    db.session.commit()
    audit.log("news.created", "announcement", a.id, details={"title": a.title})
    notification_service.notify_all("news.published", a.title, a.body[:300])
    return jsonify(id=a.id), 201


@portal_bp.route("/announcements/<int:announcement_id>", methods=["PATCH"])
@admin_required
def update_announcement(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        return jsonify(error="not_found", message="Извещение не найдено"), 404
    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify(error="invalid_request", message="Заголовок не может быть пустым"), 400
        a.title = title[:200]
    if "body" in data:
        a.body = (data.get("body") or "").strip()
    if "isImportant" in data:
        a.is_important = bool(data.get("isImportant"))
    db.session.commit()
    audit.log("news.updated", "announcement", a.id)
    return "", 204


@portal_bp.route("/announcements/<int:announcement_id>", methods=["DELETE"])
@admin_required
def delete_announcement(announcement_id):
    a = db.session.get(Announcement, announcement_id)
    if a is None:
        return jsonify(error="not_found", message="Извещение не найдено"), 404
    audit.log("news.deleted", "announcement", a.id)
    db.session.delete(a)
    db.session.commit()
    return "", 204


@portal_bp.route("/employees", methods=["GET"])
@login_required
def list_employees():
    q = (request.args.get("q") or "").strip()
    department = (request.args.get("department") or "").strip()
    location = (request.args.get("location") or "").strip()
    work_format = (request.args.get("workFormat") or "").strip()
    query = Employee.query.filter_by(is_active=True)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Employee.full_name.ilike(like),
                                 Employee.email.ilike(like),
                                 Employee.phone.ilike(like)))
    if department:
        query = query.join(Department).filter(Department.name == department)
    if location:
        query = query.filter(Employee.location == location)
    if work_format in ("office", "hybrid", "remote"):
        # «Офис…», «Гибрид…», «Удаленный формат…» — префиксы значений режима
        prefix = {"office": "Офис", "hybrid": "Гибрид", "remote": "Удален"}[work_format]
        query = query.filter(or_(Employee.work_mode.ilike(f"{prefix}%"),
                                 Employee.work_mode.ilike(f"{'Удалён' if work_format == 'remote' else prefix}%")))
    items = query.order_by(Employee.full_name).all()
    return jsonify(items=[_employee_payload(e) for e in items])


@portal_bp.route("/search", methods=["GET"])
@login_required
def global_search():
    """Глобальный поиск топбара (фаза 12): сотрудники, положения, извещения,
    корреспонденция — группами по 5. Реестр положений и журнал корреспонденции
    видны всем аутентифицированным (как в своих разделах), фокус-группы
    ограничивают только файлы положений, не записи реестра."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify(employees=[], documents=[], announcements=[], correspondence=[])
    like = f"%{q}%"

    employees = (Employee.query.filter_by(is_active=True)
                 .outerjoin(Department).outerjoin(Position)
                 .filter(or_(Employee.full_name.ilike(like),
                             Employee.email.ilike(like),
                             Employee.phone.ilike(like),
                             Department.name.ilike(like),
                             Position.name.ilike(like)))
                 .order_by(Employee.full_name).limit(5).all())

    documents = (PolicyDocument.query
                 .filter(or_(PolicyDocument.title.ilike(like),
                             PolicyDocument.number.ilike(like),
                             PolicyDocument.section.ilike(like)))
                 .order_by(PolicyDocument.title).limit(5).all())

    announcements = (Announcement.query
                     .filter(or_(Announcement.title.ilike(like),
                                 Announcement.body.ilike(like)))
                     .order_by(Announcement.published_at.desc()).limit(5).all())

    correspondence = (CorrespondenceRecord.query
                      .filter(or_(CorrespondenceRecord.correspondent.ilike(like),
                                  CorrespondenceRecord.subject.ilike(like),
                                  CorrespondenceRecord.reg_number.ilike(like)))
                      .order_by(CorrespondenceRecord.reg_date.desc()).limit(5).all())

    return jsonify(
        employees=[{"id": e.id, "fullName": e.full_name,
                    "position": e.position.name if e.position else None,
                    "department": e.department.name if e.department else None,
                    "photoUrl": f"/api/photos/{e.id}.jpg" if e.photo_file else None}
                   for e in employees],
        documents=[{"id": p.id, "title": p.title, "docType": p.doc_type,
                    "number": p.number, "actionStatus": p.action_status}
                   for p in documents],
        announcements=[{"id": a.id, "title": a.title,
                        "publishedAt": a.published_at.isoformat()}
                       for a in announcements],
        correspondence=[{"id": r.id, "direction": r.direction, "regNumber": r.reg_number,
                         "regDate": r.reg_date.isoformat(), "correspondent": r.correspondent,
                         "subject": r.subject}
                        for r in correspondence],
    )


@portal_bp.route("/employees/<int:employee_id>", methods=["GET"])
@login_required
def get_employee(employee_id):
    e = db.session.get(Employee, employee_id)
    if e is None:
        return jsonify(error="not_found", message="Сотрудник не найден"), 404
    return jsonify(_employee_payload(e))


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
    items = query.order_by(PolicyDocument.title).all()
    return jsonify(items=[_policy_payload(p) for p in items])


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
    q = (request.args.get("q") or "").strip()
    if department:
        query = query.filter_by(department_name=department)
    if q:
        query = query.filter(Duty.title.ilike(f"%{q}%"))
    items = query.order_by(Duty.title).all()
    return jsonify(items=[_duty_payload(d) for d in items])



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
        p.title = title[:250]
    for field, column in (("number", "number"), ("section", "section"),
                          ("description", "description"), ("responsible", "responsible"),
                          ("version", "version"), ("docType", "doc_type")):
        if field in data:
            setattr(p, column, (data.get(field) or "").strip() or None if field != "description" else (data.get(field) or "").strip())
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


@portal_bp.route("/directories", methods=["GET"])
@login_required
def directories():
    departments = Department.query.order_by(Department.name).all()
    positions = Position.query.order_by(Position.name).all()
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
        departments=[{"id": d.id, "name": d.name, "description": d.description} for d in departments],
        positions=[{"id": p.id, "name": p.name} for p in positions],
        locations=locations,
        workFormats=work_formats,
    )


# --- Структура компании: CRUD отделов и должностей (org.manage) ---

@portal_bp.route("/departments", methods=["POST"])
@require_capability("org.manage")
def create_department():

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify(error="invalid_request", message="Название отдела обязательно"), 400
    if Department.query.filter_by(name=name).first() is not None:
        return jsonify(error="invalid_request", message="Отдел с таким названием уже есть"), 400
    d = Department(name=name[:160], description=(data.get("description") or "").strip())
    db.session.add(d)
    db.session.commit()
    return jsonify(id=d.id, name=d.name), 201


@portal_bp.route("/departments/<int:dept_id>", methods=["PATCH"])
@require_capability("org.manage")
def update_department(dept_id):

    d = db.session.get(Department, dept_id)
    if d is None:
        return jsonify(error="not_found", message="Отдел не найден"), 404
    data = request.get_json(silent=True) or {}
    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify(error="invalid_request", message="Название не может быть пустым"), 400
        d.name = name[:160]
    if "description" in data:
        d.description = (data.get("description") or "").strip()
    db.session.commit()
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
    db.session.delete(d)
    db.session.commit()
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

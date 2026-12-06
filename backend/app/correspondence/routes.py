"""Журнал регистрации корреспонденции: входящая/исходящая."""

import datetime as dt

from flask import jsonify, request

from app.correspondence import correspondence_bp
from app.extensions import db
from app.models import CorrespondenceRecord
from app.services import audit
from app.services.permission_service import require_capability


def _payload(r: CorrespondenceRecord) -> dict:
    return {
        "id": r.id,
        "direction": r.direction,
        "regNumber": r.reg_number,
        "regDate": r.reg_date.isoformat(),
        "correspondent": r.correspondent,
        "counterpartyPerson": r.counterparty_person,
        "subject": r.subject,
        "docNumber": r.doc_number,
        "docDate": r.doc_date.isoformat() if r.doc_date else None,
        "deliveryMethod": r.delivery_method,
        "responsible": r.responsible,
        "executor": r.executor,
        "phone": r.phone,
    }


def _parse_date(value):
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


@correspondence_bp.route("", methods=["GET"])
def list_records():
    from app.auth.security import login_required

    return login_required(_list_impl)()


def _list_impl():
    query = CorrespondenceRecord.query
    direction = (request.args.get("direction") or "").strip()
    q = (request.args.get("q") or "").strip()
    date_from = _parse_date(request.args.get("from"))
    date_to = _parse_date(request.args.get("to"))
    if direction in ("incoming", "outgoing"):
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
    limit = min(int(request.args.get("limit", 100) or 100), 500)
    items = query.order_by(CorrespondenceRecord.reg_date.desc(),
                           CorrespondenceRecord.reg_number.desc()).limit(limit).all()
    return jsonify(items=[_payload(r) for r in items])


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
    correspondent = (data.get("correspondent") or "").strip()
    if not correspondent:
        return jsonify(error="invalid_request", message="Укажите корреспондента"), 400
    reg_number = (data.get("regNumber") or "").strip()
    if not reg_number:
        return jsonify(error="invalid_request", message="Укажите регистрационный номер"), 400
    r = CorrespondenceRecord(
        direction="incoming" if data.get("direction") == "incoming" else "outgoing",
        reg_number=reg_number[:32],
        reg_date=reg_date,
        correspondent=correspondent[:250],
        counterparty_person=(data.get("counterpartyPerson") or "").strip() or None,
        subject=(data.get("subject") or "").strip() or None,
        doc_number=(data.get("docNumber") or "").strip() or None,
        doc_date=_parse_date(data.get("docDate")),
        delivery_method=(data.get("deliveryMethod") or "").strip() or None,
        responsible=(data.get("responsible") or "").strip() or None,
        executor=(data.get("executor") or "").strip() or None,
        phone=(data.get("phone") or "").strip() or None,
    )
    db.session.add(r)
    db.session.commit()
    audit.log("correspondence.created", "correspondence", r.id,
              details={"direction": r.direction, "reg": r.reg_number})
    return jsonify(_payload(r)), 201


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

"""Корпоративный календарь: события + дни рождения сотрудников."""

import datetime as dt

from flask import jsonify, request

from app.calendar import calendar_bp
from app.extensions import db
from app.models import CalendarEvent, Employee
from app.services import audit
from app.services.permission_service import require_capability

KINDS = ("event", "holiday", "meeting")


def _payload(e: CalendarEvent) -> dict:
    return {
        "id": e.id,
        "title": e.title,
        "description": e.description,
        "startsOn": e.starts_on.isoformat(),
        "endsOn": e.ends_on.isoformat() if e.ends_on else None,
        "kind": e.kind,
    }


@calendar_bp.route("", methods=["GET"])
def month_events():
    from app.auth.security import login_required

    return login_required(_month_impl)()


def _month_impl():
    """События месяца (?month=YYYY-MM) + дни рождения сотрудников."""
    month = (request.args.get("month") or "").strip() or dt.date.today().strftime("%Y-%m")
    try:
        year, mon = map(int, month.split("-"))
        first = dt.date(year, mon, 1)
    except ValueError:
        return jsonify(error="invalid_request", message="Некорректный месяц"), 400
    if mon == 12:
        last = dt.date(year, 12, 31)
    else:
        last = dt.date(year, mon + 1, 1) - dt.timedelta(days=1)

    events = CalendarEvent.query.filter(
        CalendarEvent.starts_on <= last,
        (CalendarEvent.ends_on.is_(None)) | (CalendarEvent.ends_on >= first),
    ).order_by(CalendarEvent.starts_on).all()

    birthdays = []
    for emp in Employee.query.filter_by(is_active=True).all():
        if not emp.birth_date:
            continue
        try:
            this_year = dt.date(year, emp.birth_date.month, emp.birth_date.day)
        except ValueError:  # 29 февраля
            this_year = dt.date(year, 2, 28)
        if first <= this_year <= last:
            birthdays.append({
                "employeeId": emp.id,
                "fullName": emp.full_name,
                "photoUrl": f"/api/photos/{emp.id}.jpg" if emp.photo_file else None,
                "date": this_year.isoformat(),
                "age": this_year.year - emp.birth_date.year,
            })
    birthdays.sort(key=lambda b: b["date"])
    return jsonify(events=[_payload(e) for e in events], birthdays=birthdays, month=first.strftime("%Y-%m"))


@calendar_bp.route("", methods=["POST"])
@require_capability("news.manage")
def create_event():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    starts_on = data.get("startsOn") or ""
    if not title or not starts_on:
        return jsonify(error="invalid_request", message="Укажите название и дату"), 400
    try:
        start = dt.date.fromisoformat(starts_on[:10])
    except ValueError:
        return jsonify(error="invalid_request", message="Некорректная дата"), 400
    end = None
    if data.get("endsOn"):
        try:
            end = dt.date.fromisoformat(str(data["endsOn"])[:10])
        except ValueError:
            end = None
    e = CalendarEvent(
        title=title[:200],
        description=(data.get("description") or "").strip(),
        starts_on=start,
        ends_on=end,
        kind=data.get("kind") if data.get("kind") in KINDS else "event",
    )
    db.session.add(e)
    db.session.commit()
    audit.log("calendar.created", "calendar_event", e.id, details={"title": e.title})
    return jsonify(_payload(e)), 201


@calendar_bp.route("/<int:event_id>", methods=["DELETE"])
@require_capability("news.manage")
def delete_event(event_id):
    e = db.session.get(CalendarEvent, event_id)
    if e is None:
        return jsonify(error="not_found", message="Событие не найдено"), 404
    audit.log("calendar.deleted", "calendar_event", e.id, details={"title": e.title})
    db.session.delete(e)
    db.session.commit()
    return "", 204

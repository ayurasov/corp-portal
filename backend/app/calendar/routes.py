"""Корпоративный календарь: события + дни рождения сотрудников."""

import datetime as dt

from flask import jsonify, request
from sqlalchemy import and_, or_

from app.calendar import calendar_bp
from app.calendar.recurrence import (
    RECURRENCE_NONE,
    expand_occurrences,
    event_duration,
    normalize_recurrence,
    parse_recurrence,
)
from app.extensions import db
from app.models import CalendarEvent, Employee
from app.services import audit
from app.services.permission_service import require_capability

KINDS = ("event", "holiday", "meeting")


def _payload(e: CalendarEvent) -> dict:
    """Описание события (серии) — ответы создания и правки."""
    return {
        "id": e.id,
        "title": e.title,
        "description": e.description,
        "startsOn": e.starts_on.isoformat(),
        "endsOn": e.ends_on.isoformat() if e.ends_on else None,
        "kind": e.kind,
        # событие из внешнего источника (vacation-planner) — правке не подлежит
        "external": bool(e.external_id),
        # правило повтора серии
        "recurrence": normalize_recurrence(e.recurrence),
        "recurrenceUntil": e.recurrence_until.isoformat() if e.recurrence_until else None,
        # первое вхождение серии — это сама серия
        "isOccurrence": False,
        "occurrenceDate": e.starts_on.isoformat(),
        # даты самой серии (у вхождений они отличаются от дат вхождения)
        "seriesStartsOn": e.starts_on.isoformat(),
        "seriesEndsOn": e.ends_on.isoformat() if e.ends_on else None,
    }


def _occurrence_payload(e: CalendarEvent, occurrence: dt.date, duration: int) -> dict:
    """Описание конкретного вхождения повторяющегося события."""
    payload = _payload(e)
    payload["startsOn"] = occurrence.isoformat()
    payload["endsOn"] = (occurrence + dt.timedelta(days=duration)).isoformat() if duration else None
    payload["isOccurrence"] = occurrence != e.starts_on
    payload["occurrenceDate"] = occurrence.isoformat()
    return payload


def _parse_recurrence_until(raw):
    """Дата окончания повтора: пустая строка или null — без ограничения."""
    if raw in (None, ""):
        return None, None
    try:
        return dt.date.fromisoformat(str(raw)[:10]), None
    except ValueError:
        return None, "Некорректная дата окончания повтора"


def _parse_range(first: dt.date, last: dt.date) -> tuple[dt.date, dt.date]:
    """Диапазон выдачи событий.

    Если заданы ``from``/``to`` — берём их (ISO-даты). Иначе — видимая сетка
    месяца: с понедельника недели, содержащей 1-е число, до воскресника недели,
    содержащей последний день месяца (сетка интерфейса — 42 ячейки).
    """
    raw_from = (request.args.get("from") or "").strip()
    raw_to = (request.args.get("to") or "").strip()
    if raw_from or raw_to:
        try:
            start = dt.date.fromisoformat(raw_from[:10]) if raw_from else first
            end = dt.date.fromisoformat(raw_to[:10]) if raw_to else last
        except ValueError:
            raise ValueError("Некорректные даты диапазона")
        if end < start:
            raise ValueError("Конец диапазона раньше начала")
        return start, end
    grid_start = first - dt.timedelta(days=first.weekday())
    grid_end = last + dt.timedelta(days=6 - last.weekday())
    return grid_start, grid_end


@calendar_bp.route("", methods=["GET"])
def month_events():
    from app.auth.security import login_required

    return login_required(_month_impl)()


def _month_impl():
    """События месяца (?month=YYYY-MM) или диапазона (?from=…&to=…) + дни рождения."""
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

    try:
        range_start, range_end = _parse_range(first, last)
    except ValueError as exc:
        return jsonify(error="invalid_request", message=str(exc)), 400

    # Неповторяющиеся события ищем по пересечению с диапазоном, повторяющиеся —
    # по правилу: серия могла начаться давно, но повторы в диапазоне ещё идут.
    events = CalendarEvent.query.filter(
        CalendarEvent.starts_on <= range_end,
        or_(
            and_(
                CalendarEvent.recurrence == RECURRENCE_NONE,
                (CalendarEvent.ends_on.is_(None)) | (CalendarEvent.ends_on >= range_start),
            ),
            and_(
                CalendarEvent.recurrence != RECURRENCE_NONE,
                (CalendarEvent.recurrence_until.is_(None))
                | (CalendarEvent.recurrence_until >= range_start),
            ),
        ),
    ).order_by(CalendarEvent.starts_on).all()

    items = []
    for e in events:
        duration = event_duration(e.ends_on, e.starts_on)
        for occurrence in expand_occurrences(e.starts_on, e.ends_on, e.recurrence,
                                             e.recurrence_until, range_start, range_end):
            items.append(_occurrence_payload(e, occurrence, duration))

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
    return jsonify(events=items, birthdays=birthdays, month=first.strftime("%Y-%m"))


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
    rule, error = parse_recurrence(data.get("recurrence"))
    if error:
        return jsonify(error="invalid_request", message=error), 400
    until, error = _parse_recurrence_until(data.get("recurrenceUntil"))
    if error:
        return jsonify(error="invalid_request", message=error), 400
    if until and until < start:
        return jsonify(error="invalid_request",
                       message="Дата окончания повтора раньше даты начала"), 400
    e = CalendarEvent(
        title=title[:200],
        description=(data.get("description") or "").strip(),
        starts_on=start,
        ends_on=end,
        kind=data.get("kind") if data.get("kind") in KINDS else "event",
        recurrence=rule,
        recurrence_until=until if rule != RECURRENCE_NONE else None,
    )
    db.session.add(e)
    db.session.commit()
    audit.log("calendar.created", "calendar_event", e.id, details={"title": e.title})
    return jsonify(_payload(e)), 201


@calendar_bp.route("/<int:event_id>", methods=["PATCH"])
@require_capability("news.manage")
def update_event(event_id):
    """Правка события: название, описание, даты, тип, повторяемость."""
    e = db.session.get(CalendarEvent, event_id)
    if e is None:
        return jsonify(error="not_found", message="Событие не найдено"), 404
    data = request.get_json(silent=True) or {}
    changed = []
    # событие из внешнего источника (vacation-planner) — повторяемость не принимаем
    if e.external_id and ("recurrence" in data or "recurrenceUntil" in data):
        return jsonify(error="invalid_request",
                       message="Событие получено из внешнего источника — повторяемость недоступна"), 400
    if "title" in data:
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify(error="invalid_request", message="Укажите название"), 400
        if title[:200] != e.title:
            changed.append("title")
        e.title = title[:200]
    if "description" in data:
        description = (data.get("description") or "").strip()
        if description != (e.description or ""):
            changed.append("description")
        e.description = description
    if "startsOn" in data:
        try:
            starts_on = dt.date.fromisoformat(str(data["startsOn"])[:10])
        except (TypeError, ValueError):
            return jsonify(error="invalid_request", message="Некорректная дата начала"), 400
        if starts_on != e.starts_on:
            changed.append("startsOn")
        e.starts_on = starts_on
    if "endsOn" in data:
        raw = data.get("endsOn")
        ends_on = None
        if raw not in (None, ""):
            try:
                ends_on = dt.date.fromisoformat(str(raw)[:10])
            except (TypeError, ValueError):
                return jsonify(error="invalid_request", message="Некорректная дата окончания"), 400
        if ends_on != e.ends_on:
            changed.append("endsOn")
        e.ends_on = ends_on
    if e.ends_on and e.ends_on < e.starts_on:
        return jsonify(error="invalid_request",
                       message="Дата окончания раньше даты начала"), 400
    if "recurrence" in data:
        rule, error = parse_recurrence(data.get("recurrence"))
        if error:
            return jsonify(error="invalid_request", message=error), 400
        if rule != normalize_recurrence(e.recurrence):
            changed.append("recurrence")
        e.recurrence = rule
    if "recurrenceUntil" in data:
        until, error = _parse_recurrence_until(data.get("recurrenceUntil"))
        if error:
            return jsonify(error="invalid_request", message=error), 400
        if until != e.recurrence_until:
            changed.append("recurrenceUntil")
        e.recurrence_until = until
    if e.recurrence_until and e.recurrence_until < e.starts_on:
        return jsonify(error="invalid_request",
                       message="Дата окончания повтора раньше даты начала"), 400
    if e.recurrence == RECURRENCE_NONE:
        e.recurrence_until = None
    db.session.commit()
    audit.log("calendar.updated", "calendar_event", e.id,
              details={"fields": ",".join(changed) or "-"})
    return jsonify(_payload(e))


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

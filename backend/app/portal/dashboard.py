"""Дашборд руководителя (фаза 13, v0.10.0): агрегаты по данным портала.

Один запрос — все цифры раздела «Аналитика»: люди (службы, режимы, города),
документы (статусы положений по типам), корреспонденция (динамика 12 месяцев,
входящая/исходящая), календарь (отпуска и события на 30 дней).
"""

import datetime as dt

from flask import jsonify

from app.auth.security import login_required
from app.extensions import db
from app.models import (Announcement, CalendarEvent, CorrespondenceRecord,
                        Department, Employee, PolicyDocument)
from app.portal import portal_bp


def _month_key(d: dt.date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _shift_month(day: dt.date, back: int) -> dt.date:
    """Первое число месяца, смещённого на -back от day (без колёс дат)."""
    total = day.year * 12 + (day.month - 1) - back
    return dt.date(total // 12, total % 12 + 1, 1)


def _last_12_months(today: dt.date):
    return [_shift_month(today, back) for back in range(11, -1, -1)]


@portal_bp.route("/dashboard", methods=["GET"])
@login_required
def dashboard():
    today = dt.date.today()

    # ── Люди
    by_department = dict(
        db.session.query(Department.name, db.func.count(Employee.id))
        .join(Employee, Employee.department_id == Department.id)
        .filter(Employee.is_active.is_(True))
        .group_by(Department.name).all())

    # Формат работы сводим к трём видам (UI-ревью): Офис / Гибрид / Удалённо
    from app.portal.routes import work_format_of
    work_formats: dict[str, int] = {}
    for (mode,) in (Employee.query.filter_by(is_active=True)
                    .with_entities(Employee.work_mode).all()):
        fmt = work_format_of(mode)
        work_formats[fmt] = work_formats.get(fmt, 0) + 1
    work_modes = {
        {"office": "Офис", "hybrid": "Гибрид", "remote": "Удалённо",
         "unknown": "Не указан"}[k]: v
        for k, v in work_formats.items() if v
    }

    locations = dict(
        db.session.query(Employee.location, db.func.count(Employee.id))
        .filter(Employee.is_active.is_(True), Employee.location.isnot(None))
        .group_by(Employee.location)
        .order_by(db.func.count(Employee.id).desc()).limit(8).all())

    # ── Документы: статусы положений по типам
    documents = {}
    for doc_type, status, count in (db.session.query(PolicyDocument.doc_type,
                                                     PolicyDocument.action_status,
                                                     db.func.count(PolicyDocument.id))
                                    .group_by(PolicyDocument.doc_type,
                                              PolicyDocument.action_status).all()):
        documents.setdefault(doc_type, {})[status] = count

    # ── Корреспонденция: 12 месяцев, входящая/исходящая
    month_dates = _last_12_months(today)
    rows = (db.session.query(CorrespondenceRecord.direction,
                             CorrespondenceRecord.reg_date,
                             db.func.count(CorrespondenceRecord.id))
            .filter(CorrespondenceRecord.reg_date >= month_dates[0])
            .group_by(CorrespondenceRecord.direction, CorrespondenceRecord.reg_date).all())
    months = [_month_key(m) for m in month_dates]
    corr = {m: {"incoming": 0, "outgoing": 0} for m in months}
    for direction, date, count in rows:
        key = _month_key(date)
        if key in corr:
            corr[key][direction] = count

    # ── Календарь: отпуска и события на 30 дней вперёд
    horizon = today + dt.timedelta(days=30)
    events = (CalendarEvent.query
              .filter(CalendarEvent.starts_on <= horizon,
                      CalendarEvent.ends_on >= today)
              .order_by(CalendarEvent.starts_on).all())
    vacations = sum(1 for e in events if e.kind == "vacation")
    holidays = sum(1 for e in events if e.kind == "holiday")

    # ── Извещения за 30 дней
    announcements_30d = Announcement.query.filter(
        Announcement.published_at >= dt.datetime.combine(today - dt.timedelta(days=30),
                                                         dt.time.min)).count()

    total_employees = Employee.query.filter_by(is_active=True).count()
    return jsonify(
        generatedAt=dt.datetime.utcnow().isoformat(),
        people={
            "total": total_employees,
            "byDepartment": by_department,
            "workModes": {k or "не указан": v for k, v in work_modes.items()},
            "locations": {k or "не указан": v for k, v in locations.items()},
        },
        documents=documents,
        correspondence={"months": months, "series": corr},
        calendar={"vacationsNext30": vacations, "holidaysNext30": holidays},
        announcements30d=announcements_30d,
    )


@portal_bp.route("/dashboard/export", methods=["GET"])
@login_required
def dashboard_export():
    """Сводка аналитики книгой CSV для Excel (разделитель ';' + BOM)."""
    import csv
    import io

    from flask import current_app

    payload = dashboard()
    data = payload.get_json()

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow([f"Сводка на {dt.date.today().isoformat()}"])
    writer.writerow([])
    writer.writerow(["Люди"])
    writer.writerow(["Всего сотрудников", data["people"]["total"]])
    writer.writerow(["Служба", "Сотрудников"])
    for name, count in sorted(data["people"]["byDepartment"].items(), key=lambda kv: -kv[1]):
        writer.writerow([name, count])
    writer.writerow([])
    writer.writerow(["Режим работы", "Сотрудников"])
    for name, count in sorted(data["people"]["workModes"].items(), key=lambda kv: -kv[1]):
        writer.writerow([name, count])
    writer.writerow([])
    writer.writerow(["Город", "Сотрудников"])
    for name, count in sorted(data["people"]["locations"].items(), key=lambda kv: -kv[1]):
        writer.writerow([name, count])
    writer.writerow([])
    writer.writerow(["Документы"])
    writer.writerow(["Тип", "Статус", "Количество"])
    for doc_type, by_status in sorted(data["documents"].items()):
        for status, count in sorted(by_status.items()):
            writer.writerow([doc_type, status, count])
    writer.writerow([])
    writer.writerow(["Корреспонденция за 12 месяцев"])
    writer.writerow(["Месяц", "Входящая", "Исходящая"])
    for month in data["correspondence"]["months"]:
        row = data["correspondence"]["series"][month]
        writer.writerow([month, row["incoming"], row["outgoing"]])

    return current_app.response_class(
        "\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=dashboard-{dt.date.today().isoformat()}.csv"})

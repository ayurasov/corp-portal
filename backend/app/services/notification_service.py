"""Сервис уведомлений (адаптация notification_service todo-planner).

Каталог типов с дефолтами; учитываются per-user настройки получателя.
"""

import datetime as dt

from app.extensions import db
from app.models import Notification, NotificationSettings, User

CATALOGUE = {
    "news.published": {"label": "Новые извещения", "default": True},
    "document.published": {"label": "Новые документы", "default": True},
    "correspondence.registered": {"label": "Корреспонденция (своя запись)", "default": False},
    "birthday.reminder": {"label": "Дни рождения (за 3 дня)", "default": True},
}


def get_settings(user_id: int) -> dict:
    row = db.session.get(NotificationSettings, user_id)
    if row is None:
        return {k: v["default"] for k, v in CATALOGUE.items()}
    stored = row.settings or {}
    return {k: bool(stored.get(k, v["default"])) for k, v in CATALOGUE.items()}


def enabled_for(user_id: int, type_: str) -> bool:
    return get_settings(user_id).get(type_, False)


def save_settings(user_id: int, settings: dict) -> dict:
    row = db.session.get(NotificationSettings, user_id)
    if row is None:
        row = NotificationSettings(user_id=user_id, settings={})
        db.session.add(row)
    merged = {k: bool(v) for k, v in (row.settings or {}).items()}
    for key, value in settings.items():
        if key in CATALOGUE:
            merged[key] = bool(value)
    row.settings = merged
    db.session.commit()
    return get_settings(user_id)


def notify(recipients, type_: str, title: str, body: str = "") -> int:
    """Уведомить пользователей с учётом их настроек; возвращает число созданных."""
    created = 0
    for user in recipients:
        if not user.is_active:
            continue
        if not enabled_for(user.id, type_):
            continue
        db.session.add(Notification(user_id=user.id, type=type_,
                                    title=title[:200], body=body))
        created += 1
    if created:
        db.session.commit()
    return created


def notify_all(type_: str, title: str, body: str = "") -> int:
    return notify(User.query.filter_by(is_active=True).all(), type_, title, body)


def generate_birthday_digest(user_id: int) -> int:
    """Ленивая генерация: раз в сутки — напоминания о др. коллег за 3 дня."""
    row = db.session.get(NotificationSettings, user_id)
    if row is None:
        row = NotificationSettings(user_id=user_id, settings={})
        db.session.add(row)
        db.session.flush()
    today = dt.date.today()
    if row.last_birthday_digest == today:
        return 0
    from app.models import Employee

    horizon = today + dt.timedelta(days=3)
    created = 0
    for emp in Employee.query.filter_by(is_active=True).all():
        if not emp.birth_date:
            continue
        try:
            this_year = dt.date(today.year, emp.birth_date.month, emp.birth_date.day)
        except ValueError:
            this_year = dt.date(today.year, 2, 28)
        if today <= this_year <= horizon and enabled_for(user_id, "birthday.reminder"):
            when = "сегодня" if this_year == today else this_year.strftime("%d.%m")
            db.session.add(Notification(
                user_id=user_id, type="birthday.reminder",
                title=f"🎂 {emp.full_name}",
                body=f"День рождения {when} (исполняется {this_year.year - emp.birth_date.year})",
            ))
            created += 1
    row.last_birthday_digest = today
    db.session.commit()
    return created

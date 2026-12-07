"""Сервис уведомлений (адаптация notification_service todo-planner).

Каталог типов с дефолтами; учитываются per-user настройки получателя.

Хранение настроек (NotificationSettings.settings) — плоский словарь:
  * ключи типов уведомлений — {тип: bool} (формат прежний, не меняем);
  * зарезервированные ключи quietHours (объект) и reminderDays (число).
Старые строки без новых ключей читаются со значениями по умолчанию.
"""

import datetime as dt
import re

from app.extensions import db
from app.models import Notification, NotificationSettings, User

CATALOGUE = {
    "news.published": {"label": "Новые извещения", "default": True},
    "document.published": {"label": "Новые документы", "default": True},
    "correspondence.registered": {"label": "Новые записи корреспонденции", "default": True},
    "birthday.reminder": {"label": "Дни рождения (за 3 дня)", "default": True},
    "sync.changed": {"label": "Изменения из внешнего источника", "default": True},
}

# Зарезервированные ключи настроек (рядом с ключами типов в одном словаре).
KEY_QUIET_HOURS = "quietHours"
KEY_REMINDER_DAYS = "reminderDays"

DEFAULT_QUIET_HOURS = {"enabled": False, "from": "22:00", "to": "08:00"}
DEFAULT_REMINDER_DAYS = 3
REMINDER_DAYS_MIN = 1
REMINDER_DAYS_MAX = 14

# Время тихих часов: 24 часа, HH:MM.
TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
# Целое число (со знаком допускается) — для порога напоминаний.
INT_RE = re.compile(r"^[+-]?\d+$")


class SettingsError(ValueError):
    """Некорректные настройки: сообщение показывается пользователю."""


def _plural_days(days: int) -> str:
    """Число дней с правильным окончанием: 1 день, 2 дня, 5 дней."""
    if days % 10 == 1 and days % 100 != 11:
        return f"{days} день"
    if 2 <= days % 10 <= 4 and not 12 <= days % 100 <= 14:
        return f"{days} дня"
    return f"{days} дней"


def default_settings() -> dict:
    """Настройки по умолчанию: типы из каталога, тихие часы, порог."""
    return {
        "types": {k: v["default"] for k, v in CATALOGUE.items()},
        "quietHours": dict(DEFAULT_QUIET_HOURS),
        "reminderDays": DEFAULT_REMINDER_DAYS,
    }


def _stored(user_id: int) -> dict:
    """Сохранённый словарь настроек пользователя (пустой, если строки нет)."""
    row = db.session.get(NotificationSettings, user_id)
    return dict(row.settings or {}) if row is not None else {}


def get_types(user_id: int) -> dict:
    """Флаги типов уведомлений пользователя: {тип: bool}."""
    stored = _stored(user_id)
    return {k: bool(stored.get(k, v["default"])) for k, v in CATALOGUE.items()}


def get_quiet_hours(user_id: int) -> dict:
    """Тихие часы пользователя: {enabled, from, to}."""
    stored = _stored(user_id)
    quiet = dict(DEFAULT_QUIET_HOURS)
    raw = stored.get(KEY_QUIET_HOURS)
    if isinstance(raw, dict):
        quiet["enabled"] = bool(raw.get("enabled", DEFAULT_QUIET_HOURS["enabled"]))
        for key in ("from", "to"):
            value = raw.get(key)
            if isinstance(value, str) and TIME_RE.match(value):
                quiet[key] = value
    return quiet


def get_reminder_days(user_id: int) -> int:
    """Порог напоминаний о днях рождения (по умолчанию — 3 дня)."""
    stored = _stored(user_id)
    value = stored.get(KEY_REMINDER_DAYS, DEFAULT_REMINDER_DAYS)
    if isinstance(value, bool):
        return DEFAULT_REMINDER_DAYS
    try:
        days = int(value)
    except (TypeError, ValueError):
        return DEFAULT_REMINDER_DAYS
    if days < REMINDER_DAYS_MIN or days > REMINDER_DAYS_MAX:
        return DEFAULT_REMINDER_DAYS
    return days


def get_settings(user_id: int) -> dict:
    """Полные настройки пользователя: {types, quietHours, reminderDays}."""
    return {
        "types": get_types(user_id),
        "quietHours": get_quiet_hours(user_id),
        "reminderDays": get_reminder_days(user_id),
    }


def enabled_for(user_id: int, type_: str) -> bool:
    return get_types(user_id).get(type_, False)


def catalogue_for(user_id: int) -> list[dict]:
    """Каталог типов с подписями; подпись напоминаний учитывает порог."""
    days = get_reminder_days(user_id)
    items = []
    for key, item in CATALOGUE.items():
        label = item["label"]
        if key == "birthday.reminder":
            label = f"Дни рождения (за {_plural_days(days)})"
        items.append({"type": key, "label": label, "default": item["default"]})
    return items


def _parse_time(value, field: str) -> str:
    """Время в формате HH:MM (24 часа); иначе — понятная ошибка."""
    if not isinstance(value, str) or not TIME_RE.match(value.strip()):
        raise SettingsError(
            f"Время тихих часов «{field}» должно быть в формате HH:MM (24 часа)"
        )
    return value.strip()


def _parse_reminder_days(value) -> int:
    """Порог напоминаний — целое число от 1 до 14."""
    if isinstance(value, bool):
        raise SettingsError(
            f"Порог напоминаний должен быть целым числом от "
            f"{REMINDER_DAYS_MIN} до {REMINDER_DAYS_MAX} дней"
        )
    if isinstance(value, int):
        days = value
    elif isinstance(value, float):
        if not value.is_integer():
            raise SettingsError(
                f"Порог напоминаний должен быть целым числом от "
                f"{REMINDER_DAYS_MIN} до {REMINDER_DAYS_MAX} дней"
            )
        days = int(value)
    elif isinstance(value, str) and INT_RE.match(value.strip()):
        days = int(value.strip())
    else:
        raise SettingsError(
            f"Порог напоминаний должен быть целым числом от "
            f"{REMINDER_DAYS_MIN} до {REMINDER_DAYS_MAX} дней"
        )
    if days < REMINDER_DAYS_MIN or days > REMINDER_DAYS_MAX:
        raise SettingsError(
            f"Порог напоминаний должен быть от {REMINDER_DAYS_MIN} "
            f"до {REMINDER_DAYS_MAX} дней"
        )
    return days


def save_settings(user_id: int, settings: dict) -> dict:
    """Сохранить настройки пользователя и вернуть их полностью.

    Принимает новую форму {types, quietHours, reminderDays} — можно
    частично — и прежнюю плоскую {тип: bool}. Некорректные значения
    → SettingsError с понятным сообщением.
    """
    if not isinstance(settings, dict):
        raise SettingsError("Настройки должны быть объектом")

    types_patch = settings.get("types")
    if types_patch is not None and not isinstance(types_patch, dict):
        raise SettingsError("Типы уведомлений должны быть объектом")

    # Прежняя плоская форма: {тип: bool} в корне запроса.
    legacy = {k: v for k, v in settings.items() if k in CATALOGUE}

    quiet = get_quiet_hours(user_id)
    quiet_patch = settings.get(KEY_QUIET_HOURS)
    if quiet_patch is not None:
        if not isinstance(quiet_patch, dict):
            raise SettingsError(
                "Тихие часы должны быть объектом с полями enabled, from и to"
            )
        if "enabled" in quiet_patch:
            quiet["enabled"] = bool(quiet_patch["enabled"])
        for key in ("from", "to"):
            if key in quiet_patch:
                quiet[key] = _parse_time(quiet_patch[key], key)
        if quiet["from"] == quiet["to"]:
            raise SettingsError("Начало и конец тихих часов не должны совпадать")

    days = get_reminder_days(user_id)
    if settings.get(KEY_REMINDER_DAYS) is not None:
        days = _parse_reminder_days(settings[KEY_REMINDER_DAYS])

    row = db.session.get(NotificationSettings, user_id)
    if row is None:
        row = NotificationSettings(user_id=user_id, settings={})
        db.session.add(row)
    merged = {k: v for k, v in (row.settings or {}).items()
              if k not in (KEY_QUIET_HOURS, KEY_REMINDER_DAYS)}
    for key, value in legacy.items():
        merged[key] = bool(value)
    for key, value in (types_patch or {}).items():
        if key in CATALOGUE:
            merged[key] = bool(value)
    merged[KEY_QUIET_HOURS] = quiet
    merged[KEY_REMINDER_DAYS] = days
    row.settings = merged
    db.session.commit()
    return get_settings(user_id)


def notify(recipients, type_: str, title: str, body: str = "",
           link: str | None = None) -> int:
    """Уведомить пользователей с учётом их настроек; возвращает число созданных.

    link — путь раздела портала, куда ведёт уведомление (может быть пустым).
    """
    created = 0
    for user in recipients:
        if not user.is_active:
            continue
        if not enabled_for(user.id, type_):
            continue
        db.session.add(Notification(user_id=user.id, type=type_,
                                    title=title[:200], body=body,
                                    link=(link[:255] if link else None)))
        created += 1
    if created:
        db.session.commit()
    return created


def notify_all(type_: str, title: str, body: str = "",
               link: str | None = None) -> int:
    return notify(User.query.filter_by(is_active=True).all(), type_, title, body,
                  link=link)


def notify_capability_holders(type_: str, title: str, body: str = "",
                               capability: str = "", link: str | None = None,
                               exclude_user_id: int | None = None) -> int:
    """Уведомить активных пользователей с полномочием (автор исключается)."""
    from app.services.permission_service import user_has_capability

    recipients = [
        user for user in User.query.filter_by(is_active=True).all()
        if user_has_capability(user, capability)
        and (exclude_user_id is None or user.id != exclude_user_id)
    ]
    return notify(recipients, type_, title, body, link=link)


# Вкладка «Синхронизация» в администрировании (вкладки выбираются
# параметром ?tab=, см. src/views/AdminView.vue).
SYNC_LINK = "/admin?tab=sync"


def _sync_source_title(source: str) -> str:
    """Название источника синхронизации для уведомления."""
    from app.sync.sources import source_by_name
    from app.sync.types import SOURCE_ALL, SOURCE_RECONCILE

    if source == SOURCE_ALL:
        return "все источники"
    if source == SOURCE_RECONCILE:
        return "сверка списков"
    spec = source_by_name(source or "")
    return spec.title if spec is not None else (source or "источник")


def notify_sync_result(run, *, capability: str = "integrations.manage") -> int:
    """Уведомление о результате запуска синхронизации — одно на запуск.

    Получатели — активные пользователи с полномочием ``capability``
    (по умолчанию «Интеграции»): только им виден журнал синхронизации.
    Пустой запуск — ни одного создания, обновления или конфликта — не
    уведомляет никого: тихий запуск не шумит.

    ``run`` — запись запуска (``SyncRun``). Возвращает число созданных
    уведомлений.
    """
    created = int(getattr(run, "created", 0) or 0)
    updated = int(getattr(run, "updated", 0) or 0)
    conflicts = int(getattr(run, "conflicts", 0) or 0)
    if not (created or updated or conflicts):
        return 0
    title = f"Синхронизация: {_sync_source_title(getattr(run, 'source', '') or '')}"
    body = f"Создано {created}, обновлено {updated}, конфликтов {conflicts}"
    if conflicts:
        body += f". Требуют решения: {conflicts}"
    body += "."
    return notify_capability_holders("sync.changed", title, body,
                                     capability=capability, link=SYNC_LINK)


def generate_birthday_digest(user_id: int) -> int:
    """Ленивая генерация: раз в сутки — напоминания о др. коллег.

    Горизонт напоминания задаёт сам пользователь (reminderDays,
    по умолчанию 3 дня).
    """
    row = db.session.get(NotificationSettings, user_id)
    if row is None:
        row = NotificationSettings(user_id=user_id, settings={})
        db.session.add(row)
        db.session.flush()
    today = dt.date.today()
    if row.last_birthday_digest == today:
        return 0
    from app.models import Employee

    days = get_reminder_days(user_id)
    horizon = today + dt.timedelta(days=days)
    enabled = enabled_for(user_id, "birthday.reminder")
    created = 0
    for emp in Employee.query.filter_by(is_active=True).all():
        if not emp.birth_date:
            continue
        try:
            this_year = dt.date(today.year, emp.birth_date.month, emp.birth_date.day)
        except ValueError:
            this_year = dt.date(today.year, 2, 28)
        if today <= this_year <= horizon and enabled:
            when = "сегодня" if this_year == today else this_year.strftime("%d.%m")
            db.session.add(Notification(
                user_id=user_id, type="birthday.reminder",
                title=f"🎂 {emp.full_name}",
                body=(f"День рождения {when} "
                      f"(исполняется {this_year.year - emp.birth_date.year}). "
                      f"Напоминаем за {_plural_days(days)}."),
            ))
            created += 1
    row.last_birthday_digest = today
    db.session.commit()
    return created

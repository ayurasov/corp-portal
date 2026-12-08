"""Настройки приложения: key-value с валидацией (паттерн settings из todo-planner)."""

import os
import re
import shutil
import time

from flask import current_app, jsonify, request
from sqlalchemy import inspect

from app.extensions import db
from app.models import SystemSetting
from app.services.permission_service import require_capability
from app.settings import settings_bp

# Значения по умолчанию; org_name — runtime-параметр продукта
# (не привязан к конкретной компании, не требует пересборки фронта).
DEFAULTS = {
    "org_name": "Компания",
    "home_greeting": "Новости и быстрый доступ к разделам портала",
    "announcements_page_size": "20",
    "session_lifetime_hours": "12",
    "documents_upload_enabled": "true",
    "module_employees": "true",
    "module_documents": "true",
    "module_policies": "true",
    "module_duties": "true",
    # предельная глубина дерева отделов (релиз 1.8.0): уровень корня — 1
    "org_max_depth": "10",
}

ENUM_KEYS = {}
BOOLEAN_KEYS = {
    "documents_upload_enabled", "module_employees", "module_documents",
    "module_policies", "module_duties",
}
NON_NEGATIVE_INTEGER_KEYS = {"announcements_page_size", "session_lifetime_hours"}
STRING_KEYS = {"org_name", "home_greeting"}
# Параметры со своим диапазоном: {ключ: (минимум, максимум)}.
RANGED_INTEGER_KEYS = {"org_max_depth": (2, 30)}


def get_setting(key: str, default=None) -> str | None:
    row = db.session.get(SystemSetting, key)
    if row is not None and row.value is not None:
        return row.value
    return DEFAULTS.get(key, default)


def get_all_settings() -> dict:
    stored = {row.key: row.value for row in SystemSetting.query.all()}
    result = dict(DEFAULTS)
    result.update({k: v for k, v in stored.items() if v is not None})
    return result


def is_module_enabled(key: str) -> bool:
    return get_setting(key, "true") == "true"


@settings_bp.route("", methods=["GET"])
def read_settings():
    """Текущие настройки — любому аутентифицированному (как в todo-planner)."""
    from app.auth.security import login_required  # локальный импорт во избежание цикла

    return login_required(_read_settings_impl)()


def _read_settings_impl():
    return jsonify(settings=get_all_settings())


@settings_bp.route("/public", methods=["GET"])
def public_settings():
    """Публичное подмножество для экрана входа (без аутентификации)."""
    return jsonify(orgName=get_setting("org_name"))


@settings_bp.route("", methods=["PATCH"])
@require_capability("settings.manage")
def update_settings():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or not data:
        return jsonify(error="invalid_request", message="Некорректное тело запроса"), 400
    errors = []
    for key, value in data.items():
        if key in BOOLEAN_KEYS:
            value = "true" if value in (True, "true", 1) else "false"
        elif key in NON_NEGATIVE_INTEGER_KEYS:
            try:
                value = str(max(1, min(100, int(value))))
            except (TypeError, ValueError):
                errors.append(f"{key}: ожидается число")
                continue
        elif key in RANGED_INTEGER_KEYS:
            low, high = RANGED_INTEGER_KEYS[key]
            try:
                number = int(value)
            except (TypeError, ValueError):
                errors.append(f"{key}: ожидается целое число")
                continue
            if not (low <= number <= high):
                errors.append(f"{key}: допустимое значение от {low} до {high}")
                continue
            value = str(number)
        elif key in STRING_KEYS:
            value = str(value)[:200].strip()
            if key == "org_name" and not value:
                errors.append("org_name: не может быть пустым")
                continue
        elif key in ENUM_KEYS:
            if str(value) not in ENUM_KEYS[key]:
                errors.append(f"{key}: недопустимое значение")
                continue
        else:
            errors.append(f"{key}: неизвестный параметр")
            continue
        row = db.session.get(SystemSetting, key)
        if row is None:
            row = SystemSetting(key=key, value=value)
            db.session.add(row)
        else:
            row.value = value
    if errors:
        db.session.rollback()
        return jsonify(error="invalid_request", message="; ".join(errors)), 400
    db.session.commit()
    from app.services import audit

    audit.log("settings.updated", "settings", None, details=data)
    return jsonify(settings=get_all_settings())


# ---------------------------------------------------------------- проверка здоровья системы

# Обязательные таблицы: без них портал не работает.
HEALTH_REQUIRED_TABLES = ("users", "employees", "departments", "positions",
                          "system_settings", "entity_history_entries")
# Порог свободного места на диске — 1 ГБ.
DISK_FREE_MIN_BYTES = 1024 ** 3
# Порог времени ответа БД — 1000 мс.
DB_RESPONSE_MAX_MS = 1000
_VERSION_HEADER = re.compile(r"^##\s+\[([^\]]+)\]")


def _app_version() -> str:
    """Версия приложения: заголовок последнего релиза в RELEASES.md."""
    path = os.path.join(current_app.root_path, "..", "RELEASES.md")
    if not os.path.isfile(path):
        path = os.path.join(current_app.root_path, "RELEASES.md")
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                match = _VERSION_HEADER.match(line)
                if match:
                    return match.group(1)
    except OSError:
        pass
    return "unknown"


def _disk_path() -> str:
    """Каталог с данными: файл БД, иначе рабочий каталог приложения."""
    url = db.engine.url
    name = url.database
    if name and url.get_backend_name() == "sqlite" and name != ":memory:":
        return os.path.dirname(os.path.abspath(name)) or os.getcwd()
    instance = getattr(current_app, "instance_path", None)
    if instance and os.path.isdir(instance):
        return instance
    return os.getcwd()


def _check_database():
    """(доступна ли БД, описание, время ответа в мс)."""
    started = time.perf_counter()
    try:
        db.session.execute(db.text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 — проверка не должна ронять запрос
        db.session.rollback()
        return False, f"База данных недоступна: {type(exc).__name__}", None
    return True, "База данных отвечает", (time.perf_counter() - started) * 1000


def _check_migrations():
    """(в порядке ли схема, описание) — по таблице alembic_version."""
    try:
        rows = db.session.execute(db.text("SELECT version_num FROM alembic_version")).fetchall()
    except Exception:  # noqa: BLE001 — таблицы может не быть вовсе
        db.session.rollback()
        return False, "Таблица alembic_version отсутствует: состояние схемы не отслеживается миграциями"
    versions = sorted({str(row[0]) for row in rows if row and row[0]})
    if not versions:
        return False, "В таблице alembic_version нет ни одной версии"
    return True, "Версия схемы: " + ", ".join(versions)


def _check_tables():
    """(на месте ли обязательные таблицы, описание)."""
    try:
        present = set(inspect(db.engine).get_table_names())
    except Exception as exc:  # noqa: BLE001
        return False, f"Не удалось получить список таблиц: {type(exc).__name__}"
    missing = [name for name in HEALTH_REQUIRED_TABLES if name not in present]
    if missing:
        return False, "Нет обязательных таблиц: " + ", ".join(missing)
    return True, f"Все обязательные таблицы на месте ({len(HEALTH_REQUIRED_TABLES)})"


def _check_disk():
    """(достаточно ли места, описание) — по файловой системе с данными."""
    path = _disk_path()
    try:
        usage = shutil.disk_usage(path)
    except OSError as exc:
        return False, f"Не удалось определить свободное место: {type(exc).__name__}"
    free_gb = usage.free / (1024 ** 3)
    return usage.free >= DISK_FREE_MIN_BYTES, f"Свободно {free_gb:.1f} ГБ (порог 1 ГБ)"


@require_capability("health.view")
def system_health_view():
    """Состояние системы: администратор и сотрудник с полномочием health.view.

    В ответе только факт прохождения проверки и безопасные подробности:
    строки подключения, секреты и пароли не выводятся.
    """
    database_ok, database_detail, elapsed_ms = _check_database()
    checks = [
        {"name": "database", "ok": database_ok, "detail": database_detail},
        {
            "name": "database_response_time",
            "ok": elapsed_ms is not None and elapsed_ms <= DB_RESPONSE_MAX_MS,
            "detail": (f"{elapsed_ms:.0f} мс (порог {DB_RESPONSE_MAX_MS} мс)"
                       if elapsed_ms is not None else "Ответ не получен"),
        },
    ]
    for name, check in (("migrations", _check_migrations), ("tables", _check_tables),
                        ("disk_space", _check_disk)):
        ok, detail = check()
        checks.append({"name": name, "ok": ok, "detail": detail})
    status = "ok" if all(check["ok"] for check in checks) else "degraded"
    return jsonify(status=status, version=_app_version(), checks=checks)


@settings_bp.record_once
def _register_system_health_route(state):
    """Правило /api/system/health живёт вне префикса blueprint (/api/settings)."""
    state.app.add_url_rule("/api/system/health", endpoint="settings.system_health",
                           view_func=system_health_view, methods=["GET"])

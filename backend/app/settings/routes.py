"""Настройки приложения: key-value с валидацией (паттерн settings из todo-planner)."""

from flask import jsonify, request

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
}

ENUM_KEYS = {}
BOOLEAN_KEYS = {
    "documents_upload_enabled", "module_employees", "module_documents",
    "module_policies", "module_duties",
}
NON_NEGATIVE_INTEGER_KEYS = {"announcements_page_size", "session_lifetime_hours"}
STRING_KEYS = {"org_name", "home_greeting"}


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

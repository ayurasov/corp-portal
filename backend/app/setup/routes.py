"""Мастер первого запуска (фаза 14, v1.0.0).

Продукт не привязан к конкретной компании: при первом старте с пустой базой
мастер задаёт название организации и создаёт администратора. Пока пользователь
не создан, API мастера открыт; после — намертво закрыт (403). LDAP остаётся
настройкой развёртывания (env): мастер лишь показывает, включён ли вход по домену.
"""

import re

from flask import jsonify, request

from app.extensions import db
from app.models import SystemSetting, User
from app.services import corporate_auth

from . import setup_bp


def _is_configured() -> bool:
    return User.query.first() is not None


def _password_policy_error(password: str) -> str | None:
    """Минимум 8 символов и 3 из 4 классов — как при смене пароля."""
    classes = sum([
        bool(re.search(r"[a-zа-яё]", password)),
        bool(re.search(r"[A-ZА-ЯЁ]", password)),
        bool(password.isdigit()),
        bool(re.search(r"[^a-zA-Zа-яА-ЯёЁ0-9]", password)),
    ])
    if len(password) < 8 or classes < 3:
        return "Пароль слишком простой: минимум 8 символов, буквы разных регистров, цифры или спецсимволы (3 из 4)"
    return None


@setup_bp.route("/status", methods=["GET"])
def setup_status():
    from app.settings.routes import get_setting

    return jsonify(
        configured=_is_configured(),
        orgName=get_setting("org_name"),
        ldapEnabled=corporate_auth.is_enabled(),
        ldapLoginHint=corporate_auth.login_hint(),
    )


@setup_bp.route("/wizard", methods=["POST"])
def setup_wizard():
    if _is_configured():
        return jsonify(error="already_configured",
                       message="Первичная настройка уже выполнена"), 403

    data = request.get_json(silent=True) or {}
    org_name = (data.get("orgName") or "").strip()
    login = (data.get("adminLogin") or "").strip().lower()
    email = (data.get("adminEmail") or "").strip().lower()
    password = data.get("adminPassword") or ""

    errors = {}
    if not org_name or len(org_name) > 120:
        errors["orgName"] = "Название организации: от 1 до 120 символов"
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,63}", login):
        errors["adminLogin"] = "Логин: 3–64 символа, латиница, цифры, точка, дефис, подчёркивание"
    if email and ("@" not in email or len(email) > 160):
        errors["adminEmail"] = "Некорректный email"
    policy = _password_policy_error(password)
    if policy:
        errors["adminPassword"] = policy
    if errors:
        return jsonify(error="invalid_request", message="Проверьте поля", errors=errors), 400

    db.session.add(SystemSetting(key="org_name", value=org_name))
    admin = User(login=login, email=email or None,
                 display_name=data.get("adminName") or "Администратор",
                 role="admin", is_active=True)
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()
    return jsonify(message="setup_completed", orgName=org_name), 201

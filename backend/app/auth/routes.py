"""Аутентификация: cookie-сессии + CSRF + rate limit (переиспользовано из todo-planner).

Источник аутентификации задаётся полем User.auth_source: 'local' сейчас,
'ldap' — задел под домен bps (AD) для будущей интеграции.
"""

from flask import current_app, jsonify, request, session
from flask_wtf.csrf import generate_csrf
from pydantic import BaseModel, Field, ValidationError
from werkzeug.security import check_password_hash

from app.auth import auth_bp
from app.auth.security import current_user_id, login_required
from app.extensions import db, limiter
from app.models import User


class LoginRequestDTO(BaseModel):
    login: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


def _user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "login": user.login,
        "displayName": user.display_name,
        "email": user.email,
        "role": user.role,
        "capabilities": user.capabilities or [],
        "authSource": user.auth_source,
    }


def _auth_error(code: str, message: str, status: int):
    return jsonify(error=code, message=message), status


@auth_bp.route("/csrf", methods=["GET"])
def csrf_token():
    return jsonify(csrfToken=generate_csrf())


@auth_bp.route("/login", methods=["POST"])
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"])
def login(**_kwargs):
    try:
        dto = LoginRequestDTO.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return _auth_error("invalid_request", "Некорректный запрос", 400)

    user = User.query.filter_by(login=dto.login.strip()).first()
    if user is None or not user.is_active or not user.check_password(dto.password):
        return _auth_error("invalid_credentials", "Неверный логин или пароль", 401)

    session.clear()
    session["user_id"] = user.id
    session["is_admin"] = user.role == "admin"
    session.permanent = True
    return jsonify(user=_user_payload(user))


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return "", 204


@auth_bp.route("/me", methods=["GET"])
@login_required
def me():
    user = db.session.get(User, current_user_id())
    if user is None:
        session.clear()
        return _auth_error("auth_required", "Сессия недействительна", 401)
    return jsonify(user=_user_payload(user))


class ChangePasswordDTO(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=200)
    newPassword: str = Field(min_length=8, max_length=200)


@auth_bp.route("/change-password", methods=["POST"])
@login_required
def change_password():
    try:
        dto = ChangePasswordDTO.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return _auth_error("invalid_request", "Некорректный запрос", 400)

    user = db.session.get(User, current_user_id())
    if user.auth_source != "local" or not user.check_password(dto.currentPassword):
        return _auth_error("invalid_credentials", "Текущий пароль неверен", 401)
    user.set_password(dto.newPassword)
    db.session.commit()
    return "", 204

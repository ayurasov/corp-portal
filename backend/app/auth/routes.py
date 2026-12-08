"""Аутентификация: cookie-сессии + CSRF + rate limit (переиспользовано из todo-planner).

Источник аутентификации задаётся полем User.auth_source: 'local' сейчас,
'ldap' — задел под домен bps (AD) для будущей интеграции.
"""

import re

from flask import current_app, jsonify, request, session
from flask_wtf.csrf import generate_csrf
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func

from app.auth import auth_bp
from app.auth.security import current_user_id, login_required
from app.extensions import db, limiter
from app.models import User
from app.services import audit, corporate_auth


class LoginRequestDTO(BaseModel):
    login: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


def _user_payload(user: User) -> dict:
    """Данные пользователя для клиента: профиль, настройки и карточка сотрудника.

    Данные сотрудника отдаются те же, что и в реестре сотрудников
    (app/portal/routes.py): должность, подразделение, руководитель, телефон
    и адрес фото (/api/photos/<id>.jpg — только при наличии файла фото).
    """
    payload = {
        "id": user.id,
        "login": user.login,
        "displayName": user.display_name,
        "email": user.email,
        "role": user.role,
        "capabilities": user.capabilities or [],
        "authSource": user.auth_source,
        # что видит руководитель: direct — прямые подчинённые, branch — ветка
        "visibilityScope": user.visibility_scope,
        # настройки пользователя (тема, плотность, размер страницы)
        "preferences": user.preferences or {},
        "employeeId": user.employee_id,
    }
    employee = user.employee
    if employee is not None:
        payload.update({
            "employeeId": employee.id,
            "position": employee.position.name if employee.position else None,
            # подразделение отдаём и по названию, и по идентификатору: названия
            # одинаковых отделов в разных ветках совпадают (релиз 1.8.0)
            "department": employee.department.name if employee.department else None,
            "departmentId": employee.department_id,
            "managerName": employee.manager.full_name if employee.manager else None,
            "phone": employee.phone,
            "photoUrl": f"/api/photos/{employee.id}.jpg" if employee.photo_file else None,
        })
    return payload


def _auth_error(code: str, message: str, status: int):
    return jsonify(error=code, message=message), status


@auth_bp.route("/csrf", methods=["GET"])
def csrf_token():
    return jsonify(csrfToken=generate_csrf())


@auth_bp.route("/login-hint", methods=["GET"])
def login_hint():
    """Публичная подсказка экрана входа (например, «логин и пароль домена BPS»)."""
    return jsonify(loginHint=corporate_auth.login_hint())


def _sso_serializer():
    from itsdangerous import URLSafeTimedSerializer

    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="cp.sso.v1")


SSO_TOKEN_TTL = 60


@auth_bp.route("/sso-token", methods=["GET"])
@login_required
@limiter.limit("30 per minute")
def sso_token():
    """Одноразовый SSO-токен для перехода в продукты линейки (60 секунд).

    Продукт валидирует его на портале: POST /api/integrations/v1/sso/validate
    (скоуп sso.verify) и входит от имени возвращённого пользователя.
    """
    user = db.session.get(User, current_user_id())
    token = _sso_serializer().dumps({
        "login": user.login,
        "displayName": user.display_name,
        "email": user.email,
        "role": user.role,
    })
    return jsonify(token=token, expiresInSeconds=SSO_TOKEN_TTL)


def _find_local(login_value):
    """Учётная запись по логину; если введён email — по email без учёта регистра."""
    user = User.query.filter_by(login=login_value).first()
    if user is None and "@" in login_value:
        matches = User.query.filter(func.lower(User.email) == login_value.lower()).all()
        user = matches[0] if len(matches) == 1 else None
    return user


def _authenticate(login_value, password):
    """(пользователь, None) или (None, ответ-ошибка): сначала каталог домена
    (если включён), затем локальный пароль — как corporate_auth в todo-planner."""
    try:
        directory_user = corporate_auth.authenticate_with_directory(login_value, password)
    except corporate_auth.DirectoryUnavailable:
        directory_user = None
        directory_unavailable = True
    else:
        directory_unavailable = False

    if directory_user is not None:
        user = corporate_auth.find_or_create_user(directory_user)
        if user is not None:
            if not user.is_active:
                return None, _auth_error("no_account", "Учётная запись отключена — обратитесь к администратору", 403)
            db.session.commit()
            return user, None
        return None, _auth_error("no_account", "Учётной записи в системе нет — обратитесь к администратору", 403)

    local = _find_local(login_value)
    if local is not None and local.auth_source != corporate_auth.SOURCE_LDAP and \
            local.password_hash and local.check_password(password):
        if not local.is_active:
            return None, _auth_error("no_account", "Учётная запись отключена — обратитесь к администратору", 403)
        return local, None

    if directory_unavailable and local is not None and local.auth_source == corporate_auth.SOURCE_LDAP:
        return None, _auth_error("directory_unavailable",
                                 "Сервер домена не отвечает — попробуйте войти позже", 503)
    return None, _auth_error("invalid_credentials", "Неверный логин или пароль", 401)


@auth_bp.route("/login", methods=["POST"])
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"])
def login(**_kwargs):
    try:
        dto = LoginRequestDTO.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return _auth_error("invalid_request", "Некорректный запрос", 400)

    user, error = _authenticate(dto.login.strip(), dto.password)
    if error is not None:
        return error

    # время жизни сессии — настраивается (часы)
    from datetime import timedelta

    from app.settings.routes import get_setting

    try:
        hours = max(1, min(int(get_setting("session_lifetime_hours", "12")), 24 * 30))
    except (TypeError, ValueError):
        hours = 12
    session.clear()
    session["user_id"] = user.id
    session["login"] = user.login
    session["is_admin"] = user.role == "admin"
    session.permanent = True
    current_app.permanent_session_lifetime = timedelta(hours=hours)
    audit.log("auth.login", "user", user.id, details={"login": user.login})
    return jsonify(user=_user_payload(user), loginHint=corporate_auth.login_hint())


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


def _password_policy_error(password: str) -> str | None:
    """Минимум 8 символов и 3 из 4 классов символов."""
    classes = sum([
        bool(re.search(r"[a-zа-яё]", password)),
        bool(re.search(r"[A-ZА-ЯЁ]", password)),
        bool(password.isdigit()),
        bool(re.search(r"[^a-zA-Zа-яА-ЯёЁ0-9]", password)),
    ])
    if classes < 3:
        return "Пароль слишком простой: используйте буквы разных регистров, цифры или спецсимволы (минимум 3 из 4)"
    return None


@auth_bp.route("/change-password", methods=["POST"])
@login_required
def change_password():
    try:
        dto = ChangePasswordDTO.model_validate(request.get_json(silent=True) or {})
    except ValidationError:
        return _auth_error("invalid_request", "Некорректный запрос", 400)

    user = db.session.get(User, current_user_id())
    if user.auth_source == "ldap":
        return _auth_error("directory_managed",
                           "Пароль управляется доменом — смените его средствами домена", 400)
    if not user.check_password(dto.currentPassword):
        return _auth_error("invalid_credentials", "Текущий пароль неверен", 401)
    policy_error = _password_policy_error(dto.newPassword)
    if policy_error:
        return _auth_error("weak_password", policy_error, 400)
    user.set_password(dto.newPassword)
    db.session.commit()
    audit.log("auth.password_changed", "user", user.id)
    return "", 204

"""Middleware аутентификации для cookie-сессий (подход todo-planner)."""

from functools import wraps

from flask import jsonify, session


def current_user_id():
    return session.get("user_id")


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if current_user_id() is None:
            return jsonify(error="auth_required", message="Требуется авторизация"), 401
        return fn(*args, **kwargs)

    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if current_user_id() is None:
            return jsonify(error="auth_required", message="Требуется авторизация"), 401
        if not session.get("is_admin", False):
            return jsonify(error="permission_denied", message="Недостаточно прав"), 403
        return fn(*args, **kwargs)

    return wrapper

"""Конфигурация corp-portal — подход переиспользован из todo-planner."""

import os


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///corp_portal.db"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Cookie-сессии на стороне сервера (как в todo-planner)
    SESSION_TYPE = os.environ.get("SESSION_TYPE", "filesystem")
    SESSION_FILE_DIR = os.environ.get("SESSION_FILE_DIR", "instance/sessions")
    SESSION_COOKIE_SAMESITE = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false") == "true"
    SESSION_COOKIE_HTTPONLY = True

    # CSRF: токен передаётся фронтендом в заголовке X-CSRF-Token
    WTF_CSRF_ENABLED = True
    WTF_CSRF_HEADERS = ["X-CSRF-Token"]
    WTF_CSRF_CHECK_DEFAULT = False

    # Rate limit на login — защита от brute-force
    LOGIN_RATE_LIMIT = os.environ.get("LOGIN_RATE_LIMIT", "10 per minute;50 per hour")

    # Bootstrap-администратор для первого запуска стенда
    BOOTSTRAP_ADMIN_PASSWORD = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    BOOTSTRAP_USER_PASSWORD = os.environ.get("BOOTSTRAP_USER_PASSWORD", "")

    FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5174")

    # Фото сотрудников (ПДн): файлы в PHOTOS_DIR, раздаются только аутентифицированным
    PHOTOS_DIR = os.environ.get("PHOTOS_DIR", "instance/photos")

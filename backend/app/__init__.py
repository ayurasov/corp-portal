"""Фабрика приложения corp-portal (подход todo-planner).

Схема БД управляется Alembic (scripts/migrate_on_start.py при старте контейнера,
AUTO_MIGRATE). Фабрика таблицы не создаёт; для тестов/dev — bootstrap_database().
"""

import os

from flask import Flask, jsonify, request

from app.config import Config


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    if isinstance(config_object, dict):
        app.config.update(config_object)
    else:
        app.config.from_object(config_object)

    os.makedirs(app.config["SESSION_FILE_DIR"], exist_ok=True)

    from app import models  # noqa: F401
    from app.extensions import csrf, db, limiter, session_ext

    db.init_app(app)
    session_ext.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    _register_blueprints(app)
    _register_open_api_guards(app)
    _register_error_handlers(app)

    # Тесты и dev без Alembic: создаём схему и сидируем явно.
    if app.config.get("AUTO_CREATE"):
        bootstrap_database(app)

    return app


def bootstrap_database(app: Flask) -> None:
    """Создание схемы + демо-сид (тесты, локальная разработка на SQLite)."""
    with app.app_context():
        from app.extensions import db

        db.create_all()
        from app.seed import seed_if_empty

        seed_if_empty()


def _register_blueprints(app: Flask) -> None:
    from app.auth import auth_bp
    from app.calendar import calendar_bp
    from app.correspondence import correspondence_bp
    from app.documents import documents_bp
    from app.history import history_bp
    from app.integrations import integrations_bp, integrations_v1_bp
    from app.notifications import notifications_bp
    from app.portal import portal_bp
    from app.preferences import preferences_bp
    from app.registries import registries_bp
    from app.settings import settings_bp
    from app.setup import setup_bp
    from app.sync import sync_bp
    from app.users import users_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(portal_bp)
    app.register_blueprint(documents_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(integrations_bp)
    app.register_blueprint(integrations_v1_bp)
    app.register_blueprint(correspondence_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(setup_bp)
    app.register_blueprint(preferences_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(registries_bp)
    app.register_blueprint(sync_bp)


def _register_open_api_guards(app: Flask) -> None:
    """Открытый API v1: без CSRF и без кэширования (v1.7.1).

    CSRF не применяется — запросы идут по Bearer-ключу, сессии у них нет.
    Ответы не кэшируются: состав организации и отпуска меняются, а ключ мог
    быть отозван, и прокси не должен отдавать вчерашний ответ по старому ключу.
    """
    from app.extensions import csrf
    from app.integrations import integrations_v1_bp

    csrf.exempt(integrations_v1_bp)

    @app.after_request
    def no_store_for_open_api(response):
        if request.path.startswith("/api/integrations/v1/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def _register_error_handlers(app: Flask) -> None:
    from flask_wtf.csrf import CSRFError

    # Стабильный формат ошибки {"error": <code>, "message": <text>} — как в todo-planner
    @app.errorhandler(404)
    def not_found(_e):
        return jsonify(error="not_found", message="Ресурс не найден"), 404

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return jsonify(error="csrf_error", message="Недействительный CSRF-токен"), 400

"""Общие фикстуры тестов бэкенда.

До v1.6.0 фикстуры `app`/`client` были скопированы в восемь тестовых файлов.
Здесь они описаны один раз; файлы, где фикстура нужна в своём виде, как и
раньше, определяют её локально — локальное определение просто перекрывает
общее.

Помощники `login` и `make_user` импортируются в тестах явно:

    from conftest import login, make_user
"""

import pytest

from app import create_app
from app.extensions import db
from app.models import User


@pytest.fixture()
def app(tmp_path):
    """Приложение на временной SQLite с демо-данными (AUTO_CREATE)."""
    app = create_app({
        "TESTING": True,
        "AUTO_CREATE": True,
        "SECRET_KEY": "test-secret-key",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "SESSION_TYPE": "filesystem",
        "SESSION_FILE_DIR": str(tmp_path / "sessions"),
        "PHOTOS_DIR": str(tmp_path / "photos"),
        "WTF_CSRF_ENABLED": False,
        "LOGIN_RATE_LIMIT": "100 per minute",
    })
    yield app


@pytest.fixture()
def client(app):
    """Тестовый клиент без входа."""
    return app.test_client()


def login(client, login_value="admin", password="admin123"):
    """Вход в тестовый клиент; по умолчанию — администратор стенда."""
    return client.post("/api/auth/login",
                       json={"login": login_value, "password": password})


def make_user(login_value, role="user", capabilities=None, password="user123"):
    """Учётная запись с заданной ролью и полномочиями."""
    user = User(login=login_value, display_name=f"Учётка {login_value}", role=role,
                capabilities=list(capabilities or []), auth_source="local")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user

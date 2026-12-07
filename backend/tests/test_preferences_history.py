"""Тесты серверных настроек пользователя, истории изменений и здоровья системы.

Проверяем:
  * чтение и слияние настроек (чужие ключи не затираются, чужие настройки не видны);
  * запись истории через сервис и чтение через API с пагинацией;
  * фильтры общей ленты (тип сущности, автор, период);
  * проверку здоровья системы (статус, состав проверок);
  * запрет доступа для неавторизованного и для недостаточных полномочий.
"""

import datetime as dt
import uuid

import pytest
from flask import session

from app import create_app
from app.extensions import db
from app.models import User
from app.services import history_service


@pytest.fixture()
def app(tmp_path):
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
    return app.test_client()


def _login(client, login="admin", password="admin123"):
    return client.post("/api/auth/login", json={"login": login, "password": password})


def _make_user(app, *, role="user", capabilities=None):
    """Создаёт пользователя с уникальным логином (логины в проекте уникальны)."""
    login = f"user_{uuid.uuid4().hex[:10]}"
    with app.app_context():
        user = User(
            login=login,
            display_name=f"Тестовый пользователь {login}",
            role=role,
            capabilities=list(capabilities or []),
        )
        user.set_password("test-pass-123")
        db.session.add(user)
        db.session.commit()
        return user.id, login


def _record(app, entity_type, entity_id, action, changes=None, *, actor_login="", at=None):
    """Запись в историю через сервис — так же, как это делает backend при мутациях."""
    with app.test_request_context():
        if actor_login:
            session["login"] = actor_login
        entry = history_service.record(entity_type, entity_id, action, changes)
        if at is not None:
            entry.at = at
        db.session.commit()
        return entry.id


# --- серверные настройки пользователя ---

def test_preferences_require_auth(client):
    res = client.get("/api/preferences")
    assert res.status_code == 401
    assert res.get_json()["error"] == "auth_required"

    res = client.patch("/api/preferences", json={"preferences": {"theme": "dark"}})
    assert res.status_code == 401


def test_preferences_read_and_merge(client):
    """PATCH сливает настройки: неуказанные ключи сохраняются."""
    _login(client)

    res = client.get("/api/preferences")
    assert res.status_code == 200
    assert res.get_json() == {"preferences": {}}

    res = client.patch("/api/preferences", json={"preferences": {"theme": "dark", "pageSize": 100}})
    assert res.status_code == 200
    assert res.get_json()["preferences"] == {"theme": "dark", "pageSize": 100}

    res = client.patch("/api/preferences", json={"preferences": {"density": "compact"}})
    assert res.status_code == 200
    assert res.get_json()["preferences"] == {"theme": "dark", "pageSize": 100, "density": "compact"}

    res = client.get("/api/preferences")
    assert res.get_json()["preferences"] == {"theme": "dark", "pageSize": 100, "density": "compact"}


def test_preferences_are_isolated_between_users(app, client):
    """Настройки видны только свои: чужие не читаются и не меняются."""
    other_id, other_login = _make_user(app)
    assert other_id is not None
    _login(client, "admin")
    client.patch("/api/preferences", json={"preferences": {"theme": "dark"}})

    other_client = app.test_client()
    _login(other_client, other_login, "test-pass-123")
    res = other_client.get("/api/preferences")
    assert res.get_json()["preferences"] == {}

    res = other_client.patch("/api/preferences", json={"preferences": {"theme": "light"}})
    assert res.get_json()["preferences"] == {"theme": "light"}

    # Настройки администратора не изменились
    res = client.get("/api/preferences")
    assert res.get_json()["preferences"] == {"theme": "dark"}


def test_preferences_reject_bad_body(client):
    _login(client)

    res = client.patch("/api/preferences", json={"theme": "dark"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"

    res = client.patch("/api/preferences", json={"preferences": "dark"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"

    res = client.patch("/api/preferences", json=["dark"])
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_preferences_reject_large_body(client):
    """Тело больше 32 КБ не принимается."""
    _login(client)
    big = {"preferences": {"blob": "x" * 40_000}}
    res = client.patch("/api/preferences", json=big)
    assert res.status_code == 413
    assert res.get_json()["error"] == "payload_too_large"


# --- история изменений ---

def test_history_entity_requires_auth(client):
    res = client.get("/api/history/entity/employee/42")
    assert res.status_code == 401
    assert res.get_json()["error"] == "auth_required"

    res = client.get("/api/history/activity")
    assert res.status_code == 401


def test_history_entity_paginates_newest_first(app, client):
    """Записи через сервис читаются через API: от новых к старым, с пагинацией."""
    _record(app, "employee", "42", "updated", {"position": {"from": "Инженер", "to": "Ведущий инженер"}},
            actor_login="admin", at=dt.datetime(2026, 1, 10, 9, 0))
    _record(app, "employee", "42", "updated", {"email": {"from": "a@x.ru", "to": "b@x.ru"}},
            actor_login="admin", at=dt.datetime(2026, 1, 11, 9, 0))
    _record(app, "employee", "42", "updated", {"phone": {"from": "111", "to": "222"}},
            actor_login="admin", at=dt.datetime(2026, 1, 12, 9, 0))
    _record(app, "policy", "7", "updated", {"title": {"from": "а", "to": "б"}},
            actor_login="admin", at=dt.datetime(2026, 1, 13, 9, 0))

    _login(client)
    res = client.get("/api/history/entity/employee/42")
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 3
    assert data["page"] == 1
    assert data["perPage"] == 50
    assert data["pages"] == 1
    assert [item["at"] for item in data["items"]] == sorted(
        [item["at"] for item in data["items"]], reverse=True)
    assert data["items"][0]["changes"]["phone"] == {"from": "111", "to": "222"}
    assert data["items"][0]["entityType"] == "employee"
    assert data["items"][0]["entityId"] == "42"

    # Постраничная выдача: на первой странице две последние записи, на второй — одна
    res = client.get("/api/history/entity/employee/42", query_string={"perPage": 2})
    data = res.get_json()
    assert data["total"] == 3
    assert data["perPage"] == 2
    assert data["pages"] == 2
    assert len(data["items"]) == 2
    assert data["items"][0]["changes"] == {"phone": {"from": "111", "to": "222"}}

    res = client.get("/api/history/entity/employee/42", query_string={"perPage": 2, "page": 2})
    data = res.get_json()
    assert data["page"] == 2
    assert len(data["items"]) == 1
    assert data["items"][0]["changes"]["position"] == {"from": "Инженер", "to": "Ведущий инженер"}

    # Чужая сущность — пустая история
    res = client.get("/api/history/entity/employee/999")
    assert res.get_json()["total"] == 0
    assert res.get_json()["items"] == []


def test_history_entity_filters_by_author(app, client):
    """Фильтр по автору (author/actor — логин)."""
    _record(app, "employee", "42", "updated", {"email": {"from": "a", "to": "b"}}, actor_login="admin")
    _record(app, "employee", "42", "updated", {"phone": {"from": "1", "to": "2"}}, actor_login="demo")

    _login(client)
    res = client.get("/api/history/entity/employee/42", query_string={"author": "demo"})
    data = res.get_json()
    assert data["total"] == 1
    assert data["items"][0]["actorLogin"] == "demo"

    res = client.get("/api/history/entity/employee/42", query_string={"actor": "admin"})
    assert res.get_json()["total"] == 1
    assert res.get_json()["items"][0]["actorLogin"] == "admin"


def test_history_entity_rejects_bad_parameters(client):
    _login(client)
    res = client.get("/api/history/entity/Employee/42")
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"

    res = client.get("/api/history/entity/employee/42", query_string={"perPage": "много"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_history_sensitive_entity_requires_capability(app, client):
    """Историю учётных записей видит не всякий сотрудник."""
    _record(app, "user", "3", "updated", {"role": {"from": "user", "to": "admin"}}, actor_login="admin")

    _login(client, "demo", "demo123")
    res = client.get("/api/history/entity/user/3")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"

    _login(client)
    res = client.get("/api/history/entity/user/3")
    assert res.status_code == 200
    assert res.get_json()["total"] == 1


def test_history_activity_filters(app, client):
    """Лента: фильтры по типу сущности, автору и периоду."""
    _record(app, "employee", "1", "updated", {"email": {"from": "a", "to": "b"}},
            actor_login="admin", at=dt.datetime(2026, 2, 10, 12, 0))
    _record(app, "policy", "2", "updated", {"title": {"from": "а", "to": "б"}},
            actor_login="demo", at=dt.datetime(2026, 3, 10, 12, 0))
    _record(app, "employee", "3", "updated", {"phone": {"from": "1", "to": "2"}},
            actor_login="demo", at=dt.datetime(2026, 3, 20, 12, 0))

    _login(client)
    res = client.get("/api/history/activity")
    assert res.status_code == 200
    assert res.get_json()["total"] == 3

    res = client.get("/api/history/activity", query_string={"entityType": "employee"})
    data = res.get_json()
    assert data["total"] == 2
    assert all(item["entityType"] == "employee" for item in data["items"])

    res = client.get("/api/history/activity", query_string={"actor": "demo"})
    data = res.get_json()
    assert data["total"] == 2
    assert all(item["actorLogin"] == "demo" for item in data["items"])

    res = client.get("/api/history/activity", query_string={"from": "2026-03-01", "to": "2026-03-15"})
    data = res.get_json()
    assert data["total"] == 1
    assert data["items"][0]["entityId"] == "2"

    res = client.get("/api/history/activity", query_string={"perPage": 2})
    data = res.get_json()
    assert data["total"] == 3
    assert data["pages"] == 2
    assert len(data["items"]) == 2

    res = client.get("/api/history/activity", query_string={"from": "не дата"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_history_activity_hides_sensitive_entries(app, client):
    """Сотрудник без полномочия не видит в ленте изменений учётных записей."""
    _record(app, "user", "3", "updated", {"role": {"from": "user", "to": "admin"}}, actor_login="admin")
    _record(app, "employee", "4", "updated", {"phone": {"from": "1", "to": "2"}}, actor_login="admin")

    _login(client, "demo", "demo123")
    res = client.get("/api/history/activity")
    data = res.get_json()
    assert data["total"] == 1
    assert data["items"][0]["entityType"] == "employee"

    _login(client)
    res = client.get("/api/history/activity")
    assert res.get_json()["total"] == 2


# --- здоровье системы ---

def _mark_migrated(app):
    """Помечает схему как приведённую к актуальной версии миграций."""
    with app.app_context():
        db.session.execute(db.text(
            "CREATE TABLE IF NOT EXISTS alembic_version ("
            "version_num VARCHAR(32) NOT NULL, CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"))
        db.session.execute(db.text("DELETE FROM alembic_version"))
        db.session.execute(db.text("INSERT INTO alembic_version (version_num) VALUES ('a1c7f2b90e35')"))
        db.session.commit()


def test_system_health_ok(app, client):
    """Здоровье системы: статус и состав проверок."""
    _mark_migrated(app)
    _login(client)

    res = client.get("/api/system/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert isinstance(data["version"], str) and data["version"]

    names = [check["name"] for check in data["checks"]]
    assert "database" in names
    assert "migrations" in names
    assert "tables" in names
    assert "disk_space" in names
    assert all(check["ok"] for check in data["checks"])
    assert all(set(check) == {"name", "ok", "detail"} for check in data["checks"])

    # Строка подключения и секреты в ответе не выводятся
    body = res.get_data(as_text=True)
    assert "sqlite" not in body
    assert "test-secret-key" not in body


def test_system_health_degraded_without_migrations(app, client):
    """Без таблицы alembic_version статус — degraded, но ответ безопасен."""
    _login(client)
    res = client.get("/api/system/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "degraded"
    migrations = [check for check in data["checks"] if check["name"] == "migrations"][0]
    assert migrations["ok"] is False


def test_system_health_requires_capability(client):
    """Обычный сотрудник состояние системы не видит."""
    res = client.get("/api/system/health")
    assert res.status_code == 401

    _login(client, "demo", "demo123")
    res = client.get("/api/system/health")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"

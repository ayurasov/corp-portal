"""API-тесты corp-portal: аутентификация + разделы портала."""

import pytest

from app import create_app
from app.extensions import db as _db


@pytest.fixture()
def app(tmp_path):
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "SESSION_TYPE": "filesystem",
        "SESSION_FILE_DIR": str(tmp_path / "sessions"),
        "WTF_CSRF_ENABLED": False,
        "LOGIN_RATE_LIMIT": "100 per minute",
    }
    app = create_app()
    app.config.update(cfg)
    with app.app_context():
        _db.drop_all()
        _db.create_all()
        from app.seed import seed_if_empty

        seed_if_empty()
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def _login(client, login="admin", password="admin123"):
    return client.post("/api/auth/login", json={"login": login, "password": password})


def test_login_ok(client):
    res = _login(client)
    assert res.status_code == 200
    assert res.get_json()["user"]["role"] == "admin"


def test_login_wrong_password(client):
    res = _login(client, password="nope")
    assert res.status_code == 401
    assert res.get_json()["error"] == "invalid_credentials"


def test_endpoints_require_auth(client):
    for path in ("/api/announcements", "/api/employees", "/api/policies", "/api/duties"):
        res = client.get(path)
        assert res.status_code == 401, path


def test_employees_list_and_search(client):
    _login(client)
    res = client.get("/api/employees")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(items) == 11

    res = client.get("/api/employees", query_string={"department": "Юридическая служба"})
    assert len(res.get_json()["items"]) == 1


def test_policies_filters(client):
    _login(client)
    res = client.get("/api/policies")
    assert len(res.get_json()["items"]) == 15

    res = client.get("/api/policies", query_string={"actionStatus": "НЕ ДЕЙСТВУЕТ"})
    items = res.get_json()["items"]
    assert items and all(p["actionStatus"] == "НЕ ДЕЙСТВУЕТ" for p in items)

    res = client.get("/api/policies", query_string={"q": "инвентаризации"})
    assert len(res.get_json()["items"]) == 1


def test_duties_and_directories(client):
    _login(client)
    res = client.get("/api/duties")
    assert len(res.get_json()["items"]) == 12

    res = client.get("/api/directories")
    data = res.get_json()
    assert len(data["departments"]) == 8
    assert len(data["positions"]) == 10


def test_me_and_logout(client):
    _login(client, "demo", "demo123")
    res = client.get("/api/auth/me")
    assert res.status_code == 200
    assert res.get_json()["user"]["displayName"] == "Демо-пользователь"

    client.post("/api/auth/logout")
    res = client.get("/api/auth/me")
    assert res.status_code == 401


def test_announcements(client):
    _login(client)
    res = client.get("/api/announcements")
    items = res.get_json()["items"]
    assert len(items) == 4
    assert items[0]["isImportant"] is True


def test_photo_requires_auth_and_known_employee(client):
    res = client.get("/api/photos/1.jpg")
    assert res.status_code == 401

    _login(client)
    # у демо-сотрудников фото нет — файловая привязка отсутствует
    res = client.get("/api/photos/999999.jpg")
    assert res.status_code == 404


def test_employee_payload_has_full_fields(client):
    _login(client)
    res = client.get("/api/employees")
    item = res.get_json()["items"][0]
    for key in ("fullName", "department", "email", "phone", "phoneExt", "telegram", "birthDate", "photoUrl"):
        assert key in item

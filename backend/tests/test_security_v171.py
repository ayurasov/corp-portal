"""v1.7.1 — CSRF по-настоящему и гигиена интеграций.

До v1.7.1 защита CSRF была объявлена в конфигурации, но не применялась ни к
одному маршруту (WTF_CSRF_CHECK_DEFAULT = False, ни одного csrf.protect).
Здесь проверяется обратное: изменяющие запросы без токена отклоняются, а
открытый API v1 (Bearer-ключ, без сессии) от CSRF освобождён и не кэшируется.
"""

import datetime as dt

import pytest

from app import create_app
from app.extensions import db
from app.models import IntegrationKey
from app.services.integration_keys import issue_key, rate_limit_key


@pytest.fixture()
def app(tmp_path):
    """Приложение с включённой проверкой CSRF — как на стенде."""
    app = create_app({
        "TESTING": True,
        "AUTO_CREATE": True,
        "SECRET_KEY": "test-secret-key",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "SESSION_TYPE": "filesystem",
        "SESSION_FILE_DIR": str(tmp_path / "sessions"),
        "PHOTOS_DIR": str(tmp_path / "photos"),
        "WTF_CSRF_ENABLED": True,
        "LOGIN_RATE_LIMIT": "1000 per minute",
    })
    yield app


@pytest.fixture()
def client(app):
    return app.test_client()


def _token(client):
    return client.get("/api/auth/csrf").get_json()["csrfToken"]


def _post(client, path, json=None, token=None):
    """POST со свежим CSRF-токеном — как это делает фронтенд."""
    headers = {"X-CSRF-Token": token or _token(client)}
    return client.post(path, json=json, headers=headers)


def _login(client):
    return _post(client, "/api/auth/login", {"login": "admin", "password": "admin123"})


# --- CSRF ---

def test_post_without_token_is_rejected(client):
    res = client.post("/api/auth/login", json={"login": "admin", "password": "admin123"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "csrf_error"


def test_post_with_token_is_accepted(client):
    res = _login(client)
    assert res.status_code == 200
    assert res.get_json()["user"]["role"] == "admin"


def test_patch_and_delete_without_token_are_rejected(client):
    _login(client)
    assert client.patch("/api/preferences", json={"theme": "dark"}).status_code == 400
    assert client.delete("/api/departments/1").status_code == 400


def test_get_does_not_need_token(client):
    assert client.get("/api/setup/status").status_code == 200


def test_admin_routes_require_token(client):
    _login(client)
    res = client.post("/api/integrations/keys",
                      json={"name": "Ключ", "app": "todo-planner", "scopes": ["org.read"]})
    assert res.status_code == 400
    assert res.get_json()["error"] == "csrf_error"
    # с токеном тот же запрос проходит
    ok = _post(client, "/api/integrations/keys",
               {"name": "Ключ", "app": "todo-planner", "scopes": ["org.read"]})
    assert ok.status_code == 201


def test_token_is_invalid_after_login(client):
    """Вход очищает сессию вместе с токеном — старый токен больше не годится."""
    token = _token(client)
    assert _post(client, "/api/auth/login",
                 {"login": "admin", "password": "admin123"}, token=token).status_code == 200
    stale = client.post("/api/auth/logout", headers={"X-CSRF-Token": token})
    assert stale.status_code == 400
    assert stale.get_json()["error"] == "csrf_error"
    # фронтенд берёт новый токен и повторяет запрос
    assert _post(client, "/api/auth/logout").status_code == 204


# --- Открытый API v1 ---

def test_open_api_is_free_of_csrf(client):
    """Bearer-маршруты не требуют токена: сессии у них нет."""
    res = client.post("/api/integrations/v1/sso/validate", json={"token": "что-то"})
    assert res.status_code == 401
    assert res.get_json()["error"] == "unauthorized"


def test_open_api_is_not_cached(client):
    res = client.get("/api/integrations/v1/ping")
    assert res.status_code == 401
    assert res.headers.get("Cache-Control") == "no-store"


def test_missing_and_unknown_key_are_unauthorized(client):
    assert client.get("/api/integrations/v1/ping").status_code == 401
    res = client.get("/api/integrations/v1/ping",
                     headers={"Authorization": "Bearer cp_такого-нет"})
    assert res.status_code == 401
    assert res.get_json()["error"] == "unauthorized"


def test_revoked_key_reports_key_revoked(app, client):
    with app.app_context():
        row, token = issue_key("Отозванный", "todo-planner", ["org.read"])
        row.revoked_at = dt.datetime.utcnow()
        db.session.commit()
    res = client.get("/api/integrations/v1/ping",
                     headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    body = res.get_json()
    assert body["error"] == "key_revoked"
    assert body["revokedAt"]


def test_insufficient_scope_names_the_scope(app, client):
    with app.app_context():
        _row, token = issue_key("Без скоупа", "todo-planner", ["org.read"])
        db.session.commit()
    res = client.get("/api/integrations/v1/announcements",
                     headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    body = res.get_json()
    assert body["error"] == "insufficient_scope"
    assert body["scope"] == "news.read"


def test_last_used_at_is_written_once_per_minute(app, client):
    with app.app_context():
        row, token = issue_key("Частый", "todo-planner", ["org.read"])
        db.session.commit()
        key_id = row.id
    headers = {"Authorization": f"Bearer {token}"}

    client.get("/api/integrations/v1/ping", headers=headers)
    with app.app_context():
        first = db.session.get(IntegrationKey, key_id).last_used_at
    assert first is not None

    client.get("/api/integrations/v1/ping", headers=headers)
    with app.app_context():
        second = db.session.get(IntegrationKey, key_id).last_used_at
    assert second == first, "повторный запрос в ту же минуту не должен писать в БД"

    with app.app_context():
        stale = db.session.get(IntegrationKey, key_id)
        stale.last_used_at = dt.datetime.utcnow() - dt.timedelta(minutes=2)
        db.session.commit()
    client.get("/api/integrations/v1/ping", headers=headers)
    with app.app_context():
        third = db.session.get(IntegrationKey, key_id).last_used_at
    assert third > first


# --- Лимит частоты по ключу ---

def test_rate_limit_key_is_per_key(app):
    path = "/api/integrations/v1/ping"
    with app.test_request_context(path, headers={"Authorization": "Bearer cp_one"}):
        first = rate_limit_key()
    with app.test_request_context(path, headers={"Authorization": "Bearer cp_one"}):
        assert rate_limit_key() == first
    with app.test_request_context(path, headers={"Authorization": "Bearer cp_two"}):
        assert rate_limit_key() != first
    assert first.startswith("key:")
    # сам ключ в хранилище лимитов не оседает
    assert "cp_one" not in first


def test_rate_limit_key_falls_back_to_address(app):
    with app.test_request_context("/api/integrations/v1/ping"):
        assert rate_limit_key().startswith("ip:")

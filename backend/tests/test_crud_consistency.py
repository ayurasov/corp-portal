"""Тесты CRUD-консистентности: правка документов, корреспонденции и календаря,
полный CRUD обязанностей. Проверяем, что операции доступны администратору,
что изменения сохраняются и что аудит фиксирует правки."""

import pytest

from app import create_app
from app.models import User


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


def test_duties_full_crud(client):
    """Обязанности: создание → правка → чтение → удаление."""
    _login(client)

    res = client.post("/api/duties", json={
        "title": "Ведение реестра положений",
        "department": "Служба персонала",
        "responsiblePosition": "Специалист по кадрам",
        "status": "ДЕЙСТВУЕТ",
        "version": "G1",
        "description": "Актуализация реестра",
    })
    assert res.status_code == 201
    duty = res.get_json()
    assert duty["title"] == "Ведение реестра положений"
    assert duty["department"] == "Служба персонала"
    assert duty["status"] == "ДЕЙСТВУЕТ"

    res = client.patch(f"/api/duties/{duty['id']}", json={
        "title": "Ведение реестра положений и обязанностей",
        "status": "ТРЕБУЕТ ОБНОВЛЕНИЯ",
        "version": "G2",
    })
    assert res.status_code == 200
    updated = res.get_json()
    assert updated["title"] == "Ведение реестра положений и обязанностей"
    assert updated["status"] == "ТРЕБУЕТ ОБНОВЛЕНИЯ"
    assert updated["version"] == "G2"
    # незаданные поля сохраняются
    assert updated["department"] == "Служба персонала"

    res = client.get("/api/duties")
    assert res.status_code == 200
    assert any(d["id"] == duty["id"] for d in res.get_json()["items"])

    res = client.delete(f"/api/duties/{duty['id']}")
    assert res.status_code == 204
    res = client.get("/api/duties")
    assert not any(d["id"] == duty["id"] for d in res.get_json()["items"])


def test_duties_create_requires_title(client):
    _login(client)
    res = client.post("/api/duties", json={"title": "   "})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_duties_unknown_status_falls_back(client):
    _login(client)
    res = client.post("/api/duties", json={"title": "Обязанность", "status": "ЧТО-ТО"})
    assert res.status_code == 201
    assert res.get_json()["status"] == "ДЕЙСТВУЕТ"


def test_correspondence_update_keeps_number_and_direction(client):
    """Правка реквизитов не меняет направление и регистрационный номер."""
    _login(client)
    res = client.post("/api/correspondence", json={
        "direction": "incoming",
        "regNumber": "17",
        "regDate": "2026-02-10",
        "correspondent": "ООО «Вектор»",
        "subject": "Исходная тема",
        "executor": "Иванов И. И.",
    })
    assert res.status_code == 201
    record = res.get_json()

    res = client.patch(f"/api/correspondence/{record['id']}", json={
        "correspondent": "ООО «Вектор плюс»",
        "subject": "Уточнённая тема",
        "executor": "Петров П. П.",
        "docNumber": "123",
        "docDate": "2026-02-09",
    })
    assert res.status_code == 200
    updated = res.get_json()
    assert updated["correspondent"] == "ООО «Вектор плюс»"
    # текст нормализуется порталом («ё»→«е»), как и при регистрации
    assert updated["subject"] == "Уточненная тема"
    assert updated["executor"] == "Петров П. П."
    assert updated["docNumber"] == "123"
    # неизменные поля
    assert updated["regNumber"] == "17"
    assert updated["direction"] == "incoming"
    assert updated["regDate"] == "2026-02-10"


def test_correspondence_update_requires_correspondent(client):
    _login(client)
    res = client.post("/api/correspondence", json={
        "direction": "outgoing",
        "regNumber": "18",
        "regDate": "2026-02-10",
        "correspondent": "АО «Восход»",
    })
    record = res.get_json()
    res = client.patch(f"/api/correspondence/{record['id']}", json={"correspondent": ""})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_correspondence_update_invalid_date(client):
    _login(client)
    res = client.post("/api/correspondence", json={
        "direction": "outgoing",
        "regNumber": "19",
        "regDate": "2026-02-10",
        "correspondent": "АО «Восход»",
    })
    record = res.get_json()
    res = client.patch(f"/api/correspondence/{record['id']}", json={"regDate": "не дата"})
    assert res.status_code == 400


def test_document_update_metadata(client, app):
    """Правка карточки документа: название, категория, привязка к положению."""
    from app.services import document_service

    _login(client)
    with client.application.app_context():
        doc = document_service.save_document(
            title="Исходное название", file_name="исходник.txt",
            content="данные".encode("utf-8"), uploaded_by="admin")
        from app.extensions import db as _dbx
        _dbx.session.commit()
        doc_id = doc.id

    res = client.patch(f"/api/documents/{doc_id}", json={
        "title": "Новое название",
        "category": "Регламенты",
    })
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["title"] == "Новое название"
    assert payload["category"] == "Регламенты"

    res = client.patch(f"/api/documents/{doc_id}", json={"title": ""})
    assert res.status_code == 400

    res = client.patch(f"/api/documents/{doc_id}", json={"policyId": 999999})
    assert res.status_code == 400


def test_calendar_event_update(client):
    """Правка события календаря: название, даты, тип."""
    _login(client)
    res = client.post("/api/calendar", json={
        "title": "Собрание", "startsOn": "2026-03-10", "kind": "meeting",
    })
    assert res.status_code == 201
    event = res.get_json()

    res = client.patch(f"/api/calendar/{event['id']}", json={
        "title": "Собрание по итогам месяца",
        "startsOn": "2026-03-11",
        "endsOn": "2026-03-12",
        "kind": "meeting",
    })
    assert res.status_code == 200
    updated = res.get_json()
    assert updated["title"] == "Собрание по итогам месяца"
    assert updated["startsOn"] == "2026-03-11"
    assert updated["endsOn"] == "2026-03-12"


def test_calendar_event_update_rejects_reversed_dates(client):
    _login(client)
    res = client.post("/api/calendar", json={"title": "Событие", "startsOn": "2026-03-10"})
    event = res.get_json()
    res = client.patch(f"/api/calendar/{event['id']}", json={"endsOn": "2026-03-01"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_crud_operations_require_auth(client):
    for method, path, body in (
        ("post", "/api/duties", {"title": "X"}),
        ("patch", "/api/duties/1", {"title": "X"}),
        ("delete", "/api/duties/1", None),
        ("patch", "/api/correspondence/1", {"correspondent": "X"}),
        ("patch", "/api/documents/1", {"title": "X"}),
        ("patch", "/api/calendar/1", {"title": "X"}),
    ):
        res = getattr(client, method)(path, json=body) if body is not None \
            else getattr(client, method)(path)
        assert res.status_code == 401, f"{method.upper()} {path}"


def test_audit_records_edits(client, app):
    """Правки попадают в журнал аудита."""
    from app.models import AuditEvent

    _login(client)
    res = client.post("/api/duties", json={"title": "Обязанность для аудита"})
    duty = res.get_json()
    client.patch(f"/api/duties/{duty['id']}", json={"version": "G3"})

    with client.application.app_context():
        events = AuditEvent.query.filter_by(entity="duty").all()
        actions = [e.action for e in events]
    assert "duties.created" in actions
    assert "duties.updated" in actions

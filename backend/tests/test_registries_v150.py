"""Тесты корпоративных реестров компании (release 1.5.0).

Проверяем:
  * доступ к спискам пяти реестров после входа и 401 без входа;
  * чтение серверной инфраструктуры по полномочию infra.view (и 403 без него);
  * запись только по полномочию registries.manage;
  * фильтры и счётчики (facets) по категориям, статусам, назначению и платформе;
  * отбор записей с контактами (hasContacts) и поиск (q);
  * серверную сортировку (по имени и по дате) и постраничную выдачу;
  * создание, правку и удаление с проверкой журнала аудита;
  * ошибки: 400 без обязательного поля, 404 на несуществующей записи;
  * служебное поле source_id: через API не принимается, а в базе уникально.
"""

import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.extensions import db
from app.models import (
    AuditEvent,
    Counterparty,
    DemoStand,
    MediaMention,
    ServerNode,
    SoftwareItem,
    User,
)

# Все списки реестров: контрагенты, ПО, инфраструктура, СМИ, стенды.
REGISTRY_URLS = ("/api/counterparties", "/api/software", "/api/infrastructure",
                 "/api/media", "/api/stands")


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


def _make_user(app, login, role="user", capabilities=None, password="user123"):
    """Учётная запись с заданными полномочиями — как в образце release 1.4.0."""
    user = User(login=login, display_name=f"Учётка {login}", role=role,
                capabilities=list(capabilities or []), auth_source="local")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def _add_counterparty(name, **kwargs):
    row = Counterparty(name=name, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_software(name, **kwargs):
    row = SoftwareItem(name=name, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_server(internal_ip, **kwargs):
    row = ServerNode(internal_ip=internal_ip, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_media(url, **kwargs):
    row = MediaMention(url=url, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_stand(product, **kwargs):
    row = DemoStand(product=product, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _audit_event(action, entity, entity_id=None):
    """Последнее событие журнала аудита по действию и сущности."""
    query = AuditEvent.query.filter_by(action=action, entity=entity)
    if entity_id is not None:
        query = query.filter_by(entity_id=str(entity_id))
    return query.order_by(AuditEvent.id.desc()).first()


# --- доступ ---


def test_registry_lists_available_after_login(client):
    """После входа списки всех пяти реестров отдаются с общим форматом ответа."""
    _login(client)
    for url in REGISTRY_URLS:
        res = client.get(url)
        assert res.status_code == 200, url
        data = res.get_json()
        assert "items" in data, url
        assert data["total"] == len(data["items"]) or data["page"] > 1, url
        assert data["page"] == 1, url
        assert data["perPage"] >= 1, url
        assert data["pages"] >= 1, url


def test_registry_lists_require_login(client):
    """Без входа списки реестров недоступны."""
    for url in REGISTRY_URLS:
        res = client.get(url)
        assert res.status_code == 401, url
        assert res.get_json()["error"] == "auth_required", url


def test_infrastructure_read_requires_capability(client, app):
    """Серверная инфраструктура читается по полномочию infra.view."""
    with app.app_context():
        _make_user(app, "plain150")
        _make_user(app, "infra150", capabilities=["infra.view"])

    # без полномочия — 403
    _login(client, "plain150", "user123")
    res = client.get("/api/infrastructure")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"

    # с полномочием — 200
    _login(client, "infra150", "user123")
    res = client.get("/api/infrastructure")
    assert res.status_code == 200
    assert "items" in res.get_json()

    # остальные реестры читаются всем, кто вошёл
    for url in ("/api/counterparties", "/api/software", "/api/media", "/api/stands"):
        assert client.get(url).status_code == 200, url


def test_write_requires_registries_manage(client, app):
    """Запись в реестры — только по полномочию registries.manage."""
    with app.app_context():
        _make_user(app, "reader150", capabilities=["infra.view"])

    _login(client, "reader150", "user123")
    assert client.get("/api/infrastructure").status_code == 200
    res = client.post("/api/counterparties", json={"name": "Не создастся-150"})
    assert res.status_code == 403
    res = client.post("/api/infrastructure", json={"internalIp": "10.0.0.150"})
    assert res.status_code == 403


# --- фильтры, счётчики, поиск ---


def test_software_filters_and_facets(client, app):
    """Фильтры категории и статуса; счётчики не учитывают собственный фильтр."""
    with app.app_context():
        _add_software("АРМ-150", category="Совместимо", status="Новая запись")
        _add_software("Принтер-150", category="Не совместимо", status="На проверке")
        _add_software("Сканер-150", category="Совместимо", status="Новая запись")

    _login(client)
    res = client.get("/api/software", query_string={"category": "Совместимо"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(items) == 2
    assert all(i["category"] == "Совместимо" for i in items)

    res = client.get("/api/software", query_string={"status": "Новая запись"})
    items = res.get_json()["items"]
    assert len(items) == 2
    assert all(i["status"] == "Новая запись" for i in items)

    # счётчики по всем записям
    facets = client.get("/api/software").get_json()["facets"]
    categories = {f["value"]: f["count"] for f in facets["category"]}
    statuses = {f["value"]: f["count"] for f in facets["status"]}
    assert categories["Совместимо"] == 2
    assert categories["Не совместимо"] == 1
    assert statuses["Новая запись"] == 2

    # счётчик статусов считается без своего фильтра — при выборе категории
    # он показывает статусы только выбранной категории, а счётчик категорий
    # остаётся общим
    res = client.get("/api/software", query_string={"category": "Совместимо"})
    facets = res.get_json()["facets"]
    categories = {f["value"]: f["count"] for f in facets["category"]}
    statuses = {f["value"]: f["count"] for f in facets["status"]}
    assert categories["Совместимо"] == 2
    assert statuses == {"Новая запись": 2}


def test_infrastructure_filters_and_facets(client, app):
    """Фильтры назначения и платформы плюс счётчики по ним."""
    with app.app_context():
        _add_server("10.0.0.1", purpose="Веб-сервер", platform="Linux", cpu=8, ram=32.0)
        _add_server("10.0.0.2", purpose="Веб-сервер", platform="Windows")
        _add_server("10.0.0.3", purpose="Почта", platform="Linux")

    _login(client)
    res = client.get("/api/infrastructure", query_string={"purpose": "Веб-сервер"})
    items = res.get_json()["items"]
    assert len(items) == 2
    assert all(i["purpose"] == "Веб-сервер" for i in items)

    res = client.get("/api/infrastructure", query_string={"platform": "Linux"})
    items = res.get_json()["items"]
    assert len(items) == 2

    facets = client.get("/api/infrastructure").get_json()["facets"]
    purposes = {f["value"]: f["count"] for f in facets["purpose"]}
    platforms = {f["value"]: f["count"] for f in facets["platform"]}
    assert purposes["Веб-сервер"] == 2
    assert platforms["Linux"] == 2

    # числа — float или null
    row = next(i for i in items if i["internalIp"] == "10.0.0.1")
    assert row["cpu"] == 8.0 and row["ram"] == 32.0
    assert row["ssd"] is None and row["hdd"] is None


def test_stands_status_filter_and_facets(client, app):
    """Фильтр статуса стендов и счётчик по статусам."""
    with app.app_context():
        _add_stand("Продукт-А-150", status="Свободен")
        _add_stand("Продукт-Б-150", status="Занят")
        _add_stand("Продукт-В-150", status="Свободен")

    _login(client)
    res = client.get("/api/stands", query_string={"status": "Свободен"})
    items = res.get_json()["items"]
    assert len(items) == 2
    assert all(i["status"] == "Свободен" for i in items)

    facets = client.get("/api/stands").get_json()["facets"]
    statuses = {f["value"]: f["count"] for f in facets["status"]}
    assert statuses["Свободен"] == 2
    assert statuses["Занят"] == 1


def test_counterparties_has_contacts_filter(client, app):
    """Отбор hasContacts=1 оставляет записи с телефоном или почтой."""
    with app.app_context():
        _add_counterparty("С телефоном-150", phone="+7 900 000-00-15")
        _add_counterparty("С почтой-150", email="partner150@test.local")
        _add_counterparty("Без контактов-150")

    _login(client)
    res = client.get("/api/counterparties", query_string={"hasContacts": "1"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(items) == 2
    assert all(i["phone"] or i["email"] for i in items)
    assert all(i["name"] != "Без контактов-150" for i in items)


def test_search_and_unknown_filter_values(client, app):
    """Поиск ищет по нескольким полям; неизвестное значение фильтра даёт пустой результат."""
    with app.app_context():
        _add_counterparty("Поиск-150", contact_person="Иванов Иван")
        _add_software("ПО-150", technology="Python")

    _login(client)
    res = client.get("/api/counterparties", query_string={"q": "Иванов"})
    assert res.status_code == 200
    assert len(res.get_json()["items"]) == 1

    res = client.get("/api/software", query_string={"q": "Python"})
    assert len(res.get_json()["items"]) == 1

    # пустой запрос и неизвестное значение фильтра не роняют выборку
    res = client.get("/api/counterparties", query_string={"q": ""})
    assert res.status_code == 200
    res = client.get("/api/software", query_string={"category": "НетТакой"})
    assert res.status_code == 200
    assert res.get_json()["items"] == []


def test_media_defaults_and_date_filters(client, app):
    """Упоминания СМИ: по умолчанию свежие сверху, отбор по датам публикации."""
    with app.app_context():
        _add_media("https://example.local/a", title="Январь",
                   published_at=dt.date(2024, 1, 10))
        _add_media("https://example.local/b", title="Март",
                   published_at=dt.date(2024, 3, 10))
        _add_media("https://example.local/c", title="Февраль",
                   published_at=dt.date(2024, 2, 10))

    _login(client)
    res = client.get("/api/media")
    items = res.get_json()["items"]
    assert [i["publishedAt"] for i in items] == ["2024-03-10", "2024-02-10", "2024-01-10"]

    res = client.get("/api/media", query_string={"from": "2024-02-01", "to": "2024-02-29"})
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["publishedAt"] == "2024-02-10"


# --- сортировка и пагинация ---


def test_sorting_by_name_and_date(client, app):
    """Сортировка по имени и по дате; неизвестный ключ — сортировка по умолчанию."""
    with app.app_context():
        _add_counterparty("Альфа-150", created_at=dt.datetime(2024, 1, 1))
        _add_counterparty("Бета-150", created_at=dt.datetime(2024, 5, 1))
        _add_counterparty("Веста-150", created_at=dt.datetime(2024, 3, 1))

    _login(client)
    res = client.get("/api/counterparties", query_string={"sort": "name"})
    assert [i["name"] for i in res.get_json()["items"]] == \
        ["Альфа-150", "Бета-150", "Веста-150"]

    res = client.get("/api/counterparties", query_string={"sort": "name", "dir": "desc"})
    assert [i["name"] for i in res.get_json()["items"]] == \
        ["Веста-150", "Бета-150", "Альфа-150"]

    res = client.get("/api/counterparties", query_string={"sort": "createdAt"})
    assert [i["name"] for i in res.get_json()["items"]] == \
        ["Альфа-150", "Веста-150", "Бета-150"]

    # неизвестный ключ сортировки не ломает выборку
    res = client.get("/api/counterparties", query_string={"sort": "нетТакого"})
    assert res.status_code == 200
    assert [i["name"] for i in res.get_json()["items"]] == \
        ["Альфа-150", "Бета-150", "Веста-150"]


def test_pagination(client, app):
    """Постраничная выдача: total, page, perPage и pages."""
    with app.app_context():
        for i in range(7):
            _add_counterparty(f"Контрагент-{i}-150")

    _login(client)
    res = client.get("/api/counterparties", query_string={"perPage": 3, "page": 1})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 7
    assert data["perPage"] == 3
    assert data["pages"] == 3
    assert data["page"] == 1
    assert len(data["items"]) == 3

    res = client.get("/api/counterparties", query_string={"perPage": 3, "page": 3})
    data = res.get_json()
    assert data["page"] == 3
    assert len(data["items"]) == 1
    assert data["total"] == 7


# --- создание, правка, удаление ---


def test_create_update_delete_and_audit(client, app):
    """Создание, правка и удаление записи пишутся в журнал аудита."""
    _login(client)
    res = client.post("/api/counterparties",
                      json={"name": "Новый контрагент-150", "phone": "+7 900 000-00-20"})
    assert res.status_code == 201
    item = res.get_json()["item"]
    assert item["name"] == "Новый контрагент-150"
    row_id = item["id"]

    with app.app_context():
        event = _audit_event("counterparties.created", "counterparty", row_id)
        assert event is not None
        assert event.actor_login == "admin"

    res = client.patch(f"/api/counterparties/{row_id}",
                       json={"name": "Переименованный-150"})
    assert res.status_code == 200
    assert res.get_json()["item"]["name"] == "Переименованный-150"

    with app.app_context():
        event = _audit_event("counterparties.updated", "counterparty", row_id)
        assert event is not None

    res = client.delete(f"/api/counterparties/{row_id}")
    assert res.status_code == 200
    assert res.get_json() == {"ok": True}

    with app.app_context():
        assert db.session.get(Counterparty, row_id) is None
        assert _audit_event("counterparties.deleted", "counterparty", row_id) is not None


def test_create_update_delete_in_other_registries(client, app):
    """Запись работает во всех пяти реестрах; аудит — с именем сущности реестра."""
    _login(client)
    cases = (
        ("/api/software", {"name": "Новое ПО-150"}, "software", "software"),
        ("/api/infrastructure", {"internalIp": "10.0.0.150"}, "infrastructure", "server"),
        ("/api/media", {"url": "https://example.local/150"}, "media", "media"),
        ("/api/stands", {"product": "Новый стенд-150"}, "stands", "stand"),
    )
    for url, payload, registry, entity in cases:
        res = client.post(url, json=payload)
        assert res.status_code == 201, url
        row_id = res.get_json()["item"]["id"]
        with app.app_context():
            assert _audit_event(f"{registry}.created", entity, row_id) is not None, url

        res = client.patch(f"{url}/{row_id}", json={})
        assert res.status_code == 200, url
        with app.app_context():
            assert _audit_event(f"{registry}.updated", entity, row_id) is not None, url

        res = client.delete(f"{url}/{row_id}")
        assert res.status_code == 200, url
        assert res.get_json() == {"ok": True}, url
        with app.app_context():
            assert _audit_event(f"{registry}.deleted", entity, row_id) is not None, url


def test_update_rejects_empty_required_field(client, app):
    """Обязательное поле нельзя обнулить."""
    with app.app_context():
        row_id = _add_counterparty("Контрагент-150").id

    _login(client)
    res = client.patch(f"/api/counterparties/{row_id}", json={"name": ""})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


# --- ошибки ---


def test_missing_required_field_returns_400(client):
    """Без обязательного поля — 400 с сообщением."""
    _login(client)
    cases = (
        ("/api/counterparties", {"contactPerson": "Иванов"}),
        ("/api/software", {"category": "Совместимо"}),
        ("/api/infrastructure", {"platform": "Linux"}),
        ("/api/media", {"title": "Заголовок"}),
        ("/api/stands", {"status": "Свободен"}),
    )
    for url, payload in cases:
        res = client.post(url, json=payload)
        assert res.status_code == 400, url
        body = res.get_json()
        assert body["error"] == "invalid_request", url
        assert body["message"], url


def test_unknown_id_returns_404(client):
    """Несуществующая запись — 404."""
    _login(client)
    res = client.patch("/api/counterparties/999999", json={"name": "Нет такой"})
    assert res.status_code == 404
    assert res.get_json()["error"] == "not_found"

    res = client.delete("/api/counterparties/999999")
    assert res.status_code == 404
    assert res.get_json()["error"] == "not_found"


# --- служебное поле source_id ---


def test_source_id_not_accepted_and_unique(client, app):
    """source_id — служебное поле: через API не принимается, в базе уникально."""
    _login(client)
    res = client.post("/api/counterparties",
                      json={"name": "Контрагент-150", "sourceId": "SP-150"})
    assert res.status_code == 201
    item = res.get_json()["item"]
    assert item["sourceId"] is None

    # в списке служебное поле видно
    with app.app_context():
        _add_counterparty("Импортированный-150", source_id="SP-150")
    res = client.get("/api/counterparties")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert any(i["sourceId"] == "SP-150" for i in items)

    # уникальность: две записи с одинаковым source_id не создаются
    with app.app_context():
        with pytest.raises(IntegrityError):
            db.session.add(Counterparty(name="Дубль-150", source_id="SP-150"))
            db.session.commit()
        db.session.rollback()
        assert Counterparty.query.filter_by(source_id="SP-150").count() == 1

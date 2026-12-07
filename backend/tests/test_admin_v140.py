"""Тесты административной части портала (release 1.4.0).

Проверяем:
  * новые полномочия (audit.view, health.view, analytics.view) и роль
    «Руководитель» (полномочия берутся из User.capabilities);
  * видимость подчинённых: direct — прямые, branch — вся ветка;
  * профиль пользователя: visibilityScope, preferences и данные сотрудника;
  * самозащита: нельзя отключить себя и снять с себя роль администратора;
  * выдачу доступа по домену, выгрузку и загрузку CSV, счётчики (facets),
    расширенный поиск, доступ к аудиту по полномочию и запись истории.
"""

import pytest

from app import create_app
from app.extensions import db
from app.models import Department, Employee, EntityHistoryEntry, Position, User
from app.services.permission_service import (
    CAPABILITIES,
    CAPABILITY_LABELS,
    can_view_employee,
    has_capability,
    subordinate_employee_ids,
)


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


def _make_employee(app, name, department="Отдел-140", position="Должность-140", manager=None):
    """Сотрудник с уникальными именами — чтобы не пересечься с демо-данными."""
    dept = Department.query.filter_by(name=department).first()
    if dept is None:
        dept = Department(name=department)
        db.session.add(dept)
        db.session.flush()
    pos = Position.query.filter_by(name=position).first()
    if pos is None:
        pos = Position(name=position)
        db.session.add(pos)
        db.session.flush()
    emp = Employee(full_name=name, department_id=dept.id, position_id=pos.id)
    if manager is not None:
        emp.manager_id = manager.id
    db.session.add(emp)
    db.session.flush()
    return emp


def _make_user(app, login, role="user", capabilities=None, password="user123",
               employee=None, visibility_scope="direct"):
    user = User(login=login, display_name=f"Учётка {login}", role=role,
                capabilities=list(capabilities or []), auth_source="local",
                employee_id=employee.id if employee is not None else None,
                visibility_scope=visibility_scope)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


# --- полномочия и роли ---

def test_new_capabilities_are_offered(client):
    """В списке пользователей доступны новые полномочия и их подписи."""
    _login(client)
    res = client.get("/api/users")
    assert res.status_code == 200
    data = res.get_json()
    for capability in ("audit.view", "health.view", "analytics.view"):
        assert capability in data["capabilities"]
        assert capability in CAPABILITIES
        assert CAPABILITY_LABELS[capability]


def test_manager_role_uses_capabilities(client, app):
    """Руководитель получает права по своим полномочиям, а не по названию роли."""
    with app.app_context():
        manager = _make_user(app, "manager140", role="manager",
                             capabilities=["users.manage"])
        plain = _make_user(app, "plain140", role="user", capabilities=["news.manage"])
        manager_id, plain_id = manager.id, plain.id

    _login(client, "manager140", "user123")
    assert client.get("/api/users").status_code == 200
    # без полномочия audit.view журнал аудита недоступен
    assert client.get("/api/users/audit").status_code == 403

    _login(client, "plain140", "user123")
    assert client.get("/api/users").status_code == 403

    with app.app_context():
        assert has_capability(manager_id, "users.manage") is True
        assert has_capability(manager_id, "audit.view") is False
        assert has_capability(plain_id, "audit.view") is False
        # администратору доступно всё
        admin = User.query.filter_by(login="admin").first()
        assert has_capability(admin.id, "audit.view") is True


def test_subordinate_scope_direct_and_branch(client, app):
    """Видимость подчинённых: direct — прямые, branch — вся ветка вниз."""
    with app.app_context():
        boss = _make_employee(app, "Начальник-140")
        middle = _make_employee(app, "Средний-140", manager=boss)
        low = _make_employee(app, "Нижний-140", manager=middle)
        other = _make_employee(app, "Посторонний-140")
        manager = _make_user(app, "boss140", role="manager", employee=boss)
        admin = User.query.filter_by(login="admin").first()
        manager.employee_id = boss.id
        db.session.commit()

        direct = subordinate_employee_ids(manager, "direct")
        assert direct == {middle.id}
        branch = subordinate_employee_ids(manager, "branch")
        assert branch == {middle.id, low.id}
        assert other.id not in branch
        # без ограничений: администратор и учётка без привязки к сотруднику
        assert subordinate_employee_ids(admin) is None
        assert subordinate_employee_ids(_make_user(app, "noemp140")) is None
        # область по умолчанию — из users.visibility_scope
        manager.visibility_scope = "branch"
        db.session.commit()
        assert subordinate_employee_ids(manager) == {middle.id, low.id}
        manager.visibility_scope = "direct"
        db.session.commit()

        assert can_view_employee(manager, middle.id) is True
        assert can_view_employee(manager, low.id) is False
        assert can_view_employee(manager, other.id) is False
        assert can_view_employee(admin, low.id) is True


# --- профиль пользователя ---

def test_profile_contains_employee_data(client, app):
    """В профиле — настройки, область видимости и данные сотрудника."""
    with app.app_context():
        boss = _make_employee(app, "Руководитель-профиль-140")
        emp = _make_employee(app, "Сотрудник-профиль-140", manager=boss)
        emp.phone = "+7 900 000-00-01"
        db.session.commit()
        demo = User.query.filter_by(login="demo").first()
        demo.employee_id = emp.id
        demo.preferences = {"theme": "dark"}
        db.session.commit()
        emp_id = emp.id

    _login(client, "demo", "demo123")
    res = client.get("/api/auth/me")
    assert res.status_code == 200
    user = res.get_json()["user"]
    assert user["visibilityScope"] in ("direct", "branch")
    assert user["preferences"] == {"theme": "dark"}
    assert user["employeeId"] == emp_id
    assert user["position"] == "Должность-140"
    assert user["department"] == "Отдел-140"
    assert user["managerName"] == "Руководитель-профиль-140"
    assert user["phone"] == "+7 900 000-00-01"
    # фото отдаётся тем же путём, что и в реестре сотрудников
    assert user["photoUrl"] is None


# --- самозащита ---

def test_cannot_disable_self(client, app):
    """Нельзя отключить собственную учётную запись."""
    _login(client)
    with app.app_context():
        admin = User.query.filter_by(login="admin").first()
        admin_id = admin.id

    res = client.patch(f"/api/users/{admin_id}", json={"isActive": False})
    assert res.status_code == 400
    assert "Нельзя отключить" in res.get_json()["message"]

    with app.app_context():
        assert User.query.get(admin_id).is_active is True


def test_cannot_remove_own_admin_role(client, app):
    """Нельзя снять с себя роль администратора."""
    _login(client)
    with app.app_context():
        admin = User.query.filter_by(login="admin").first()
        admin_id = admin.id

    res = client.patch(f"/api/users/{admin_id}", json={"role": "manager"})
    assert res.status_code == 400
    assert "роль администратора" in res.get_json()["message"]

    with app.app_context():
        assert User.query.get(admin_id).role == "admin"


# --- управление учётными записями ---

def test_grant_access_without_password(client, app):
    """Выдача доступа: вход по домену, пароль системы не остаётся."""
    _login(client)
    res = client.post("/api/users", json={"login": "grant140", "displayName": "Без пароля"})
    assert res.status_code == 201
    user_id = res.get_json()["user"]["id"]
    password = res.get_json()["temporaryPassword"]

    res = client.post(f"/api/users/{user_id}/grant-access")
    assert res.status_code == 200
    user = res.get_json()["user"]
    assert user["authSource"] == "domain"
    with app.app_context():
        assert User.query.get(user_id).password_hash is None

    # старый пароль больше не работает
    assert _login(client, "grant140", password).status_code == 401

    # событие в журнале аудита
    res = client.get("/api/users/audit", query_string={"action": "users.access_granted"})
    assert res.status_code == 200
    assert res.get_json()["items"]


def test_export_csv_and_filters(client, app):
    """Выгрузка CSV: BOM, заголовки и те же фильтры, что у списка."""
    with app.app_context():
        _make_user(app, "exported140", role="manager", capabilities=["news.manage"])
        db.session.commit()

    _login(client)
    res = client.get("/api/users/export")
    assert res.status_code == 200
    assert res.data.startswith("\ufeff".encode())
    text = res.data.decode("utf-8-sig")
    header = text.splitlines()[0]
    assert "login" in header and "displayName" in header and "capabilities" in header
    assert "exported140" in text

    res = client.get("/api/users/export", query_string={"role": "manager"})
    text = res.data.decode("utf-8-sig")
    assert "exported140" in text
    assert "admin," not in text


def test_audit_export_csv(client, app):
    """Серверная выгрузка журнала аудита: CSV с BOM и фильтр по действию."""
    with app.app_context():
        _make_user(app, "auditexp140", capabilities=["audit.view"])
        db.session.commit()

    # без полномочия выгрузка недоступна
    _login(client, "demo", "demo123")
    assert client.get("/api/users/audit/export").status_code == 403

    _login(client, "auditexp140", "user123")
    res = client.get("/api/users/audit/export")
    assert res.status_code == 200
    assert res.data.startswith("\ufeff".encode())
    header = res.data.decode("utf-8-sig").splitlines()[0]
    assert header == "at,action,actor,entity,details"

    # фильтр по действию отсекает чужие события
    res = client.get("/api/users/audit/export", query_string={"action": "auth"})
    text = res.data.decode("utf-8-sig")
    for line in text.splitlines()[1:]:
        assert line.split(",")[1].startswith("auth")


def test_import_csv_is_idempotent(client):
    """Загрузка CSV: отчёт {created, skipped, errors} и идемпотентность по логину."""
    _login(client)
    content = ("login,displayName,email,role,capabilities\n"
               "imported140,Импортированный-140,imported140@test.local,manager,users.manage;news.manage\n")
    res = client.post("/api/users/import", json={"content": content})
    assert res.status_code == 200
    data = res.get_json()
    assert data["created"] == 1
    assert data["skipped"] == 0
    assert data["errors"] == []

    # повторная загрузка того же файла ничего не создаёт
    res = client.post("/api/users/import", json={"content": content})
    data = res.get_json()
    assert data["created"] == 0
    assert data["skipped"] == 1
    assert data["errors"] == []

    res = client.get("/api/users", query_string={"q": "imported140"})
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["role"] == "manager"
    assert items[0]["capabilities"] == ["users.manage", "news.manage"]


def test_import_csv_reports_errors(client):
    """Ошибки строк попадают в отчёт, а не роняют загрузку."""
    _login(client)
    content = ("login,displayName,email,role,capabilities\n"
               ",Без логина,,user,\n"
               "badrole140,Плохая роль,,supervisor,\n"
               "badcap140,Плохое полномочие,,user,unknown.cap\n")
    res = client.post("/api/users/import", json={"content": content})
    assert res.status_code == 200
    data = res.get_json()
    assert data["created"] == 0
    assert len(data["errors"]) == 3
    assert all(e["row"] and e["message"] for e in data["errors"])


def test_users_list_filters_and_facets(client, app):
    """Фильтры роли, статуса и подразделения плюс счётчики по ролям и статусам."""
    with app.app_context():
        dept = Department.query.filter_by(name="Отдел-140").first()
        if dept is None:
            dept = Department(name="Отдел-140")
            db.session.add(dept)
            db.session.flush()
        emp = Employee(full_name="Сотрудник-140", department_id=dept.id)
        db.session.add(emp)
        db.session.flush()
        manager = _make_user(app, "facetmanager140", role="manager",
                             capabilities=["users.manage"], employee=emp)
        disabled = _make_user(app, "facetdisabled140", role="user")
        disabled.is_active = False
        db.session.commit()
        manager_id, disabled_id = manager.id, disabled.id

    _login(client)
    res = client.get("/api/users", query_string={"role": "manager"})
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert items and all(i["role"] == "manager" for i in items)
    assert any(i["id"] == manager_id for i in items)

    res = client.get("/api/users", query_string={"status": "inactive"})
    items = res.get_json()["items"]
    assert items and all(i["isActive"] is False for i in items)
    assert any(i["id"] == disabled_id for i in items)

    res = client.get("/api/users", query_string={"department": "Отдел-140"})
    items = res.get_json()["items"]
    assert any(i["id"] == manager_id for i in items)
    assert all(i["id"] != disabled_id for i in items)

    # счётчики по ролям и статусам
    res = client.get("/api/users")
    facets = res.get_json()["facets"]
    roles = {f["value"]: f["count"] for f in facets["role"]}
    statuses = {f["value"]: f["count"] for f in facets["status"]}
    assert roles["manager"] >= 1
    assert statuses["inactive"] >= 1
    assert statuses["active"] >= 1


def test_extended_search_by_position_and_email(client, app):
    """Поиск ищет по логину, имени, почте и должности сотрудника."""
    with app.app_context():
        emp = _make_employee(app, "Поиск-140", position="Инженер-поиск-140")
        user = _make_user(app, "search140", employee=emp)
        user.email = "search140@test.local"
        db.session.commit()
        user_id = user.id

    _login(client)
    for query in ("search140", "search140@test.local", "Инженер-поиск-140"):
        res = client.get("/api/users", query_string={"q": query})
        assert res.status_code == 200
        assert any(i["id"] == user_id for i in res.get_json()["items"]), query


def test_audit_access_by_capability(client, app):
    """Журнал аудита — по полномочию audit.view."""
    with app.app_context():
        _make_user(app, "auditor140", capabilities=["audit.view"])

    _login(client, "auditor140", "user123")
    res = client.get("/api/users/audit")
    assert res.status_code == 200

    # без полномочия журнал недоступен
    _login(client, "demo", "demo123")
    assert client.get("/api/users/audit").status_code == 403

    # администратору доступно всё
    _login(client)
    assert client.get("/api/users/audit").status_code == 200


def test_update_records_history(client, app):
    """Правка учётной записи пишется в историю: было → стало."""
    _login(client)
    res = client.post("/api/users", json={"login": "history140", "displayName": "История-140"})
    assert res.status_code == 201
    user_id = res.get_json()["user"]["id"]

    res = client.patch(f"/api/users/{user_id}", json={"displayName": "История-140 новое"})
    assert res.status_code == 200
    assert res.get_json()["user"]["displayName"] == "История-140 новое"

    with app.app_context():
        entry = EntityHistoryEntry.query.filter_by(
            entity_type="user", entity_id=str(user_id), action="users.updated").first()
        assert entry is not None
        assert entry.changes["displayName"]["from"] == "История-140"
        assert entry.changes["displayName"]["to"] == "История-140 новое"
        assert entry.actor_login == "admin"

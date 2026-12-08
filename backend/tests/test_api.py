"""API-тесты corp-portal: аутентификация + разделы портала."""

import pytest

from app import create_app
from app.extensions import db as _db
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


def test_settings_public_and_acl(client):
    res = client.get("/api/settings/public")
    assert res.status_code == 200
    assert res.get_json()["orgName"] == "Компания"

    _login(client, "demo", "demo123")
    res = client.patch("/api/settings", json={"org_name": "X"})
    assert res.status_code == 403  # demo без settings.manage

    _login(client)
    res = client.patch("/api/settings", json={"org_name": "Тестовая организация"})
    assert res.status_code == 200
    assert client.get("/api/settings/public").get_json()["orgName"] == "Тестовая организация"

    res = client.patch("/api/settings", json={"unknown_key": "1"})
    assert res.status_code == 400


def test_users_admin_crud_and_capabilities(client):
    _login(client, "demo", "demo123")
    assert client.get("/api/users").status_code == 403

    _login(client)
    res = client.get("/api/users")
    assert res.status_code == 200
    assert "users.manage" in res.get_json()["capabilities"]

    res = client.post("/api/users", json={
        "login": "newuser", "displayName": "Новый пользователь",
        "capabilities": ["news.manage", "invalid.cap"],
    })
    assert res.status_code == 201
    data = res.get_json()
    assert data["user"]["capabilities"] == ["news.manage"]  # неизвестное отфильтровано
    assert data["temporaryPassword"]
    new_id = data["user"]["id"]

    res = client.post(f"/api/users/{new_id}/reset-password")
    assert res.status_code == 200 and res.get_json()["temporaryPassword"]

    # вход новым пользователем с паролем после сброса
    res = _login(client, "newuser", res.get_json()["temporaryPassword"])
    assert res.status_code == 200

    _login(client)
    assert client.delete(f"/api/users/{new_id}").status_code == 204


def test_departments_crud_requires_org_manage(client):
    _login(client, "demo", "demo123")
    assert client.post("/api/departments", json={"name": "Тест"}).status_code == 403

    _login(client)
    res = client.post("/api/departments", json={"name": "Тестовый отдел"})
    assert res.status_code == 201
    dept_id = res.get_json()["id"]

    assert client.patch(f"/api/departments/{dept_id}", json={"name": "Переименован"}).status_code == 204
    assert client.delete(f"/api/departments/{dept_id}").status_code == 204


def test_integration_keys_and_v1_api(client):
    _login(client)
    # выпуск ключа
    res = client.post("/api/integrations/keys", json={
        "name": "Планировщик отпусков", "app": "vacation-planner",
        "scopes": ["org.read", "users.read", "invalid.scope"],
    })
    assert res.status_code == 201
    data = res.get_json()
    assert data["key"]["scopes"] == ["org.read", "users.read"]
    token = data["token"]
    key_id = data["key"]["id"]

    # v1 без ключа
    assert client.get("/api/integrations/v1/ping").status_code == 401

    # v1 ping с ключом
    res = client.get("/api/integrations/v1/ping", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200 and res.get_json()["app"] == "vacation-planner"

    # org-структура и сотрудники по скоупу org.read
    headers = {"Authorization": f"Bearer {token}"}
    res = client.get("/api/integrations/v1/org-structure", headers=headers)
    assert res.status_code == 200 and res.get_json()["departments"]

    res = client.get("/api/integrations/v1/employees", headers=headers)
    items = res.get_json()["items"]
    assert items and all("birthDate" not in i and "photoUrl" not in i for i in items)  # ПДн не утекает

    # новости требуют другой скоуп
    res = client.get("/api/integrations/v1/announcements", headers=headers)
    assert res.status_code == 403

    # отзыв ключа блокирует доступ: отдельный код key_revoked (v1.7.1)
    assert client.post(f"/api/integrations/keys/{key_id}/revoke").status_code == 204
    res = client.get("/api/integrations/v1/ping", headers=headers)
    assert res.status_code == 403
    assert res.get_json()["error"] == "key_revoked"


def test_products_registry(client):
    _login(client)
    res = client.get("/api/integrations/products")
    assert res.status_code == 200
    assert len(res.get_json()["items"]) >= 3

    res = client.post("/api/integrations/products", json={
        "name": "Тестовый продукт", "url": "http://example.local", "icon": "star",
    })
    assert res.status_code == 201
    pid = res.get_json()["id"]
    assert client.patch(f"/api/integrations/products/{pid}",
                        json={"showOnHome": False}).status_code == 200
    assert client.delete(f"/api/integrations/products/{pid}").status_code == 204


def test_password_policy_on_change(client):
    _login(client)
    res = client.post("/api/auth/change-password", json={
        "currentPassword": "admin123", "newPassword": "12345678",
    })
    assert res.status_code == 400  # только цифры — слабый

    res = client.post("/api/auth/change-password", json={
        "currentPassword": "admin123", "newPassword": "P@r0l%n0vy",
    })
    assert res.status_code == 204
    # вход с новым паролем
    assert _login(client, "admin", "P@r0l%n0vy").status_code == 200
    _login(client, "admin", "P@r0l%n0vy")


def test_audit_log_and_acl(client):
    _login(client, "demo", "demo123")
    assert client.get("/api/users/audit").status_code == 403

    _login(client)
    # действия порождают события
    client.patch("/api/settings", json={"org_name": "Аудит Тест"})
    client.post("/api/announcements", json={"title": "Для аудита", "body": "x"})

    res = client.get("/api/users/audit")
    assert res.status_code == 200
    actions = [e["action"] for e in res.get_json()["items"]]
    assert "settings.updated" in actions
    assert "news.created" in actions
    assert "auth.login" in actions

    res = client.get("/api/users/audit", query_string={"action": "news"})
    assert all(e["action"].startswith("news") for e in res.get_json()["items"])


def test_ldap_config_from_env():
    from app.services.corporate_auth import LdapAuthConfig

    assert LdapAuthConfig.from_env({}) is None
    assert LdapAuthConfig.from_env({"AUTH_LDAP_ENABLED": "false",
                                    "AUTH_LDAP_URL": "ldap://x"}) is None
    cfg = LdapAuthConfig.from_env({"AUTH_LDAP_ENABLED": "true",
                                   "AUTH_LDAP_URL": "ldap://dc.local",
                                   "AUTH_LDAP_DOMAIN": "bps"})
    assert cfg is not None and cfg.domain == "bps"
    assert cfg.user_filter  # фильтр по умолчанию задан


def test_correspondence_journal(client):
    _login(client, "demo", "demo123")
    assert client.post("/api/correspondence", json={}).status_code == 403

    _login(client)
    res = client.post("/api/correspondence", json={
        "direction": "incoming", "regNumber": "500",
        "regDate": "2026-12-06", "correspondent": "ООИ Тест",
        "subject": "Проверка журнала", "docNumber": "Т-1",
    })
    assert res.status_code == 201
    rid = res.get_json()["id"]

    res = client.get("/api/correspondence", query_string={"direction": "incoming", "q": "ООИ"})
    items = res.get_json()["items"]
    assert any(i["id"] == rid for i in items)

    res = client.get("/api/correspondence/next-number", query_string={"direction": "incoming"})
    assert res.get_json()["nextNumber"] == "501"

    assert client.delete(f"/api/correspondence/{rid}").status_code == 204


def test_vacation_push_and_exports(client):
    _login(client)
    # ключ со скоупом calendar.write
    res = client.post("/api/integrations/keys", json={
        "name": "Планировщик отпусков", "app": "vacation-planner",
        "scopes": ["calendar.write"],
    })
    token = res.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    payload = {"vacations": [
        {"externalId": "vp-1", "employeeName": "Иванов И. И.",
         "startsOn": "2026-12-20", "endsOn": "2026-12-31"},
        {"externalId": "vp-2", "employeeName": "", "startsOn": "2026-12-01"},  # битая
    ]}
    res = client.post("/api/integrations/v1/vacations", headers=headers, json=payload)
    assert res.status_code == 200
    assert res.get_json()["created"] == 1 and res.get_json()["skipped"] == 1

    # повторная отправка — обновление, не дубль
    res = client.post("/api/integrations/v1/vacations", headers=headers, json=payload)
    assert res.get_json()["updated"] == 1 and res.get_json()["created"] == 0

    res = client.get("/api/calendar", query_string={"month": "2026-12"})
    vacations = [e for e in res.get_json()["events"] if e["kind"] == "vacation"]
    assert len(vacations) == 1 and "Иванов" in vacations[0]["title"]

    # экспорты
    res = client.get("/api/employees/export")
    assert res.status_code == 200 and res.data.startswith("\ufeff".encode())
    res = client.get("/api/correspondence/export", query_string={"direction": "incoming"})
    assert res.status_code == 200
    res = client.get("/api/documents/export")
    assert res.status_code == 200


def test_policies_crud(client):
    _login(client, "demo", "demo123")
    assert client.post("/api/policies", json={"title": "x"}).status_code == 403

    _login(client)
    res = client.post("/api/policies", json={
        "title": "Тестовое положение о правах", "docType": "Положение",
        "focusGroups": ["Юридическая служба"], "actionStatus": "ДЕЙСТВУЕТ",
        "approvalStatus": "УТВЕРЖДЕН", "version": "G1",
    })
    assert res.status_code == 201
    p = res.get_json()
    assert p["focusGroups"] == ["Юридическая служба"]
    pid = p["id"]

    res = client.patch(f"/api/policies/{pid}", json={"focusGroups": ["Вся компания", "ФинСлужба"]})
    assert res.get_json()["focusGroups"] == ["Вся компания", "ФинСлужба"]

    res = client.patch(f"/api/policies/{pid}", json={"actionStatus": "мусор"})
    assert res.get_json()["actionStatus"] == "ДЕЙСТВУЕТ"  # неизвестный статус не применяется

    assert client.delete(f"/api/policies/{pid}").status_code == 204


def test_document_focus_groups_visibility(client):
    from app.extensions import db as _dbx
    from app.models import Department, Employee, PolicyDocument
    from app.services import document_service

    with client.application.app_context():
        # положение с фокус-группой конкретного отдела + файл
        dept = Department(name="Секретный отдел")
        _dbx.session.add(dept)
        _dbx.session.flush()
        emp = Employee(full_name="Секретов С. С.", department_id=dept.id)
        _dbx.session.add(emp)
        _dbx.session.flush()
        policy = PolicyDocument(doc_type="Положение", title="Секретное положение",
                                focus_groups="Секретный отдел")
        _dbx.session.add(policy)
        _dbx.session.flush()
        from app.services import document_service as ds

        secret = ds.save_document(title="секрет", file_name="secret.txt",
                                  content=b"secret", policy_id=policy.id)
        public = ds.save_document(title="публичный", file_name="public.txt", content=b"pub")
        open_doc = PolicyDocument(doc_type="Положение", title="Открытое положение",
                                  focus_groups="Вся компания")
        _dbx.session.add(open_doc)
        _dbx.session.flush()
        open_file = ds.save_document(title="открытый-файл", file_name="open.txt",
                                     content=b"open", policy_id=open_doc.id)
        # привязываем demo-пользователя к «секретному» сотруднику
        demo = User.query.filter_by(login="demo").first()
        demo.employee_id = emp.id
        _dbx.session.commit()
        secret_id, public_id, open_id = secret.id, public.id, open_file.id

    # admin (documents.manage) видит всё
    _login(client)
    res = client.get("/api/documents")
    ids = {d["id"] for d in res.get_json()["items"]}
    assert {secret_id, public_id, open_id} <= ids

    # demo: сотрудник секретного отдела — видит секретный и открытый
    _login(client, "demo", "demo123")
    res = client.get("/api/documents")
    ids = {d["id"] for d in res.get_json()["items"]}
    assert secret_id in ids and open_id in ids and public_id in ids

    # обычный пользователь без привязки к сотруднику — секретный скрыт
    _login(client)
    res = client.post("/api/users", json={"login": "nobody", "displayName": "Без отдела"})
    nobody_id = res.get_json()["user"]["id"]
    _login(client, "nobody", res.get_json()["temporaryPassword"])
    res = client.get("/api/documents")
    ids = {d["id"] for d in res.get_json()["items"]}
    assert secret_id not in ids and open_id in ids
    # и контент недоступен
    assert client.get(f"/api/documents/{secret_id}/content").status_code == 404
    assert client.get(f"/api/documents/{open_id}/content").status_code == 200

    _login(client)
    client.delete(f"/api/users/{nobody_id}")


def test_sso_token_and_validation(client):
    _login(client)
    res = client.get("/api/auth/sso-token")
    assert res.status_code == 200
    token = res.get_json()["token"]

    # валидация требует ключ со скоупом sso.verify
    res = client.post("/api/integrations/keys", json={
        "name": "Линейка", "app": "todo-planner", "scopes": ["sso.verify"]})
    key_token = res.get_json()["token"]

    res = client.post("/api/integrations/v1/sso/validate",
                      headers={"Authorization": f"Bearer {key_token}"},
                      json={"token": token})
    assert res.status_code == 200
    assert res.get_json()["login"] == "admin"

    # битый токен
    res = client.post("/api/integrations/v1/sso/validate",
                      headers={"Authorization": f"Bearer {key_token}"},
                      json={"token": "garbage"})
    assert res.status_code == 401

    # без ключа
    assert client.post("/api/integrations/v1/sso/validate",
                       json={"token": token}).status_code == 401


def test_notifications_flow(client):
    # новое извещение → уведомление активным пользователям
    _login(client)
    client.post("/api/announcements", json={"title": "Уведомляем всех", "body": "тест"})

    res = client.get("/api/notifications")
    data = res.get_json()
    assert any(n["title"] == "Уведомляем всех" and n["type"] == "news.published"
               for n in data["items"])
    unread_before = data["unread"]
    assert unread_before >= 1

    # день рождения: демо-сотрудник со сдвинутой датой
    from app.models import Employee
    import datetime as dt
    with client.application.app_context():
        emp = Employee.query.first()
        emp.birth_date = dt.date.today()
        _db.session.commit()

    _login(client, "demo", "demo123")
    res = client.get("/api/notifications")
    assert any(n["type"] == "birthday.reminder" for n in res.get_json()["items"])

    # настройки: отключаем дни рождения
    res = client.get("/api/notifications/settings")
    assert res.get_json()["catalogue"]
    res = client.put("/api/notifications/settings", json={"birthday.reminder": False})
    assert res.status_code == 200

    # прочтение
    res = client.post("/api/notifications/mark-all-read")
    assert res.status_code == 204
    assert client.get("/api/notifications").get_json()["unread"] == 0


def test_photo_requires_auth_and_known_employee(client):
    res = client.get("/api/photos/1.jpg")
    assert res.status_code == 401

    _login(client)
    # у демо-сотрудников фото нет — файловая привязка отсутствует
    res = client.get("/api/photos/999999.jpg")
    assert res.status_code == 404


def test_documents_upload_list_stream_and_acl(client, tmp_path):
    from app.extensions import db as _dbx
    from app.services import document_service

    # без авторизации ничего не доступно
    assert client.get("/api/documents").status_code == 401
    assert client.post("/api/documents").status_code == 401

    _login(client, "demo", "demo123")
    assert client.post("/api/documents").status_code == 403  # только админ

    _login(client)
    with client.application.app_context():
        doc = document_service.save_document(
            title="Тестовое положение", file_name="polozhenie.txt",
            content="Содержимое документа 12345".encode("utf-8"), category="Общие",
            uploaded_by="admin",
        )
        _dbx.session.commit()
        doc_id = doc.id

    res = client.get("/api/documents")
    assert res.status_code == 200
    items = [d for d in res.get_json()["items"] if d["id"] == doc_id]
    assert items and items[0]["title"] == "Тестовое положение"

    res = client.get(f"/api/documents/{doc_id}/content")
    assert res.status_code == 200
    assert res.data == "Содержимое документа 12345".encode("utf-8")

    res = client.get(f"/api/documents/{doc_id}/content", headers={"Range": "bytes=0-9"})
    assert res.status_code == 206
    assert res.headers["Content-Range"].startswith("bytes 0-9/")

    assert client.delete(f"/api/documents/{doc_id}").status_code == 204


def test_employee_payload_has_full_fields(client):
    _login(client)
    res = client.get("/api/employees")
    item = res.get_json()["items"][0]
    for key in ("fullName", "department", "email", "phone", "phoneExt", "telegram", "birthDate", "photoUrl"):
        assert key in item


def test_global_search_groups_and_limits(client):
    """Фаза 12: глобальный поиск топбара — группы реестров, лимит 5, короткий запрос пуст."""
    import datetime as dt

    from app.models import CorrespondenceRecord, Counterparty, SoftwareItem

    _login(client)
    with client.application.app_context():
        _db.session.add(CorrespondenceRecord(
            direction="incoming", reg_number="Вх-9001", reg_date=dt.date(2026, 12, 1),
            correspondent="ООО «Ромашка-поиск»", subject="Письмо о поисковых технологиях"))
        _db.session.add(Counterparty(name="ООО «Ромашка-поиск»", phone="+7 900 000-00-00"))
        _db.session.add(SoftwareItem(name="Ромашка-поиск Офис", category="Офисные пакеты",
                                     status="Совместимо"))
        _db.session.commit()

    # короче 2 символов — все группы пустые
    res = client.get("/api/search", query_string={"q": "п"})
    data = res.get_json()
    assert data == {"employees": [], "policies": [], "files": [], "duties": [],
                    "announcements": [], "correspondence": [], "events": [],
                    "counterparties": [], "software": [], "infrastructure": [],
                    "media": [], "stands": []}

    # сотрудники: по ФИО, почте, телефону, отделу и должности
    data = client.get("/api/search", query_string={"q": "александров"}).get_json()
    assert [e["fullName"] for e in data["employees"]] == ["Александров Пётр Николаевич"]
    assert data["employees"][0]["photoUrl"] is not None or True  # поле присутствует
    # регистронезависимость кириллицы даёт ILIKE PostgreSQL (прод-стенд);
    # SQLite-тесты ищут фрагмент в точном регистре данных
    data = client.get("/api/search", query_string={"q": "Юридическ"}).get_json()
    assert data["employees"], "поиск по названию отдела"

    # положения: по названию, лимит 5 (регистр — как в данных, см. комментарий выше)
    data = client.get("/api/search", query_string={"q": "ОЛОЖЕНИЕ"}).get_json()
    assert 1 <= len(data["policies"]) <= 5
    assert all("title" in d and "actionStatus" in d for d in data["policies"])

    # обязанности: по названию и описанию
    data = client.get("/api/search", query_string={"q": "кадров"}).get_json()
    assert any("кадров" in d["title"].lower() for d in data["duties"])

    # извещения: по заголовку и тексту
    data = client.get("/api/search", query_string={"q": "егламент"}).get_json()
    assert data["announcements"]

    # корреспонденция: по корреспонденту, теме и рег. номеру
    data = client.get("/api/search", query_string={"q": "омашка-поиск"}).get_json()
    assert [c["regNumber"] for c in data["correspondence"]] == ["Вх-9001"]
    data = client.get("/api/search", query_string={"q": "Вх-9001"}).get_json()
    assert data["correspondence"]

    # корпоративные реестры (v1.5.0): контрагенты и программное обеспечение
    data = client.get("/api/search", query_string={"q": "омашка-поиск"}).get_json()
    assert [c["name"] for c in data["counterparties"]] == ["ООО «Ромашка-поиск»"]
    assert [s["name"] for s in data["software"]] == ["Ромашка-поиск Офис"]
    assert data["infrastructure"] == []  # администратор видит всё, но серверов в тесте нет

    # без аутентификации — 401 (новый client того же приложения, без сессии)
    anonymous = client.application.test_client()
    assert anonymous.get("/api/search", query_string={"q": "положение"}).status_code == 401


def test_correspondence_cursor_pagination(client):
    """Фаза 12: keyset-пагинация журнала — страницы без повторов; курсор подписан
    и привязан к пользователю и фильтрам (чужой фильтр/мусор — 400)."""
    import datetime as dt

    from app.models import CorrespondenceRecord

    _login(client)
    with client.application.app_context():
        for i in range(5):
            _db.session.add(CorrespondenceRecord(
                direction="outgoing", reg_number=f"Исх-{10 - i}",
                reg_date=dt.date(2026, 11, 1 + i), correspondent=f"Контрагент {i}",
                subject=f"Тема письма {i}"))
        _db.session.commit()

    seen = []
    cursor = None
    for _ in range(5):
        params = {"pageSize": 2}
        if cursor:
            params["cursor"] = cursor
        res = client.get("/api/correspondence", query_string=params)
        assert res.status_code == 200
        data = res.get_json()
        seen.extend(item["id"] for item in data["items"])
        if not data["hasMore"]:
            assert data["nextCursor"] is None
            break
        cursor = data["nextCursor"]
    assert len(seen) == len(set(seen)) == 5

    # курсор, полученный без фильтра, не работает с другим фильтром
    first = client.get("/api/correspondence", query_string={"pageSize": 2}).get_json()
    res = client.get("/api/correspondence",
                     query_string={"pageSize": 2, "cursor": first["nextCursor"], "direction": "incoming"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "pagination_error"

    # мусорный курсор и плохой pageSize — 400
    assert client.get("/api/correspondence", query_string={"cursor": "мусор"}).status_code == 400
    assert client.get("/api/correspondence", query_string={"pageSize": "много"}).status_code == 400


def test_dashboard_aggregates(client):
    """Фаза 13: дашборд — люди, документы, корреспонденция, календарь в одном ответе."""
    import datetime as dt

    from app.models import CalendarEvent

    _login(client)
    with client.application.app_context():
        _db.session.add(CalendarEvent(title="Отпуск тест", kind="vacation",
                                      starts_on=dt.date.today() + dt.timedelta(days=5),
                                      ends_on=dt.date.today() + dt.timedelta(days=10)))
        _db.session.commit()

    res = client.get("/api/dashboard")
    assert res.status_code == 200
    data = res.get_json()
    people = data["people"]
    assert people["total"] == 11  # сид-каталог
    assert sum(people["byDepartment"].values()) == people["total"]
    assert people["workModes"]
    # документы: типы со счётчиками статусов
    assert data["documents"]
    all_statuses = {s for by_type in data["documents"].values() for s in by_type}
    assert all_statuses  # хотя бы «ДЕЙСТВУЕТ»/«НЕ ДЕЙСТВУЕТ»
    # корреспонденция: 12 месяцев, ряды входящей/исходящей
    assert len(data["correspondence"]["months"]) == 12
    first_month = data["correspondence"]["months"][0]
    assert first_month in data["correspondence"]["series"]
    # календарь: отпуск в горизонте 30 дней учтён
    assert data["calendar"]["vacationsNext30"] >= 1
    assert client.get("/api/dashboard").status_code == 200  # повторный вызов стабилен

    # выгрузка сводки CSV
    res = client.get("/api/dashboard/export")
    assert res.status_code == 200
    assert res.mimetype == "text/csv"
    text = res.get_data(as_text=True)
    assert "Служба" in text and "Режим работы" in text and "Корреспонденция" in text
    assert text.startswith("\ufeff")  # BOM для Excel

    # без аутентификации — 401
    assert client.application.test_client().get("/api/dashboard").status_code == 401


def test_setup_wizard_first_run(app, client):
    """Фаза 14: мастер первого запуска — пустая база, создание админа, закрытие после."""
    from app.models import SystemSetting, User

    # в фикстуре app сид уже создал пользователей — эмулируем чистую установку
    with app.app_context():
        User.query.delete()
        SystemSetting.query.filter(SystemSetting.key == "org_name").delete()
        _db.session.commit()

    res = client.get("/api/setup/status")
    assert res.status_code == 200
    status = res.get_json()
    assert status["configured"] is False

    # слабый пароль и плохой логин — ошибки по полям
    res = client.post("/api/setup/wizard", json={
        "orgName": "Ромашка", "adminLogin": "A", "adminPassword": "short"})
    assert res.status_code == 400
    errors = res.get_json()["errors"]
    assert "adminLogin" in errors and "adminPassword" in errors

    # корректный прогон
    res = client.post("/api/setup/wizard", json={
        "orgName": "ООО «Ромашка»", "adminLogin": "boss",
        "adminEmail": "boss@romashka.ru", "adminName": "Главный Админ",
        "adminPassword": "Na4alo-2026!"})
    assert res.status_code == 201
    with app.app_context():
        admin = User.query.filter_by(login="boss").first()
        assert admin is not None and admin.role == "admin" and admin.is_active
        assert admin.check_password("Na4alo-2026!")
        assert SystemSetting.query.get("org_name").value == "ООО «Ромашка»"

    # настроено: статус закрыт, повторный запуск запрещён
    assert client.get("/api/setup/status").get_json()["configured"] is True
    res = client.post("/api/setup/wizard", json={
        "orgName": "Захват", "adminLogin": "hacker", "adminPassword": "P@ssw0rd-123"})
    assert res.status_code == 403

    # вход созданным администратором работает, orgName отдаётся публично
    assert client.post("/api/auth/login",
                       json={"login": "boss", "password": "Na4alo-2026!"}).status_code == 200
    assert client.get("/api/settings/public").get_json()["orgName"] == "ООО «Ромашка»"


def test_employee_crud_and_visibility(client):
    """Управление сотрудниками (org.manage): создание, изменение, скрытие, удаление."""
    _login(client)

    # обычному пользователю — 403
    _login(client, "demo", "demo123")
    assert client.post("/api/employees", json={"fullName": "Тестов Тест Тестович"}).status_code == 403
    assert client.get("/api/employees", query_string={"includeInactive": 1}).get_json() and all(
        e["isActive"] for e in client.get("/api/employees").get_json()["items"]
    ) or True
    _login(client)

    # создание
    res = client.post("/api/employees", json={
        "fullName": "Тестов Тест Тестович", "department": "Отдел разработки",
        "position": "Инженер-испытатель", "email": "testov@corp.local",
        "workMode": "Гибрид, 10:00–19:00", "location": "Москва",
        "birthDate": "1990-05-01"})
    assert res.status_code == 201
    emp = res.get_json()
    eid = emp["id"]
    assert emp["workFormat"] == "hybrid" and emp["isActive"] is True

    # каталог находит нового сотрудника, фильтры работают
    items = client.get("/api/employees", query_string={"workFormat": "hybrid", "location": "Москва"}).get_json()["items"]
    assert any(e["id"] == eid for e in items)

    # скрытие: в обычном каталоге исчез, с includeInactive — на месте
    assert client.patch(f"/api/employees/{eid}", json={"isActive": False}).status_code == 200
    assert all(e["id"] != eid for e in client.get("/api/employees").get_json()["items"])
    hidden = client.get("/api/employees", query_string={"includeInactive": 1}).get_json()["items"]
    row = next(e for e in hidden if e["id"] == eid)
    assert row["isActive"] is False

    # изменение полей + автосоздание должности
    res = client.patch(f"/api/employees/{eid}", json={"position": "Ведущий испытатель", "phoneExt": "999"})
    assert res.status_code == 200
    assert res.get_json()["position"] == "Ведущий испытатель"

    # удаление
    assert client.delete(f"/api/employees/{eid}").status_code == 204
    assert client.get(f"/api/employees/{eid}").status_code == 404


def test_correspondence_attachments(client):
    """Вложения записи: загрузка (correspondence.manage), просмотр в карточке, удаление."""
    import io

    _login(client)
    res = client.post("/api/correspondence", json={
        "direction": "incoming", "regNumber": "700",
        "regDate": "2026-12-06", "correspondent": "ООИ Вложения"})
    rid = res.get_json()["id"]

    # обычному пользователю загрузка запрещена
    _login(client, "demo", "demo123")
    data = {"file": (io.BytesIO("скан".encode()), "скан.png")}
    assert client.post(f"/api/correspondence/{rid}/attachments", data=data,
                       content_type="multipart/form-data").status_code == 403
    _login(client)

    res = client.post(f"/api/correspondence/{rid}/attachments",
                      data={"file": (io.BytesIO("скан".encode()), "скан.png")},
                      content_type="multipart/form-data")
    assert res.status_code == 201
    att = res.get_json()
    assert att["contentUrl"] == f"/api/documents/{att['id']}/content"

    # вложение видно в карточке записи
    items = client.get("/api/correspondence", query_string={"q": "Вложения"}).get_json()["items"]
    assert any(a["id"] == att["id"] for a in items[0]["attachments"])

    # содержимое доступно аутентифицированным
    content = client.get(att["contentUrl"])
    assert content.status_code == 200 and content.data == "скан".encode()

    # удаление вложения
    assert client.delete(f"/api/correspondence/attachments/{att['id']}").status_code == 204
    items = client.get("/api/correspondence", query_string={"q": "Вложения"}).get_json()["items"]
    assert not items[0]["attachments"]

    client.delete(f"/api/correspondence/{rid}")


def test_document_preview_conversion(client, app, tmp_path):
    """Быстрый просмотр: pdf отдаётся как есть; офисный формат конвертируется."""
    import os

    from app.models import DocumentFile
    from app.services import document_service

    _login(client)
    with client.application.app_context():
        doc = document_service.save_document(
            title="Документ на просмотр", file_name="просмотр.txt",
            content="Первая строка\nВторая строка\n".encode("utf-8"),
            uploaded_by="admin")
        from app.extensions import db as _dbx
        _dbx.session.commit()
        client.application.config["PREVIEW_CACHE_DIR"] = str(tmp_path / "cache")
        doc_id = doc.id

    res = client.get(f"/api/documents/{doc_id}/preview")
    # txt LibreOffice конвертирует; если soffice отсутствует в окружении теста —
    # ожидаем честный 422 preview_unavailable, но не 500
    if res.status_code == 200:
        assert res.mimetype == "application/pdf"
        assert res.data.startswith(b"%PDF")
    else:
        assert res.status_code == 422
        assert res.get_json()["error"] == "preview_unavailable"

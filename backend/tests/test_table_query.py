"""Тесты серверной сортировки и постраничной выдачи реестров.

Сортировка выполняется в базе: порядок должен зависеть от всего набора
данных, а не только от загруженной страницы.
"""

import datetime as dt

import pytest

from app import create_app
from app.extensions import db
from app.models import CorrespondenceRecord, Duty, Employee, PolicyDocument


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


def _seed(app):
    """Добавляет записи с узнаваемыми именами поверх демо-данных."""
    with app.app_context():
        for full_name in ("Анна Тестова", "Борис Тестов", "Вера Тестова",
                          "Глеб Тестов", "Дарья Тестова"):
            db.session.add(Employee(full_name=full_name, phone_ext="900"))
        for title in ("Яма Обязанность", "Альфа Обязанность", "Веста Обязанность"):
            db.session.add(Duty(title=title, department_name="Отдел",
                                responsible_position="Инженер", status="ДЕЙСТВУЕТ",
                                version="1.0", description=""))
        for number, title in (("9003", "Третье Тестовое"), ("9001", "Первое Тестовое"),
                              ("9002", "Второе Тестовое")):
            db.session.add(PolicyDocument(number=number, doc_type="Положение",
                                          title=title, action_status="ДЕЙСТВУЕТ",
                                          approval_status="УТВЕРЖДЕН", focus_groups="",
                                          version="1.0"))
        for number, day in (("9001", "2024-01-01"), ("9002", "2024-02-01"),
                            ("9003", "2024-03-01")):
            db.session.add(CorrespondenceRecord(
                direction="incoming", reg_number=number,
                reg_date=dt.date.fromisoformat(day), correspondent="ООО «Ромашка»",
                subject=f"Письмо {number}", executor="", counterparty_person="",
                doc_number="", doc_date=None, delivery_method="электронно",
                responsible="", phone=""))
        db.session.commit()


def _only_test(items, key="fullName"):
    """Оставляет только записи, добавленные тестом."""
    return [i for i in items if "Тестов" in (i.get(key) or "")]


def test_employees_sort_and_pagination(client, app):
    _seed(app)
    _login(client)

    res = client.get("/api/employees?perPage=500")
    assert res.status_code == 200
    data = res.get_json()
    total = data["total"]
    assert total == len(data["items"])

    # сортировка по возрастанию — на всём наборе
    res = client.get("/api/employees?sort=fullName&dir=asc&perPage=500")
    names = [e["fullName"] for e in res.get_json()["items"]]
    assert names == sorted(names)

    # сортировка по убыванию — обратный порядок
    res = client.get("/api/employees?sort=fullName&dir=desc&perPage=500")
    names_desc = [e["fullName"] for e in res.get_json()["items"]]
    assert names_desc == sorted(names, reverse=True)
    assert names_desc == list(reversed(names))


def test_employees_pagination_covers_whole_set(client, app):
    """Страницы не пересекаются и вместе дают весь набор."""
    _seed(app)
    _login(client)

    res = client.get("/api/employees?perPage=500")
    total = res.get_json()["total"]

    collected = []
    page = 1
    while True:
        res = client.get(f"/api/employees?perPage=7&page={page}&sort=fullName")
        data = res.get_json()
        assert data["total"] == total
        collected.extend(e["id"] for e in data["items"])
        if page >= data["pages"]:
            break
        page += 1

    assert len(collected) == total
    assert len(set(collected)) == total


def test_employees_sort_by_unknown_key_falls_back(client, app):
    _seed(app)
    _login(client)
    res = client.get("/api/employees?sort=несуществующее&dir=вверх&perPage=500")
    assert res.status_code == 200
    data = res.get_json()
    # неизвестный ключ игнорируется, недопустимое направление — «по возрастанию»
    names = [e["fullName"] for e in data["items"]]
    assert names == sorted(names)


def test_employees_nulls_last(client, app):
    """Пустые значения — в конце при любом направлении."""
    with app.app_context():
        db.session.add(Employee(full_name="Без отдела Тестов", phone_ext=None))
        db.session.commit()

    _login(client)
    res = client.get("/api/employees?sort=phoneExt&dir=asc&perPage=500")
    items = res.get_json()["items"]
    assert items[-1]["phoneExt"] is None

    res = client.get("/api/employees?sort=phoneExt&dir=desc&perPage=500")
    items = res.get_json()["items"]
    assert items[-1]["phoneExt"] is None


def test_employees_filter_by_multiple_departments(client, app):
    """Мультиселект отделов отбирается на сервере, а не на клиенте."""
    from app.models import Department

    with app.app_context():
        for name in ("Альфа Отдел", "Бета Отдел"):
            db.session.add(Department(name=name))
        db.session.flush()
        for name in ("Альфа Отдел", "Бета Отдел"):
            dept = Department.query.filter_by(name=name).first()
            db.session.add(Employee(full_name=f"Сотрудник {name}", phone_ext="1",
                                    department_id=dept.id))
        db.session.commit()

    _login(client)
    res = client.get("/api/employees?departments=Альфа%20Отдел&perPage=500")
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["department"] == "Альфа Отдел"

    # два отдела через запятую — оба попадают в выборку
    res = client.get("/api/employees?departments=Альфа%20Отдел,Бета%20Отдел&perPage=500")
    items = res.get_json()["items"]
    assert len(items) == 2


def test_duties_and_policies_pagination(client, app):
    _seed(app)
    _login(client)

    res = client.get("/api/duties?perPage=500&sort=title")
    titles = [d["title"] for d in res.get_json()["items"]]
    assert titles == sorted(titles)
    total = res.get_json()["total"]

    # постранично: страницы дают весь набор
    res = client.get("/api/duties?perPage=5&page=1&sort=title")
    data = res.get_json()
    assert data["total"] == total
    assert len(data["items"]) == 5
    assert data["pages"] == -(-total // 5)

    res = client.get("/api/policies?perPage=500&sort=number")
    numbers = [p["number"] for p in res.get_json()["items"] if p["number"]]
    assert numbers == sorted(numbers, key=lambda n: int(n) if n.isdigit() else 0)


def test_correspondence_page_mode_with_total(client, app):
    _seed(app)
    _login(client)

    res = client.get("/api/correspondence?direction=incoming&perPage=2&page=1&sort=regDate")
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] >= 3
    assert "pages" in data and "perPage" in data
    assert len(data["items"]) == 2
    # по дате по убыванию — самые свежие первыми
    dates = [r["regDate"] for r in data["items"]]
    assert dates == sorted(dates, reverse=True)

    # страница 2 не пересекается с первой
    res = client.get("/api/correspondence?direction=incoming&perPage=2&page=2&sort=regDate")
    second = [r["id"] for r in res.get_json()["items"]]
    first = [r["id"] for r in data["items"]]
    assert not set(first) & set(second)


def test_correspondence_legacy_cursor_mode_kept(client, app):
    """Курсорный режим сохранён для клиентов с параметром pageSize."""
    _seed(app)
    _login(client)

    res = client.get("/api/correspondence?direction=incoming&pageSize=2")
    data = res.get_json()
    assert data["hasMore"] is True
    assert len(data["items"]) == 2
    assert data["nextCursor"]
    first_ids = {i["id"] for i in data["items"]}

    res = client.get(f"/api/correspondence?direction=incoming&pageSize=2&cursor={data['nextCursor']}")
    data = res.get_json()
    # страницы курсора не пересекаются, порядок строго убывающий по дате
    assert not ({i["id"] for i in data["items"]} & first_ids)
    dates = [i["regDate"] for i in data["items"]]
    assert dates == sorted(dates, reverse=True)


def test_users_and_audit_pagination(client, app):
    _login(client)
    res = client.get("/api/users?perPage=1&page=1&sort=login")
    data = res.get_json()
    assert data["perPage"] == 1
    assert data["total"] >= 1
    assert len(data["items"]) == 1
    assert "capabilities" in data

    res = client.get("/api/users/audit?perPage=1&sort=ts&dir=desc")
    data = res.get_json()
    assert "items" in data and "total" in data

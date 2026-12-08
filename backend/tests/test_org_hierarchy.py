"""Тесты иерархии структуры компании и связи «сотрудник → руководитель».

Иерархия отделов восстанавливается из поля «Руководитель» карточек DocLib3
(на старом портале — ссылка на другого сотрудника). Проверяем:
  * разбор значения руководителя из MetaInfo;
  * восстановление дерева отделов и отсечение циклов;
  * API структуры: дерево, счётчики, руководитель отдела;
  * фильтр реестра сотрудников по руководителю;
  * правку сотрудника с назначением руководителя.
"""

import pytest

from app import create_app
from app.extensions import db
from app.models import Department, DepartmentLead, Employee, Position, User
from app.org.snapshot import clear_structure_cache
from scripts.import_employees_doclib3 import department_hierarchy, manager_source_id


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


def _make_employee(app, name, department, manager=None):
    """Создаёт сотрудника; department — название отдела (создаётся при первом)."""
    dept = Department.query.filter_by(name=department).first()
    if dept is None:
        dept = Department(name=department)
        db.session.add(dept)
        db.session.flush()
    emp = Employee(full_name=name, department_id=dept.id)
    if manager is not None:
        emp.manager_id = manager.id
    db.session.add(emp)
    db.session.commit()
    return emp


# --- Разбор MetaInfo ---

def test_manager_source_id_reads_item_id():
    assert manager_source_id({"Руководитель": "696"}) == "696"
    assert manager_source_id({"Руководитель": "696;#Афанасьева Анастасия"}) == "696"
    assert manager_source_id({"Руководитель": ""}) == ""
    assert manager_source_id({"Руководитель": "не число"}) == ""
    assert manager_source_id({}) == ""


# --- Восстановление иерархии отделов ---

def test_department_hierarchy_nests_by_manager(app):
    """Отдел вкладывается в отдел своего руководителя."""
    with app.app_context():
        president = _make_employee(app, "Первый", "Аппарат президента")
        head = _make_employee(app, "Второй", "Аппарат ГД", president)
        _make_employee(app, "Третий", "Служба персонала", head)

        links = department_hierarchy(Employee.query.all())
        by_name = {d.name: p.name for d, p in links.items()}
        assert by_name["Аппарат ГД"] == "Аппарат президента"
        assert by_name["Служба персонала"] == "Аппарат ГД"
        assert "Аппарат президента" not in by_name


def test_department_hierarchy_skips_cycles(app):
    """Цикл «А → Б → А» не должен зацикливать дерево."""
    with app.app_context():
        first = _make_employee(app, "Первый", "Отдел А")
        second = _make_employee(app, "Второй", "Отдел Б", first)
        first.manager_id = second.id
        db.session.commit()

        links = department_hierarchy(Employee.query.all())
        # звенья цикла отброшены — оба отдела остаются на верхнем уровне
        assert "Отдел А" not in links
        assert "Отдел Б" not in links


# --- API ---

def test_structure_returns_tree_with_leads(client, app):
    """Структура: дерево отделов, счётчики и руководитель отдела.

    Руководитель отдела назначается явно (``department_leads``): эвристики
    «кто тут главный» в структуре больше нет.
    """
    _login(client)
    with app.app_context():
        # уникальные названия — чтобы не пересечься с демо-данными
        president = _make_employee(app, "Первый", "Иерархия-верх")
        chief = _make_employee(app, "Второй", "Иерархия-низ", president)
        dept = Department.query.filter_by(name="Иерархия-низ").first()
        parent = Department.query.filter_by(name="Иерархия-верх").first()
        dept.parent_id = parent.id
        db.session.add(DepartmentLead(department_id=parent.id, employee_id=president.id,
                                      is_primary=True))
        db.session.add(DepartmentLead(department_id=dept.id, employee_id=chief.id,
                                      is_primary=True))
        db.session.commit()
        clear_structure_cache()

    res = client.get("/api/structure")
    assert res.status_code == 200
    items = res.get_json()["items"]
    root = next(item for item in items if item["name"] == "Иерархия-верх")
    assert root["directCount"] == 1
    assert root["totalCount"] == 2
    assert root["lead"]["fullName"] == "Первый"
    assert len(root["children"]) == 1
    child = root["children"][0]
    assert child["name"] == "Иерархия-низ"
    assert child["directCount"] == 1
    assert child["lead"]["fullName"] == "Второй"


def test_employees_filter_by_manager(client, app):
    """Реестр сотрудников фильтруется по руководителю."""
    _login(client)
    with app.app_context():
        boss = _make_employee(app, "Руководитель", "Техническая служба")
        _make_employee(app, "Подчинённый", "Техническая служба", boss)
        _make_employee(app, "Другой сотрудник", "Техническая служба")
        boss_id = boss.id

    res = client.get(f"/api/employees?managerId={boss_id}")
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["items"][0]["fullName"] == "Подчинённый"
    assert data["items"][0]["managerName"] == "Руководитель"


def test_employee_update_sets_manager(client, app):
    """Руководитель назначается и снимается через PATCH."""
    _login(client)
    with app.app_context():
        boss = _make_employee(app, "Руководитель", "Техническая служба")
        sub = _make_employee(app, "Подчинённый", "Техническая служба")
        boss_id, sub_id = boss.id, sub.id

    res = client.patch(f"/api/employees/{sub_id}", json={"managerId": boss_id})
    assert res.status_code in (200, 204)
    res = client.get(f"/api/employees/{sub_id}")
    assert res.get_json()["managerName"] == "Руководитель"

    res = client.patch(f"/api/employees/{sub_id}", json={"managerId": None})
    assert res.status_code in (200, 204)
    res = client.get(f"/api/employees/{sub_id}")
    assert res.get_json()["managerName"] is None


def test_employee_cannot_be_own_manager(client, app):
    """Сотрудник не может быть руководителем самого себя."""
    _login(client)
    with app.app_context():
        emp = _make_employee(app, "Сотрудник", "Служба персонала")
        emp_id = emp.id

    res = client.patch(f"/api/employees/{emp_id}", json={"managerId": emp_id})
    assert res.status_code == 400
    assert "себя" in (res.get_json().get("message") or "")


def test_policy_facets_counts(client, app):
    """Счётчики быстрых фильтров реестра положений."""
    from app.models import PolicyDocument

    _login(client)
    with app.app_context():
        db.session.add(PolicyDocument(title="Положение 1", doc_type="Положение",
                                      action_status="ДЕЙСТВУЕТ", approval_status="УТВЕРЖДЕН"))
        db.session.add(PolicyDocument(title="Положение 2", doc_type="Положение",
                                      action_status="ДЕЙСТВУЕТ", approval_status="УТВЕРЖДЕН"))
        db.session.add(PolicyDocument(title="Приказ 1", doc_type="Приказ",
                                      action_status="НЕ ДЕЙСТВУЕТ", approval_status="ГОТОВИТСЯ"))
        db.session.commit()

    res = client.get("/api/policies/facets")
    assert res.status_code == 200
    data = res.get_json()
    # демо-данные тоже попадают в счётчики — сверяем относительные значения
    statuses = {item["value"]: item["count"] for item in data["actionStatus"]}
    assert statuses["ДЕЙСТВУЕТ"] >= 2
    assert statuses["НЕ ДЕЙСТВУЕТ"] >= 1
    types = {item["value"]: item["count"] for item in data["docType"]}
    assert types["Положение"] >= 2
    assert types["Приказ"] >= 1

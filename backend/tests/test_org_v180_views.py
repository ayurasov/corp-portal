"""Тесты четырёх представлений структуры и поиска (релиз 1.8.0, порция 4).

Проверяем:
  * список людей в ``GET /api/structure``: подразделение, вычисленный
    руководитель, счётчики подчинённых, ссылка на фото;
  * неактивные сотрудники в снимок не попадают;
  * действующие функциональные линии в людях и отсев линий с истёкшим и
    ещё не начавшимся периодом;
  * видимость функциональных линий: управляющий структурой видит все,
    остальные — только свои;
  * рост версии структуры при создании и снятии линии (снимок пересобирается
    без ручного сброса кэша);
  * плоские строки подразделений: путь, уровень, счётчики ветки;
  * выгрузку ``GET /api/structure/export``: заголовки, BOM, порядок дерева,
    фильтры по типу и подстроке, требование входа.

Фикстуры — общие из ``conftest.py`` (схема создаётся через ``create_all``,
CSRF выключен). В базе уже есть демо-данные, поэтому проверяем «свои» записи
по имени, а не общее количество. Работа с базой идёт внутри ``app.app_context()``,
как в остальных тестах структуры.
"""

import datetime as dt

import pytest

from app.extensions import db
from app.models import Department, DepartmentLead, Employee, ReportingLine
from app.org.snapshot import clear_structure_cache, flat_departments, get_structure_snapshot
from conftest import login, make_user

# Тесты не зависят от календаря: периоды считаются от «сейчас».
NOW = dt.datetime.utcnow()
DAY = dt.timedelta(days=1)


@pytest.fixture()
def portal(client):
    """Клиент с входом администратора и сброшенным кэшем снимка."""
    login(client)
    clear_structure_cache()
    return client


def _department(name, parent=None, kind="department", sort_order=100):
    """Отдел (в своей транзакции)."""
    d = Department(name=name, parent_id=parent.id if parent is not None else None,
                   kind=kind, sort_order=sort_order)
    db.session.add(d)
    db.session.commit()
    return d


def _employee(name, department=None, manager=None):
    """Сотрудник (в своей транзакции)."""
    e = Employee(full_name=name,
                 department_id=department.id if department is not None else None)
    if manager is not None:
        e.manager_id = manager.id
    db.session.add(e)
    db.session.commit()
    return e


def _lead(department, employee, primary=True):
    """Назначение руководителя отдела (в своей транзакции)."""
    assignment = DepartmentLead(department_id=department.id, employee_id=employee.id,
                                is_primary=primary)
    db.session.add(assignment)
    db.session.commit()
    return assignment


def _line(employee_id, manager_id, starts_at=None, ends_at=None):
    """Линия функционального подчинения (в своей транзакции)."""
    line = ReportingLine(employee_id=employee_id, manager_id=manager_id,
                          kind="functional", starts_at=starts_at, ends_at=ends_at)
    db.session.add(line)
    db.session.commit()
    return line


def _people(client):
    """Люди из ответа структуры: ``{ФИО: сотрудник}``."""
    data = client.get("/api/structure").get_json()
    return {person["fullName"]: person for person in data["people"]}


# --- люди в снимке -------------------------------------------------------

def test_structure_returns_people_with_resolved_manager(portal, app):
    """Руководитель сотрудника отдаётся уже вычисленным по правилам."""
    with app.app_context():
        root = _department("Проверка 4 — компания")
        child = _department("Проверка 4 — отдел", parent=root)
        boss = _employee("Проверка 4 — руководитель", department=root)
        _lead(child, boss)
        _employee("Проверка 4 — сотрудник", department=child)
        child_id, boss_id = child.id, boss.id
    clear_structure_cache()

    people = _people(portal)
    assert people["Проверка 4 — сотрудник"]["departmentId"] == child_id
    # явного руководителя нет, но по правилу это руководитель отдела
    assert people["Проверка 4 — сотрудник"]["managerId"] is None
    assert people["Проверка 4 — сотрудник"]["managerResolvedId"] == boss_id
    # у руководителя отдела своего руководителя нет: выше — корень без назначения
    assert people["Проверка 4 — руководитель"]["managerResolvedId"] is None
    assert people["Проверка 4 — руководитель"]["directReports"] == 1
    assert people["Проверка 4 — сотрудник"]["directReports"] == 0
    assert people["Проверка 4 — сотрудник"]["photoUrl"] is None


def test_explicit_manager_wins_over_department_lead(portal, app):
    """Явный руководитель из карточки важнее руководителя отдела."""
    with app.app_context():
        department = _department("Проверка 4 — явный")
        lead = _employee("Проверка 4 — начальник отдела", department=department)
        _lead(department, lead)
        curator = _employee("Проверка 4 — куратор")
        _employee("Проверка 4 — подопечный", department=department, manager=curator)
        curator_id = curator.id
    clear_structure_cache()

    people = _people(portal)
    assert people["Проверка 4 — подопечный"]["managerId"] == curator_id
    assert people["Проверка 4 — подопечный"]["managerResolvedId"] == curator_id


def test_inactive_employee_is_not_in_people(portal, app):
    """Уволенный сотрудник в снимок не попадает — и не «руководит» в схеме."""
    with app.app_context():
        active = _employee("Проверка 4 — активный")
        gone = _employee("Проверка 4 — уволенный", manager=active)
        gone.is_active = False
        db.session.commit()
    clear_structure_cache()

    people = _people(portal)
    assert "Проверка 4 — уволенный" not in people
    # уволенный не считается подчинённым активного руководителя
    assert people["Проверка 4 — активный"]["directReports"] == 0


def test_photo_url_is_returned_for_employee_with_photo(portal, app):
    """Ссылка на фото отдаётся только когда файл загружен."""
    with app.app_context():
        employee = _employee("Проверка 4 — с фото")
        employee.photo_file = "emp_1_abcdef12.jpg"
        db.session.commit()
        employee_id = employee.id
    clear_structure_cache()

    people = _people(portal)
    assert people["Проверка 4 — с фото"]["photoUrl"] == f"/api/photos/{employee_id}.jpg"


# --- функциональные линии ------------------------------------------------

def test_only_active_functional_lines_are_in_people(portal, app):
    """В людях видны только линии с открытым периодом."""
    with app.app_context():
        worker = _employee("Проверка 4 — функциональный подчинённый")
        boss = _employee("Проверка 4 — функциональный руководитель")
        expired = _employee("Проверка 4 — линия истекла")
        future = _employee("Проверка 4 — линия впереди")
        _line(worker.id, boss.id)
        _line(expired.id, boss.id, starts_at=NOW - 2 * DAY, ends_at=NOW - DAY)
        _line(future.id, boss.id, starts_at=NOW + DAY)
        boss_id = boss.id
    clear_structure_cache()

    people = _people(portal)
    assert people["Проверка 4 — функциональный подчинённый"]["functionalManagerIds"] == [boss_id]
    assert people["Проверка 4 — линия истекла"]["functionalManagerIds"] == []
    assert people["Проверка 4 — линия впереди"]["functionalManagerIds"] == []
    assert people["Проверка 4 — функциональный руководитель"]["functionalReports"] == 1


def test_functional_line_visibility_for_regular_user(client, app):
    """Обычный пользователь видит только линии, где участвует его сотрудник."""
    with app.app_context():
        me = _employee("Проверка 4 — я")
        other = _employee("Проверка 4 — чужой подчинённый")
        boss = _employee("Проверка 4 — общий руководитель")
        _line(other.id, boss.id)
        _line(me.id, boss.id)
        user = make_user("viewer-views", role="user")
        user.employee_id = me.id
        db.session.commit()
        boss_id = boss.id
    clear_structure_cache()
    login(client, "viewer-views", "user123")

    people = _people(client)
    # своя линия видна
    assert people["Проверка 4 — я"]["functionalManagerIds"] == [boss_id]
    # чужая линия скрыта, счётчик функциональных подчинённых — тоже
    assert people["Проверка 4 — чужой подчинённый"]["functionalManagerIds"] == []
    assert people["Проверка 4 — общий руководитель"]["functionalReports"] == 0
    # вычисленный руководитель при этом не прячется
    assert "managerResolvedId" in people["Проверка 4 — я"]


def test_functional_line_visibility_for_structure_manager(portal, app):
    """Управляющий структурой видит все линии."""
    with app.app_context():
        worker = _employee("Проверка 4 — подчинённый админа")
        boss = _employee("Проверка 4 — руководитель админа")
        _line(worker.id, boss.id)
        boss_id = boss.id
    clear_structure_cache()

    people = _people(portal)
    assert people["Проверка 4 — подчинённый админа"]["functionalManagerIds"] == [boss_id]
    assert people["Проверка 4 — руководитель админа"]["functionalReports"] == 1


def test_line_create_and_delete_bump_structure_version(client, app):
    """Создание и снятие линии пересобирают снимок без ручного сброса кэша."""
    login(client)
    clear_structure_cache()
    with app.app_context():
        worker = _employee("Проверка 4 — линия через API")
        boss = _employee("Проверка 4 — руководитель через API")
        worker_id, boss_id = worker.id, boss.id
    before = client.get("/api/structure").get_json()["version"]

    res = client.post("/api/reporting-lines",
                      json={"employeeId": worker_id, "managerId": boss_id})
    assert res.status_code == 201
    line_id = res.get_json()["id"]
    after = client.get("/api/structure").get_json()
    assert after["version"] != before
    people = {person["fullName"]: person for person in after["people"]}
    assert people["Проверка 4 — линия через API"]["functionalManagerIds"] == [boss_id]

    res = client.delete(f"/api/reporting-lines/{line_id}")
    assert res.status_code == 204
    data = client.get("/api/structure").get_json()
    people = {person["fullName"]: person for person in data["people"]}
    assert people["Проверка 4 — линия через API"]["functionalManagerIds"] == []


# --- плоские строки и выгрузка ------------------------------------------

def test_flat_departments_rows(app):
    """Плоские строки несут путь от корня, уровень и счётчики ветки."""
    with app.app_context():
        root = _department("Проверка 4 — корень")
        branch = _department("Проверка 4 — ветка", parent=root)
        _department("Проверка 4 — лист", parent=branch)
        boss = _employee("Проверка 4 — руководитель ветки", department=branch)
        _lead(branch, boss)
        clear_structure_cache()
        rows = flat_departments(get_structure_snapshot())

    by_name = {row["name"]: row for row in rows}
    assert by_name["Проверка 4 — лист"]["path"] == \
        "Проверка 4 — корень / Проверка 4 — ветка / Проверка 4 — лист"
    assert by_name["Проверка 4 — лист"]["parentPath"] == \
        "Проверка 4 — корень / Проверка 4 — ветка"
    assert by_name["Проверка 4 — лист"]["level"] == 3
    assert by_name["Проверка 4 — ветка"]["childCount"] == 1
    assert by_name["Проверка 4 — ветка"]["branchUnitCount"] == 1
    assert by_name["Проверка 4 — корень"]["branchUnitCount"] == 2
    assert by_name["Проверка 4 — ветка"]["leadName"] == "Проверка 4 — руководитель ветки"
    assert by_name["Проверка 4 — корень"]["leadName"] == ""
    # порядок дерева: родитель раньше потомка
    order = [row["name"] for row in rows]
    assert order.index("Проверка 4 — корень") < order.index("Проверка 4 — ветка") \
        < order.index("Проверка 4 — лист")


def test_structure_export_csv(portal, app):
    """Выгрузка отдаёт CSV с BOM, заголовками и строками в порядке дерева."""
    with app.app_context():
        root = _department("Проверка 4 — выгрузка")
        _department("Проверка 4 — выгрузка отдел", parent=root, kind="служба")
        clear_structure_cache()
        total = len(flat_departments(get_structure_snapshot()))

    res = portal.get("/api/structure/export")
    assert res.status_code == 200
    assert res.mimetype == "text/csv"
    assert "structure.csv" in res.headers["Content-Disposition"]
    text = res.data.decode("utf-8")
    assert text.startswith("\ufeff")
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line]
    headers = lines[0].split(";")
    assert headers[:4] == ["Путь", "Название", "Тип", "Уровень"]
    assert "Всего в ветке" in headers
    body = lines[1:]
    assert len(body) == total
    paths = [line.split(";")[0] for line in body]
    assert "Проверка 4 — выгрузка" in paths
    assert "Проверка 4 — выгрузка / Проверка 4 — выгрузка отдел" in paths
    # родитель раньше вложенного отдела
    assert paths.index("Проверка 4 — выгрузка") < \
        paths.index("Проверка 4 — выгрузка / Проверка 4 — выгрузка отдел")


def test_structure_export_filters(portal, app):
    """Фильтры ``kind`` и ``q`` повторяют фильтры таблицы."""
    with app.app_context():
        _department("Проверка 4 — фильтр служба", kind="служба")
        _department("Проверка 4 — фильтр отдел", kind="department")
    clear_structure_cache()

    res = portal.get("/api/structure/export", query_string={"kind": "служба"})
    text = res.data.decode("utf-8")
    assert "Проверка 4 — фильтр служба" in text
    assert "Проверка 4 — фильтр отдел" not in text

    res = portal.get("/api/structure/export", query_string={"q": "фильтр отдел"})
    text = res.data.decode("utf-8")
    assert "Проверка 4 — фильтр отдел" in text
    assert "Проверка 4 — фильтр служба" not in text

    res = portal.get("/api/structure/export", query_string={"q": "нет такой строки"})
    text = res.data.decode("utf-8")
    lines = [line for line in text.lstrip("\ufeff").splitlines() if line]
    assert len(lines) == 1      # только заголовок


def test_structure_export_requires_login(client):
    """Без входа выгрузка недоступна."""
    assert client.get("/api/structure/export").status_code == 401


def test_structure_requires_login(client):
    """Без входа структура с людьми недоступна."""
    assert client.get("/api/structure").status_code == 401

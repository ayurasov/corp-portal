"""Тесты сквозного перехода на идентификатор подразделения (релиз 1.8.0, порция 2).

Название отдела перестаёт быть глобально уникальным: одноимённые отделы
стоят в разных ветках структуры. Поэтому контур (фильтры каталога, карточка
сотрудника, справочник подразделений, реестр обязанностей, учётные записи,
открытый API v1, синхронизация) работает по идентификатору, а название
остаётся обратной совместимостью.

Проверяем:
  * в полезной нагрузке сотрудника есть departmentId;
  * фильтры каталога по departmentId и departmentIds;
  * фильтр по названию — без учёта регистра и по всем одноимённым отделам;
  * приоритет идентификатора над названием;
  * запись сотрудника по departmentId, в том числе очистка отдела;
  * несуществующий departmentId — 400, неоднозначное название — 409;
  * путь от корня в справочнике подразделений;
  * фильтр обязанностей и учётных записей по departmentId;
  * parentId в открытом API v1;
  * синхронизация: одноимённые отделы — значение отдела не применяется,
    а причина попадает в журнал запуска.

Фикстуры — общие из ``conftest.py`` (схема создаётся через ``create_all``,
CSRF выключен).

Примечание об одноимённых отделах: уникальность названия в базе пока
сравнивается с учётом регистра, поэтому тёзки создаются названиями,
различающимися регистром — для портала это одно и то же название.
"""

from urllib.parse import quote

import pytest

from app.extensions import db
from app.models import Department, Duty, Employee
from app.org import rules
from app.sync.appliers import employees as employees_applier
from app.sync.types import ACTION_SKIPPED, SourceSpec
from conftest import login, make_user


@pytest.fixture()
def portal(client):
    """Клиент с входом администратора."""
    login(client)
    return client


def _department(name, parent=None):
    """Отдел (в своей транзакции)."""
    d = Department(name=name, parent_id=parent.id if parent is not None else None)
    db.session.add(d)
    db.session.commit()
    return d


def _employee(name, department=None):
    """Сотрудник (в своей транзакции)."""
    e = Employee(full_name=name,
                 department_id=department.id if department is not None else None)
    db.session.add(e)
    db.session.commit()
    return e


# --- полезная нагрузка сотрудника ---

def test_employee_payload_contains_department_id(portal, app):
    """В карточке сотрудника есть идентификатор отдела."""
    with app.app_context():
        department = _department("Отдел-идентификатор")
        employee = _employee("Сотрудник отдела", department)
        department_id, employee_id = department.id, employee.id

    res = portal.get(f"/api/employees/{employee_id}")
    assert res.status_code == 200
    data = res.get_json()
    assert data["departmentId"] == department_id
    assert data["department"] == "Отдел-идентификатор"

    res = portal.get("/api/employees?perPage=500")
    item = next(i for i in res.get_json()["items"] if i["id"] == employee_id)
    assert item["departmentId"] == department_id

    res = portal.get("/api/employees/directory")
    item = next(i for i in res.get_json()["items"] if i["id"] == employee_id)
    assert item["departmentId"] == department_id


# --- фильтры каталога ---

def test_employees_filter_by_department_id(portal, app):
    """Отбор по идентификатору отдела оставляет только его сотрудников."""
    with app.app_context():
        first = _department("Фильтр-первый")
        second = _department("Фильтр-второй")
        _employee("Сотрудник первого отдела", first)
        _employee("Сотрудник второго отдела", second)
        first_id = first.id

    res = portal.get(f"/api/employees?departmentId={first_id}&perPage=500")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert [i["fullName"] for i in items] == ["Сотрудник первого отдела"]

    # несуществующий отдел — пустая выборка, а не ошибка
    res = portal.get("/api/employees?departmentId=999999&perPage=500")
    assert res.status_code == 200
    assert res.get_json()["items"] == []


def test_employees_filter_by_department_ids(portal, app):
    """Отбор по списку идентификаторов — через запятую."""
    with app.app_context():
        first = _department("Список-первый")
        second = _department("Список-второй")
        third = _department("Список-третий")
        _employee("Сотрудник первого", first)
        _employee("Сотрудник второго", second)
        _employee("Сотрудник третьего", third)
        first_id, second_id = first.id, second.id

    res = portal.get(f"/api/employees?departmentIds={first_id},{second_id}&perPage=500")
    assert res.status_code == 200
    names = {i["fullName"] for i in res.get_json()["items"]}
    assert names == {"Сотрудник первого", "Сотрудник второго"}


def test_employees_filter_by_department_name_ignores_case(portal, app):
    """Фильтр по названию работает без учёта регистра."""
    with app.app_context():
        department = _department("Служба кадров")
        _employee("Сотрудник службы кадров", department)

    res = portal.get("/api/employees?department=служба%20кадров&perPage=500")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert [i["fullName"] for i in items] == ["Сотрудник службы кадров"]

    res = portal.get("/api/employees?departments=СЛУЖБА%20КАДРОВ&perPage=500")
    assert [i["fullName"] for i in res.get_json()["items"]] == ["Сотрудник службы кадров"]


def test_employees_filter_prefers_id_over_name(portal, app):
    """Идентификатор важнее названия: названия игнорируются."""
    with app.app_context():
        first = _department("Приоритет-первый")
        second = _department("Приоритет-второй")
        _employee("Сотрудник первого", first)
        _employee("Сотрудник второго", second)
        first_id, second_name = first.id, second.name

    res = portal.get(f"/api/employees?departmentId={first_id}"
                     f"&department={second_name}&perPage=500")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert [i["fullName"] for i in items] == ["Сотрудник первого"]


# --- запись сотрудника ---

def test_employee_department_id_is_applied(portal, app):
    """Отдел сотрудника задаётся идентификатором."""
    with app.app_context():
        department = _department("Отдел-по-идентификатору")
        department_id = department.id

    res = portal.post("/api/employees", json={
        "fullName": "Новый сотрудник", "departmentId": department_id})
    assert res.status_code == 201
    data = res.get_json()
    assert data["departmentId"] == department_id
    assert data["department"] == "Отдел-по-идентификатору"


def test_employee_patch_moves_and_clears_department(portal, app):
    """Идентификатор переносит сотрудника, пустой — очищает отдел."""
    with app.app_context():
        first = _department("Перенос-первый")
        second = _department("Перенос-второй")
        employee = _employee("Переносимый сотрудник", first)
        employee_id, first_id, second_id = employee.id, first.id, second.id

    res = portal.patch(f"/api/employees/{employee_id}",
                       json={"departmentId": second_id})
    assert res.status_code == 200
    assert res.get_json()["departmentId"] == second_id

    res = portal.patch(f"/api/employees/{employee_id}", json={"departmentId": None})
    assert res.status_code == 200
    assert res.get_json()["departmentId"] is None

    with app.app_context():
        assert db.session.get(Employee, employee_id).department_id is None


def test_unknown_department_id_is_rejected(portal, app):
    """Несуществующий отдел по идентификатору — 400."""
    with app.app_context():
        employee = _employee("Сотрудник без отдела")
        employee_id = employee.id

    res = portal.patch(f"/api/employees/{employee_id}",
                       json={"departmentId": 999999})
    assert res.status_code == 400
    assert "не найдено" in (res.get_json().get("message") or "")

    res = portal.post("/api/employees", json={
        "fullName": "Сотрудник с несуществующим отделом",
        "departmentId": 999999})
    assert res.status_code == 400


def test_ambiguous_department_name_conflicts(portal, app):
    """Неоднозначное название отдела — 409, а по названию видны оба отдела."""
    with app.app_context():
        parent = _department("Тёзки-родитель")
        # названия отличаются регистром: для портала это одно название
        first = _department("Тёзки отдел", parent=parent)
        second = _department("тёзки отдел", parent=parent)
        employee = _employee("Сотрудник тёзок", first)
        _employee("Сотрудник тёзок-2", second)
        employee_id = employee.id

    res = portal.patch(f"/api/employees/{employee_id}",
                       json={"department": "Тёзки отдел"})
    assert res.status_code == 409
    message = res.get_json().get("message") or ""
    assert "неоднозначно" in message and "departmentId" in message

    # по названию в выборку попадают сотрудники обоих одноимённых отделов
    res = portal.get(f"/api/employees?department={quote('Тёзки отдел')}&perPage=500")
    assert res.status_code == 200
    names = sorted(i["fullName"] for i in res.get_json()["items"])
    assert names == ["Сотрудник тёзок", "Сотрудник тёзок-2"]


def test_department_id_wins_over_name_on_write(portal, app):
    """В одной записи отдел задаётся идентификатором, даже если есть название."""
    with app.app_context():
        first = _department("Запись-первый")
        second = _department("Запись-второй")
        employee = _employee("Сотрудник записи", first)
        employee_id, second_id = employee.id, second.id

    res = portal.patch(f"/api/employees/{employee_id}", json={
        "departmentId": second_id, "department": "Запись-первый"})
    assert res.status_code == 200
    assert res.get_json()["departmentId"] == second_id


# --- справочник подразделений ---

def test_directories_contain_path(portal, app):
    """В справочнике подразделений есть путь от корня."""
    with app.app_context():
        parent = _department("Служба кадров-тест")
        child = _department("Отдел кадров-тест", parent=parent)
        child_id = child.id

    res = portal.get("/api/directories")
    assert res.status_code == 200
    departments = res.get_json()["departments"]
    item = next(d for d in departments if d["id"] == child_id)
    assert item["path"] == "Служба кадров-тест / Отдел кадров-тест"
    # корневой отдел — путь из одного уровня
    root = next(d for d in departments if d["name"] == "Служба кадров-тест")
    assert root["path"] == "Служба кадров-тест"


def test_department_path_survives_cycle():
    """Битая цепочка родителей не зацикливает сборку пути."""
    departments = {
        1: {"id": 1, "name": "Первый", "parent_id": 2},
        2: {"id": 2, "name": "Второй", "parent_id": 1},
    }
    path = rules.department_path(1, departments)
    assert path.split(" / ") == ["Второй", "Первый"]


# --- обязанности ---

def test_duties_filter_by_department_id(portal, app):
    """Обязанности отбираются по идентификатору отдела."""
    with app.app_context():
        department = _department("Отдел-обязанностей")
        other = _department("Другой отдел-обязанностей")
        db.session.add(Duty(title="Обязанность отдела", status="ДЕЙСТВУЕТ",
                            department_name=department.name))
        db.session.add(Duty(title="Чужая обязанность", status="ДЕЙСТВУЕТ",
                            department_name=other.name))
        db.session.commit()
        department_id = department.id

    res = portal.get(f"/api/duties?departmentId={department_id}&perPage=500")
    assert res.status_code == 200
    titles = [d["title"] for d in res.get_json()["items"]]
    assert titles == ["Обязанность отдела"]

    # несуществующий отдел — пустая выборка, а не ошибка
    res = portal.get("/api/duties?departmentId=999999&perPage=500")
    assert res.status_code == 200
    assert res.get_json()["items"] == []


# --- учётные записи ---

def test_users_filter_by_department_id(portal, app):
    """Учётные записи отбираются по сотрудникам отдела."""
    with app.app_context():
        department = _department("Отдел-учёток")
        other = _department("Другой отдел-учёток")
        employee = _employee("Сотрудник учётки", department)
        outsider = _employee("Сотрудник другой учётки", other)
        user = make_user("filter.user")
        user.employee_id = employee.id
        outsider_user = make_user("outsider.user")
        outsider_user.employee_id = outsider.id
        db.session.commit()
        department_id = department.id

    res = portal.get(f"/api/users?departmentId={department_id}&perPage=500")
    assert res.status_code == 200
    logins = [u["login"] for u in res.get_json()["items"]]
    assert logins == ["filter.user"]

    # та же выборка — в выгрузке CSV
    res = portal.get(f"/api/users/export?departmentId={department_id}")
    assert res.status_code == 200
    text = res.get_data(as_text=True)
    assert "filter.user" in text
    assert "outsider.user" not in text


# --- открытый API v1 ---

def test_open_api_org_structure_contains_parent_id(portal, app):
    """В открытом API у отдела есть родитель."""
    with app.app_context():
        parent = _department("Родитель-API")
        child = _department("Ребёнок-API", parent=parent)
        parent_id, child_id = parent.id, child.id

    res = portal.post("/api/integrations/keys", json={
        "name": "Проверка структуры", "app": "todo-planner",
        "scopes": ["org.read"]})
    assert res.status_code == 201
    token = res.get_json()["token"]

    res = portal.get("/api/integrations/v1/org-structure",
                     headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    departments = res.get_json()["departments"]
    item = next(d for d in departments if d["id"] == child_id)
    assert item["parentId"] == parent_id
    root = next(d for d in departments if d["id"] == parent_id)
    assert root["parentId"] is None


# --- синхронизация ---

def test_sync_does_not_apply_ambiguous_department(app):
    """Одноимённые отделы: значение отдела не применяется, причина в журнале."""
    with app.app_context():
        # демо-данные содержат «Техническая служба» — второй отдел с тем же
        # названием (в другом регистре) делает название неоднозначным
        db.session.add(Department(name="техническая служба"))
        db.session.commit()

        spec = SourceSpec(name="employees", title="Сотрудники", entity="employee",
                          list_name="{test}")
        row = {
            "_id": "901",
            "ows_ID": "901",
            "ows_NameOrTitle": "Синхронизированный.jpg",
            "ows_MetaInfo": "vti_title:SW|Синхронизированный\r\n"
                            "Подразделение:SW|Техническая служба\r\n",
        }
        result = employees_applier.apply(spec, [row])
        db.session.commit()

        record = Employee.query.filter_by(source_id="901").first()
        assert record is not None
        # отдел не применён — у сотрудника остался прежний (пустой)
        assert record.department_id is None

        skipped = [c for c in result.changes if c.action == ACTION_SKIPPED]
        assert len(skipped) == 1
        assert "Отдел не применён" in skipped[0].summary
        assert "несколько отделов" in skipped[0].summary
        assert skipped[0].source_id == "901"


def test_sync_resolves_single_department_by_name(app):
    """Единственный отдел с таким названием — применяется, как раньше."""
    with app.app_context():
        spec = SourceSpec(name="employees", title="Сотрудники", entity="employee",
                          list_name="{test}")
        row = {
            "_id": "902",
            "ows_ID": "902",
            "ows_NameOrTitle": "Синхронизированный-2.jpg",
            "ows_MetaInfo": "vti_title:SW|Синхронизированный-2\r\n"
                            "Подразделение:SW|Техническая служба\r\n",
        }
        result = employees_applier.apply(spec, [row])
        db.session.commit()

        record = Employee.query.filter_by(source_id="902").first()
        assert record.department_id is not None
        assert record.department.name == "Техническая служба"
        assert not [c for c in result.changes if c.action == ACTION_SKIPPED]

"""Тесты релиза 1.8.0 «Структура компании: сложность и удобство».

Проверяем:
  * тип, порядок и признак «никому не подчиняется» у отдела;
  * назначение руководителей отдела и то, что основной руководитель один;
  * правило непосредственного руководителя по всей цепочке
    (явный → руководитель отдела → предок → обрыв цепочки → нет руководителя);
  * цикл в дереве отделов и цикл в подчинении — 409;
  * превышение предельной глубины структуры — 409;
  * счётчики штата отдела, ветки и подчинения;
  * рост версии структуры и пересборку снимка;
  * события аудита по отделам и руководителям и фильтр по сущности;
  * назначение руководителем сотрудника из другого отдела.

Фикстуры — общие из ``conftest.py`` (схема создаётся через ``create_all``,
CSRF выключен).
"""

import pytest

from app.extensions import db
from app.models import Department, DepartmentLead, Employee
from app.org import rules
from app.org.snapshot import clear_structure_cache
from conftest import login


@pytest.fixture()
def structure(client, app):
    """Вход администратором и сброс кэша снимка структуры."""
    login(client)
    clear_structure_cache()
    return client


def _department(name, parent=None, kind="department", sort_order=100,
                reports_to_none=False):
    """Создаёт отдел (в своей транзакции)."""
    d = Department(name=name, parent_id=parent.id if parent is not None else None,
                   kind=kind, sort_order=sort_order, reports_to_none=reports_to_none)
    db.session.add(d)
    db.session.commit()
    return d


def _employee(name, department=None, manager=None):
    """Создаёт сотрудника (в своей транзакции)."""
    e = Employee(full_name=name,
                 department_id=department.id if department is not None else None)
    if manager is not None:
        e.manager_id = manager.id
    db.session.add(e)
    db.session.commit()
    return e


def _node(items, name):
    """Узел дерева структуры по названию."""
    for item in items:
        if item["name"] == name:
            return item
        found = _node(item.get("children") or [], name)
        if found is not None:
            return found
    return None


# --- тип, порядок, признак «никому не подчиняется» ---

def test_department_kind_and_sort_order(structure, app):
    """Тип и порядок отдела задаются и меняются."""
    res = structure.post("/api/departments",
                         json={"name": "Отдел-1", "kind": "division", "sortOrder": 5})
    assert res.status_code == 201
    dept_id = res.get_json()["id"]
    with app.app_context():
        d = db.session.get(Department, dept_id)
        assert d.kind == "division"
        assert d.sort_order == 5
        assert d.reports_to_none is False

    res = structure.patch(f"/api/departments/{dept_id}",
                          json={"kind": "unit", "sortOrder": 7, "reportsToNone": True})
    assert res.status_code == 204
    with app.app_context():
        d = db.session.get(Department, dept_id)
        assert d.kind == "unit"
        assert d.sort_order == 7
        assert d.reports_to_none is True


def test_department_kind_is_limited_to_32_characters(structure):
    """Тип отдела длиннее 32 символов — ошибка."""
    res = structure.post("/api/departments", json={"name": "Отдел-длинный",
                                                    "kind": "x" * 33})
    assert res.status_code == 400
    assert "32" in (res.get_json().get("message") or "")


# --- назначения руководителей ---

def test_only_one_primary_lead(structure, app):
    """Основной руководитель отдела ровно один."""
    with app.app_context():
        dept = _department("Отдел-лиды")
        first = _employee("Первый руководитель", dept)
        second = _employee("Второй руководитель", dept)
        dept_id, first_id, second_id = dept.id, first.id, second.id

    res = structure.post(f"/api/departments/{dept_id}/leads",
                         json={"employeeId": first_id, "isPrimary": True})
    assert res.status_code == 201
    res = structure.post(f"/api/departments/{dept_id}/leads",
                         json={"employeeId": second_id, "isPrimary": True})
    assert res.status_code == 201

    res = structure.get(f"/api/departments/{dept_id}/leads")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(items) == 2
    primary = [item for item in items if item["isPrimary"]]
    assert len(primary) == 1
    assert primary[0]["employeeId"] == second_id
    assert primary[0]["fullName"] == "Второй руководитель"
    assert primary[0]["createdAt"]


def test_duplicate_lead_assignment_conflicts(structure, app):
    """Повторное назначение того же сотрудника — 409."""
    with app.app_context():
        dept = _department("Отдел-повтор")
        employee = _employee("Руководитель", dept)
        dept_id, employee_id = dept.id, employee.id
    assert structure.post(f"/api/departments/{dept_id}/leads",
                          json={"employeeId": employee_id}).status_code == 201
    res = structure.post(f"/api/departments/{dept_id}/leads",
                         json={"employeeId": employee_id})
    assert res.status_code == 409


def test_lead_removal(structure, app):
    """Назначение руководителя снимается."""
    with app.app_context():
        dept = _department("Отдел-снятие")
        employee = _employee("Руководитель", dept)
        dept_id, employee_id = dept.id, employee.id
    structure.post(f"/api/departments/{dept_id}/leads",
                   json={"employeeId": employee_id, "isPrimary": True})
    res = structure.delete(f"/api/departments/{dept_id}/leads/{employee_id}")
    assert res.status_code == 204
    res = structure.get(f"/api/departments/{dept_id}/leads")
    assert res.get_json()["items"] == []


def test_missing_department_or_employee_is_404(structure, app):
    """Несуществующий отдел или сотрудник — 404."""
    with app.app_context():
        dept = _department("Отдел-404")
        employee = _employee("Сотрудник", dept)
        dept_id, employee_id = dept.id, employee.id
    assert structure.get("/api/departments/999999/leads").status_code == 404
    assert structure.post("/api/departments/999999/leads",
                          json={"employeeId": employee_id}).status_code == 404
    assert structure.post(f"/api/departments/{dept_id}/leads",
                          json={"employeeId": 999999}).status_code == 404
    assert structure.delete(
        f"/api/departments/{dept_id}/leads/{employee_id}").status_code == 404


def test_lead_from_another_department_allowed(structure, app):
    """Руководителем отдела может быть сотрудник из другого отдела."""
    with app.app_context():
        first = _department("Отдел-владелец")
        second = _department("Отдел-чужой")
        outsider = _employee("Руководитель из другого отдела", second)
        first_id, second_id, outsider_id = first.id, second.id, outsider.id
    res = structure.post(f"/api/departments/{first_id}/leads",
                         json={"employeeId": outsider_id, "isPrimary": True})
    assert res.status_code == 201
    res = structure.get(f"/api/departments/{first_id}/leads")
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["employeeId"] == outsider_id
    assert items[0]["isPrimary"] is True
    # назначение не появилось у отдела сотрудника
    res = structure.get(f"/api/departments/{second_id}/leads")
    assert res.get_json()["items"] == []


# --- правило непосредственного руководителя ---

def test_resolve_manager_walks_the_whole_chain():
    """Правило руководителя: явный → отдел → предок → обрыв цепочки."""
    departments = {
        1: {"id": 1, "parent_id": None, "reports_to_none": False},
        2: {"id": 2, "parent_id": 1, "reports_to_none": False},
        3: {"id": 3, "parent_id": 2, "reports_to_none": True},
        4: {"id": 4, "parent_id": 1, "reports_to_none": False},
    }
    # основные руководители отделов 1 и 2
    leads = {1: 11, 2: 12}
    employees = {11: {"id": 11}, 12: {"id": 12}}

    # 1. явный руководитель (активный) — главный
    assert rules.resolve_manager({"id": 20, "manager_id": 11, "department_id": 3},
                                  leads, departments, employees) == 11
    # 2. явный руководитель неактивен — ищем дальше по правилам
    assert rules.resolve_manager({"id": 21, "manager_id": 99, "department_id": 2},
                                  leads, departments, employees) == 12
    # 3. руководитель своего отдела
    assert rules.resolve_manager({"id": 22, "manager_id": None, "department_id": 2},
                                  leads, departments, employees) == 12
    # 4. подъём к ближайшему предку с руководителем
    assert rules.resolve_manager({"id": 23, "manager_id": None, "department_id": 4},
                                  leads, departments, employees) == 11
    # 5. отдел обрывает цепочку — руководителя нет
    assert rules.resolve_manager({"id": 24, "manager_id": None, "department_id": 3},
                                  leads, departments, employees) is None
    # 6. руководитель отдела подчиняется руководителю вышестоящего отдела
    assert rules.resolve_manager({"id": 12, "manager_id": None, "department_id": 2},
                                  leads, departments, employees) == 11
    # 7. сотрудник без отдела — руководителя нет
    assert rules.resolve_manager({"id": 25, "manager_id": None, "department_id": None},
                                  leads, departments, employees) is None


def test_resolve_manager_ignores_inactive_manager():
    """Неактивный явный руководитель не считается руководителем."""
    departments = {1: {"id": 1, "parent_id": None, "reports_to_none": False}}
    employees = {11: {"id": 11, "is_active": True}}
    assert rules.resolve_manager({"id": 20, "manager_id": 11, "department_id": 1},
                                  {}, departments, employees) == 11
    assert rules.resolve_manager({"id": 20, "manager_id": 77, "department_id": 1},
                                  {}, departments, employees) is None


# --- циклы ---

def test_department_cycle_rejected(structure, app):
    """Отдел нельзя вложить в себя или в свой отдел — 409."""
    with app.app_context():
        root = _department("Корень")
        child = _department("Ребёнок", parent=root)
        grand = _department("Внук", parent=child)
        root_id, child_id, grand_id = root.id, child.id, grand.id

    res = structure.patch(f"/api/departments/{root_id}", json={"parentId": grand_id})
    assert res.status_code == 409
    assert "вложен" in (res.get_json().get("message") or "")

    res = structure.patch(f"/api/departments/{child_id}", json={"parentId": child_id})
    assert res.status_code == 409


def test_reporting_cycle_rejected(structure, app):
    """Подчинение нельзя замкнуть — 409."""
    with app.app_context():
        boss = _employee("Руководитель")
        sub = _employee("Подчинённый", manager=boss)
        boss_id, sub_id = boss.id, sub.id

    res = structure.patch(f"/api/employees/{boss_id}", json={"managerId": sub_id})
    assert res.status_code == 409


def test_employee_cannot_be_own_manager_still(structure, app):
    """Прежняя проверка «нельзя быть руководителем самого себя» осталась."""
    with app.app_context():
        employee = _employee("Сотрудник")
        employee_id = employee.id
    res = structure.patch(f"/api/employees/{employee_id}", json={"managerId": employee_id})
    assert res.status_code == 400
    assert "себя" in (res.get_json().get("message") or "")


# --- предельная глубина ---

def test_depth_limit_rejected(structure):
    """Превышение предельной глубины структуры — 409."""
    res = structure.patch("/api/settings", json={"org_max_depth": 2})
    assert res.status_code == 200

    res = structure.post("/api/departments", json={"name": "Уровень 1"})
    assert res.status_code == 201
    first_id = res.get_json()["id"]
    res = structure.post("/api/departments", json={"name": "Уровень 2",
                                                   "parentId": first_id})
    assert res.status_code == 201
    second_id = res.get_json()["id"]

    res = structure.post("/api/departments", json={"name": "Уровень 3",
                                                   "parentId": second_id})
    assert res.status_code == 409
    assert "Глубина" in (res.get_json().get("message") or "")


def test_max_depth_setting_is_validated(structure):
    """Настройка предельной глубины проверяется по диапазону."""
    res = structure.patch("/api/settings", json={"org_max_depth": 1})
    assert res.status_code == 400
    assert "org_max_depth" in (res.get_json().get("message") or "")
    res = structure.patch("/api/settings", json={"org_max_depth": 31})
    assert res.status_code == 400
    res = structure.patch("/api/settings", json={"org_max_depth": 5})
    assert res.status_code == 200


# --- счётчики ---

def test_structure_counters(structure, app):
    """Штат отдела, штат ветки, прямые подчинённые и сотрудники без руководителя."""
    with app.app_context():
        top = _department("Верхний отдел")
        child = _department("Нижний отдел", parent=top)
        lonely = _department("Одинокий отдел")
        boss = _employee("Руководитель", top)
        _employee("Сотрудник отдела", top, manager=boss)
        _employee("Сотрудник вложенного", child)
        _employee("Сотрудник без руководителя", lonely)
        top_id, boss_id = top.id, boss.id

    res = structure.post(f"/api/departments/{top_id}/leads",
                         json={"employeeId": boss_id, "isPrimary": True})
    assert res.status_code == 201

    res = structure.get("/api/structure")
    assert res.status_code == 200
    items = res.get_json()["items"]
    top_node = _node(items, "Верхний отдел")
    child_node = _node(items, "Нижний отдел")
    lonely_node = _node(items, "Одинокий отдел")

    # штат отдела и штат ветки
    assert top_node["directCount"] == 2
    assert top_node["totalCount"] == 3
    assert child_node["directCount"] == 1
    assert child_node["totalCount"] == 1

    # прямые подчинённые основного руководителя — по всей компании:
    # сотрудник вложенного отдела тоже подчиняется руководителю верхнего
    assert top_node["directReports"] == 2
    assert child_node["directReports"] == 0
    # руководитель корневого отдела самому не подчиняется — по правилу
    # руководителя у него нет
    assert top_node["staffWithoutLead"] == 1
    # сотрудник вложенного отдела руководителя находит в вышестоящем отделе
    assert child_node["staffWithoutLead"] == 0

    # у отдела без руководителей сотрудник остаётся без руководителя
    assert lonely_node["directReports"] == 0
    assert lonely_node["staffWithoutLead"] == 1

    # руководитель отдела — из назначений
    assert top_node["lead"]["fullName"] == "Руководитель"
    assert top_node["leads"][0]["isPrimary"] is True
    assert child_node["lead"] is None


def test_structure_response_has_new_fields(structure):
    """В ответе структуры есть версия, отпечаток, глубина и её предел."""
    res = structure.get("/api/structure")
    assert res.status_code == 200
    data = res.get_json()
    assert data["version"] >= 1
    assert len(data["fingerprint"]) == 64
    assert data["depth"] >= 1
    assert data["maxDepth"] >= 1
    assert data["positions"] >= 1
    node = data["items"][0]
    for field in ("kind", "sortOrder", "reportsToNone", "directReports",
                  "staffWithoutLead", "leads"):
        assert field in node


# --- версия структуры и снимок ---

def test_structure_version_grows_and_snapshot_rebuilds(structure):
    """После изменения структуры версия растёт, а снимок пересобирается."""
    res = structure.get("/api/structure")
    first = res.get_json()
    assert first["version"] == 1

    res = structure.post("/api/departments", json={"name": "Отдел-версия"})
    assert res.status_code == 201

    res = structure.get("/api/structure")
    second = res.get_json()
    assert second["version"] > first["version"]
    assert second["fingerprint"] != first["fingerprint"]
    assert _node(second["items"], "Отдел-версия") is not None


def test_structure_snapshot_reuses_cache(structure, app):
    """Пока версия не менялась, снимок не пересобирается."""
    structure.get("/api/structure")
    with app.app_context():
        from app.org import snapshot
        payload = snapshot.get_structure_snapshot()
        assert snapshot.get_structure_snapshot() is payload


# --- аудит ---

def test_audit_records_department_and_lead_events(structure, app):
    """Отделы и назначения руководителей попадают в журнал аудита."""
    res = structure.post("/api/departments", json={"name": "Отдел-аудит"})
    assert res.status_code == 201
    dept_id = res.get_json()["id"]
    with app.app_context():
        employee = _employee("Руководитель отдела",
                             db.session.get(Department, dept_id))
        employee_id = employee.id

    assert structure.post(f"/api/departments/{dept_id}/leads",
                          json={"employeeId": employee_id,
                                "isPrimary": True}).status_code == 201
    assert structure.patch(f"/api/departments/{dept_id}",
                           json={"kind": "unit"}).status_code == 204
    assert structure.delete(f"/api/departments/{dept_id}/leads/{employee_id}").status_code == 204

    res = structure.get("/api/users/audit?entity=department")
    assert res.status_code == 200
    items = res.get_json()["items"]
    actions = [item["action"] for item in items]
    assert "department.created" in actions
    assert "department.updated" in actions
    assert "department.lead_assigned" in actions
    assert "department.lead_removed" in actions
    assert all(item["entity"] == "department" for item in items)
    updated = next(item for item in items if item["action"] == "department.updated")
    assert updated["details"]["changed"] == ["kind"]
    assigned = next(item for item in items if item["action"] == "department.lead_assigned")
    assert assigned["details"]["employeeId"] == employee_id
    assert assigned["details"]["isPrimary"] is True


def test_audit_filter_by_entity(structure):
    """Фильтр журнала по сущности отсекает чужие события."""
    res = structure.get("/api/users/audit?entity=employee")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert all(item["entity"] == "employee" for item in items)


def test_audit_records_employee_details_and_manager_change(structure, app):
    """События сотрудников пишутся с подробностями, смена руководителя — отдельно."""
    with app.app_context():
        boss = _employee("Руководитель")
        sub = _employee("Подчинённый")
        boss_id, sub_id = boss.id, sub.id

    assert structure.patch(f"/api/employees/{sub_id}",
                           json={"managerId": boss_id}).status_code == 200

    res = structure.get("/api/users/audit?entity=employee&action=employee")
    assert res.status_code == 200
    items = res.get_json()["items"]
    actions = [item["action"] for item in items]
    assert "employee.updated" in actions
    assert "employee.manager_changed" in actions
    changed = next(item for item in items if item["action"] == "employee.manager_changed")
    assert changed["details"] == {"oldManagerId": None, "newManagerId": boss_id}
    updated = next(item for item in items if item["action"] == "employee.updated")
    assert updated["details"]["managerId"] == {"from": None, "to": boss_id}


# --- синхронизация ---

def test_sync_applier_guards_manager_cycle(app):
    """Значение руководителя, замыкающее подчинение, не применяется."""
    from app.sync.appliers import employees as employees_applier

    with app.app_context():
        boss = _employee("Руководитель")
        sub = _employee("Подчинённый", manager=boss)
        third = _employee("Третий сотрудник")
        sub_id, third_id = sub.id, third.id

        # руководителем сотрудника становится его подчинённый — цикл
        values, reason = employees_applier._guard_manager({"manager_id": sub_id}, boss)
        assert "manager_id" not in values
        assert reason and "замыкает" in reason

        # без цикла значение применяется как есть
        values, reason = employees_applier._guard_manager({"manager_id": sub_id}, third)
        assert values["manager_id"] == sub_id
        assert reason is None


def test_sync_applier_bumps_structure_version(app):
    """Смена отдела в синхронизации меняет версию структуры."""
    from app.org.state import get_structure_version
    from app.sync.appliers import employees as employees_applier
    from app.sync.types import SourceSpec

    spec = SourceSpec(name="employees", title="Сотрудники", entity="employee",
                       list_name="{test}")
    row = {
        "_id": "900",
        "ows_ID": "900",
        "ows_NameOrTitle": "Синхронизированный.jpg",
        "ows_MetaInfo": "vti_title:SW|Синхронизированный\r\n"
                        "Подразделение:SW|Служба персонала\r\n",
    }
    with app.app_context():
        before = get_structure_version()
        result = employees_applier.apply(spec, [row])
        db.session.commit()
        after = get_structure_version()
        assert result.created == 1
        assert after == before + 1

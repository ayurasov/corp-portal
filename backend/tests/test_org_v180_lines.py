"""Тесты функциональных линий подчинения и замещений (релиз 1.8.0, порция 2б).

Проверяем:
  * линию функционального подчинения: создание, чтение, удаление;
  * запреты линии: дубль пары (409), подчинение самому себе (400), совпадение
    с непосредственным руководителем (400), цикл в объединённом графе (409),
    неверный период (400), обрезка комментария до 500 символов;
  * замещение: создание, чтение, удаление и запреты (сам себе, период,
    пересечение периодов, отсутствующее начало);
  * карточку сотрудника: функциональные руководители, число функциональных
    подчинённых, замещения «за» и «против» сотрудника;
  * видимость подчинённых: функциональные линии, замещения, область branch,
    администратор без ограничений;
  * события аудита по функциональным линиям и замещениям.

Фикстуры — общие из ``conftest.py`` (схема создаётся через ``create_all``,
CSRF выключен).
"""

import datetime as dt

import pytest

from app.extensions import db
from app.models import ActingAssignment, Employee, ReportingLine, User
from app.services.permission_service import (
    can_view_employee,
    subordinate_employee_ids,
)
from conftest import login, make_user

# Тесты не зависят от календаря: периоды считаются от «сейчас».
NOW = dt.datetime.utcnow()
DAY = dt.timedelta(days=1)


@pytest.fixture()
def portal(client):
    """Клиент с входом администратора."""
    login(client)
    return client


def _employee(name, manager=None):
    """Сотрудник (в своей транзакции)."""
    e = Employee(full_name=name)
    if manager is not None:
        e.manager_id = manager.id
    db.session.add(e)
    db.session.commit()
    return e


def _line(employee_id, manager_id, starts_at=None, ends_at=None):
    """Линия функционального подчинения (в своей транзакции)."""
    line = ReportingLine(employee_id=employee_id, manager_id=manager_id,
                          kind="functional", starts_at=starts_at, ends_at=ends_at)
    db.session.add(line)
    db.session.commit()
    return line


def _acting(acting_employee_id, for_employee_id, starts_at=None, ends_at=None):
    """Замещение (в своей транзакции)."""
    assignment = ActingAssignment(acting_employee_id=acting_employee_id,
                                   for_employee_id=for_employee_id,
                                   starts_at=starts_at, ends_at=ends_at)
    db.session.add(assignment)
    db.session.commit()
    return assignment


def _user(login_value, employee=None, scope="direct", capabilities=None):
    """Учётная запись, привязанная к сотруднику."""
    user = make_user(login_value, role="user", capabilities=capabilities)
    if employee is not None:
        user.employee_id = employee.id
    user.visibility_scope = scope
    db.session.commit()
    return user


def _iso(value: dt.datetime) -> str:
    """Дата-время в ISO-формате для тела запроса."""
    return value.isoformat(timespec="seconds")


# --- линия функционального подчинения ---

def test_reporting_line_created_read_and_deleted(portal, app):
    """Линию создают, видят в списке и удаляют."""
    with app.app_context():
        employee = _employee("Подчинённый по функции")
        manager = _employee("Руководитель по функции")
        employee_id, manager_id = employee.id, manager.id

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": manager_id,
                            "startsAt": _iso(NOW - DAY), "endsAt": _iso(NOW + 10 * DAY),
                            "comment": "Проект «Вектор»"})
    assert res.status_code == 201
    data = res.get_json()
    line_id = data["id"]
    assert data["employeeId"] == employee_id
    assert data["managerId"] == manager_id
    assert data["employeeName"] == "Подчинённый по функции"
    assert data["managerName"] == "Руководитель по функции"
    assert data["kind"] == "functional"
    assert data["comment"] == "Проект «Вектор»"
    assert data["active"] is True

    res = portal.get("/api/reporting-lines")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == line_id
    assert items[0]["employeeId"] == employee_id
    assert items[0]["managerName"] == "Руководитель по функции"
    assert items[0]["active"] is True

    assert portal.delete(f"/api/reporting-lines/{line_id}").status_code == 204
    res = portal.get("/api/reporting-lines")
    assert res.get_json()["items"] == []
    # удалённой линии нет — повторное удаление даёт 404
    assert portal.delete(f"/api/reporting-lines/{line_id}").status_code == 404


def test_reporting_line_rejects_duplicate_pair(portal, app):
    """Повторная линия между теми же людьми — 409."""
    with app.app_context():
        employee = _employee("Подчинённый дубль")
        manager = _employee("Руководитель дубль")
        employee_id, manager_id = employee.id, manager.id

    payload = {"employeeId": employee_id, "managerId": manager_id}
    assert portal.post("/api/reporting-lines", json=payload).status_code == 201
    res = portal.post("/api/reporting-lines", json=payload)
    assert res.status_code == 409
    assert "уже есть" in (res.get_json().get("message") or "")


def test_reporting_line_rejects_self_and_missing_employee(portal, app):
    """Подчинение самому себе и несуществующий сотрудник — 400."""
    with app.app_context():
        employee = _employee("Сам себе")
        employee_id = employee.id

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": employee_id})
    assert res.status_code == 400
    assert "сам себе" in (res.get_json().get("message") or "")

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": employee_id + 9999})
    assert res.status_code == 400


def test_reporting_line_rejects_direct_manager(portal, app):
    """Линия к непосредственному руководителю — 400."""
    with app.app_context():
        boss = _employee("Непосредственный руководитель")
        sub = _employee("Его подчинённый", manager=boss)
        boss_id, sub_id = boss.id, sub.id

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": sub_id, "managerId": boss_id})
    assert res.status_code == 400
    assert "непосредственный руководитель" in (res.get_json().get("message") or "")


def test_reporting_line_rejects_cycle_in_combined_graph(portal, app):
    """Цикл в объединённом графе (прямое + функциональное подчинение) — 409."""
    with app.app_context():
        director = _employee("Директор")
        head = _employee("Начальник", manager=director)
        worker = _employee("Работник", manager=head)
        head_id, worker_id = head.id, worker.id

    # работник подчиняется начальнику — начальника нельзя подчинить работнику
    res = portal.post("/api/reporting-lines",
                      json={"employeeId": head_id, "managerId": worker_id})
    assert res.status_code == 409
    assert "подчин" in (res.get_json().get("message") or "")

    # цикл через две функциональные линии: а → б, б → в, в → а
    with app.app_context():
        first = _employee("Первый")
        second = _employee("Второй")
        third = _employee("Третий")
        first_id, second_id, third_id = first.id, second.id, third.id
    assert portal.post("/api/reporting-lines",
                       json={"employeeId": first_id,
                             "managerId": second_id}).status_code == 201
    assert portal.post("/api/reporting-lines",
                       json={"employeeId": second_id,
                             "managerId": third_id}).status_code == 201
    res = portal.post("/api/reporting-lines",
                      json={"employeeId": third_id, "managerId": first_id})
    assert res.status_code == 409


def test_reporting_line_rejects_wrong_period(portal, app):
    """Окончание линии не позже начала — 400."""
    with app.app_context():
        employee = _employee("Подчинённый периода")
        manager = _employee("Руководитель периода")
        employee_id, manager_id = employee.id, manager.id

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": manager_id,
                            "startsAt": _iso(NOW), "endsAt": _iso(NOW - DAY)})
    assert res.status_code == 400

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": manager_id,
                            "startsAt": _iso(NOW), "endsAt": _iso(NOW)})
    assert res.status_code == 400


def test_reporting_line_truncates_comment(portal, app):
    """Комментарий длиннее 500 символов обрезается."""
    with app.app_context():
        employee = _employee("Подчинённый с комментарием")
        manager = _employee("Руководитель с комментарием")
        employee_id, manager_id = employee.id, manager.id

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": manager_id,
                            "comment": "я" * 600})
    assert res.status_code == 201
    assert len(res.get_json()["comment"]) == 500


def test_reporting_lines_visibility_follows_user(portal, app):
    """Пользователь видит только свои линии; управляющий — все."""
    with app.app_context():
        employee = _employee("Подчинённый видимости")
        manager = _employee("Руководитель видимости")
        stranger = _employee("Посторонний")
        employee_id, manager_id, stranger_id = employee.id, manager.id, stranger.id
        _user("funcmgr", employee=employee)
        _user("funcstranger", employee=stranger)

    assert portal.post("/api/reporting-lines",
                       json={"employeeId": employee_id, "managerId": manager_id}
                       ).status_code == 201

    res = portal.get("/api/reporting-lines")
    assert len(res.get_json()["items"]) == 1

    # вход обычным пользователем: чужие линии не видны
    login(portal, "funcstranger", "user123")
    res = portal.get("/api/reporting-lines")
    assert res.status_code == 200
    assert res.get_json()["items"] == []

    login(portal, "funcmgr", "user123")
    res = portal.get("/api/reporting-lines")
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["managerId"] == manager_id


# --- замещения ---

def test_acting_created_read_and_deleted(portal, app):
    """Замещение создают, видят в списке и удаляют."""
    with app.app_context():
        acting = _employee("Замещающий")
        target = _employee("Замещаемый")
        acting_id, target_id = acting.id, target.id

    res = portal.post("/api/acting",
                      json={"actingEmployeeId": acting_id, "forEmployeeId": target_id,
                            "startsAt": _iso(NOW - DAY), "endsAt": _iso(NOW + 10 * DAY),
                            "comment": "Отпуск"})
    assert res.status_code == 201
    data = res.get_json()
    assignment_id = data["id"]
    assert data["actingEmployeeId"] == acting_id
    assert data["forEmployeeId"] == target_id
    assert data["actingName"] == "Замещающий"
    assert data["forName"] == "Замещаемый"
    assert data["comment"] == "Отпуск"
    assert data["active"] is True

    res = portal.get("/api/acting")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == assignment_id

    assert portal.delete(f"/api/acting/{assignment_id}").status_code == 204
    assert portal.get("/api/acting").get_json()["items"] == []
    assert portal.delete(f"/api/acting/{assignment_id}").status_code == 404


def test_acting_rejects_self_and_missing_start(portal, app):
    """Замещение самого себя и отсутствующее начало — 400."""
    with app.app_context():
        employee = _employee("Замещающий себя")
        other = _employee("Коллега")
        employee_id, other_id = employee.id, other.id

    res = portal.post("/api/acting",
                      json={"actingEmployeeId": employee_id,
                            "forEmployeeId": employee_id,
                            "startsAt": _iso(NOW)})
    assert res.status_code == 400
    assert "сам себя" in (res.get_json().get("message") or "")

    res = portal.post("/api/acting",
                      json={"actingEmployeeId": employee_id, "forEmployeeId": other_id})
    assert res.status_code == 400


def test_acting_rejects_wrong_period_and_overlap(portal, app):
    """Окончание не позже начала и пересекающийся период — 400 и 409."""
    with app.app_context():
        acting = _employee("Замещающий периода")
        target = _employee("Замещаемый периода")
        acting_id, target_id = acting.id, target.id

    res = portal.post("/api/acting",
                      json={"actingEmployeeId": acting_id, "forEmployeeId": target_id,
                            "startsAt": _iso(NOW), "endsAt": _iso(NOW - DAY)})
    assert res.status_code == 400
    assert "позже начала" in (res.get_json().get("message") or "")

    assert portal.post("/api/acting",
                       json={"actingEmployeeId": acting_id, "forEmployeeId": target_id,
                             "startsAt": _iso(NOW - 10 * DAY),
                             "endsAt": _iso(NOW + 10 * DAY)}).status_code == 201
    # пересекающийся период той же пары — 409
    res = portal.post("/api/acting",
                      json={"actingEmployeeId": acting_id, "forEmployeeId": target_id,
                            "startsAt": _iso(NOW - 5 * DAY),
                            "endsAt": _iso(NOW + 20 * DAY)})
    assert res.status_code == 409
    # а вот период рядом — можно
    assert portal.post("/api/acting",
                       json={"actingEmployeeId": acting_id, "forEmployeeId": target_id,
                             "startsAt": _iso(NOW + 30 * DAY),
                             "endsAt": _iso(NOW + 40 * DAY)}).status_code == 201


def test_acting_visibility_follows_user(portal, app):
    """Пользователь видит только свои замещения."""
    with app.app_context():
        acting = _employee("Замещающий видимости")
        target = _employee("Замещаемый видимости")
        stranger = _employee("Посторонний видимости")
        acting_id, target_id, stranger_id = acting.id, target.id, stranger.id
        _user("actinguser", employee=stranger)

    assert portal.post("/api/acting",
                       json={"actingEmployeeId": acting_id, "forEmployeeId": target_id,
                             "startsAt": _iso(NOW - DAY),
                             "endsAt": _iso(NOW + DAY)}).status_code == 201

    login(portal, "actinguser", "user123")
    res = portal.get("/api/acting")
    assert res.status_code == 200
    assert res.get_json()["items"] == []


# --- карточка сотрудника ---

def test_employee_card_contains_lines_and_acting(portal, app):
    """В карточке сотрудника — функциональные линии и замещения."""
    with app.app_context():
        employee = _employee("Карточка подчинённого")
        manager = _employee("Карточка руководителя")
        deputy = _employee("Карточка замещающего")
        employee_id, manager_id, deputy_id = employee.id, manager.id, deputy.id

    assert portal.post("/api/reporting-lines",
                       json={"employeeId": employee_id, "managerId": manager_id,
                             "startsAt": _iso(NOW - DAY),
                             "endsAt": _iso(NOW + DAY)}).status_code == 201
    # вторая линия между теми же людьми не заводится
    assert portal.post("/api/reporting-lines",
                       json={"employeeId": employee_id,
                             "managerId": manager_id}).status_code == 409
    assert portal.post("/api/acting",
                       json={"actingEmployeeId": deputy_id,
                             "forEmployeeId": employee_id,
                             "startsAt": _iso(NOW - DAY),
                             "endsAt": _iso(NOW + DAY)}).status_code == 201

    res = portal.get(f"/api/employees/{employee_id}")
    assert res.status_code == 200
    data = res.get_json()
    managers = data["functionalManagers"]
    assert len(managers) == 1
    assert managers[0]["id"] == manager_id
    assert managers[0]["fullName"] == "Карточка руководителя"
    assert managers[0]["active"] is True
    assert managers[0]["lineId"]
    # функциональных подчинённых у подчинённого нет
    assert data["functionalReports"] == 0
    assert data["actingFor"] == []
    assert len(data["actingBy"]) == 1
    assert data["actingBy"][0]["employeeId"] == deputy_id
    assert data["actingBy"][0]["fullName"] == "Карточка замещающего"
    assert data["actingBy"][0]["active"] is True

    # у руководителя — один активный функциональный подчинённый
    res = portal.get(f"/api/employees/{manager_id}")
    assert res.get_json()["functionalReports"] == 1
    assert res.get_json()["functionalManagers"] == []

    # у замещающего — список «кого замещаю»
    res = portal.get(f"/api/employees/{deputy_id}")
    data = res.get_json()
    assert len(data["actingFor"]) == 1
    assert data["actingFor"][0]["employeeId"] == employee_id
    assert data["actingFor"][0]["active"] is True
    assert data["actingBy"] == []


def test_employee_card_marks_expired_lines_inactive(portal, app):
    """Закончившиеся линия и замещение помечаются как неактивные."""
    with app.app_context():
        employee = _employee("Истёкший подчинённый")
        manager = _employee("Истёкший руководитель")
        employee_id, manager_id = employee.id, manager.id

    assert portal.post("/api/reporting-lines",
                       json={"employeeId": employee_id, "managerId": manager_id,
                             "startsAt": _iso(NOW - 10 * DAY),
                             "endsAt": _iso(NOW - 5 * DAY)}).status_code == 201
    assert portal.post("/api/acting",
                       json={"actingEmployeeId": employee_id,
                             "forEmployeeId": manager_id,
                             "startsAt": _iso(NOW - 10 * DAY),
                             "endsAt": _iso(NOW - 5 * DAY)}).status_code == 201

    res = portal.get(f"/api/employees/{employee_id}")
    data = res.get_json()
    assert data["functionalManagers"][0]["active"] is False
    assert data["actingFor"][0]["active"] is False
    # активных функциональных подчинённых у истёкшего руководителя нет
    res = portal.get(f"/api/employees/{manager_id}")
    assert res.get_json()["functionalReports"] == 0


# --- видимость подчинённых ---

def test_functional_manager_sees_functional_subordinate(app):
    """Функциональный руководитель видит функционального подчинённого."""
    with app.app_context():
        manager = _employee("Функциональный руководитель")
        subordinate = _employee("Функциональный подчинённый")
        manager_id, subordinate_id = manager.id, subordinate.id
        user = _user("funcboss", employee=manager, scope="direct")

        _line(subordinate_id, manager_id, NOW - DAY, NOW + DAY)

        circle = subordinate_employee_ids(user, "direct")
        assert subordinate_id in circle
        assert can_view_employee(user, subordinate_id) is True


def test_branch_scope_closes_over_both_edge_types(app):
    """Область branch замыкается по обоим видам рёбер."""
    with app.app_context():
        boss = _employee("Начальник branch")
        head = _employee("Средний branch", manager=boss)
        worker = _employee("Работник branch", manager=head)
        intern = _employee("Стажёр branch", manager=worker)
        boss_id, head_id, worker_id, intern_id = (boss.id, head.id, worker.id,
                                                  intern.id)
        user = _user("branchboss", employee=boss, scope="direct")

        # функциональная линия: работник подчиняется начальнику
        _line(worker_id, boss_id, NOW - DAY, NOW + DAY)

        direct = subordinate_employee_ids(user, "direct")
        assert direct == {head_id, worker_id}

        user.visibility_scope = "branch"
        db.session.commit()
        branch = subordinate_employee_ids(user)
        assert branch == {head_id, worker_id, intern_id}
        assert boss_id not in branch


def test_acting_manager_sees_subordinates_of_replaced(app):
    """Замещающий видит подчинённых замещаемого, пока замещение действует."""
    with app.app_context():
        boss = _employee("Отпускной руководитель")
        deputy = _employee("Замещающий руководитель")
        worker = _employee("Подчинённый отпускника", manager=boss)
        expired_boss = _employee("Отпускной с истёкшим замещением")
        expired_worker = _employee("Подчинённый истёкшего", manager=expired_boss)
        deputy_id, worker_id = deputy.id, worker.id
        expired_worker_id = expired_worker.id
        user = _user("deputyuser", employee=deputy, scope="direct")

        _acting(deputy_id, boss.id, NOW - DAY, NOW + DAY)
        # замещение, закончившееся: прав не даёт
        _acting(deputy_id, expired_boss.id, NOW - 10 * DAY, NOW - 5 * DAY)

        circle = subordinate_employee_ids(user, "direct")
        assert worker_id in circle
        assert expired_worker_id not in circle
        assert can_view_employee(user, worker_id) is True
        assert can_view_employee(user, expired_worker_id) is False


def test_plain_user_gets_no_extra_rights(app):
    """Сотрудник без функциональных линий не получает лишних прав."""
    with app.app_context():
        boss = _employee("Простой руководитель")
        worker = _employee("Простой работник", manager=boss)
        stranger = _employee("Простой посторонний")
        worker_id, stranger_id = worker.id, stranger.id
        user = _user("plainuser", employee=boss, scope="direct")

        circle = subordinate_employee_ids(user, "direct")
        assert circle == {worker_id}
        assert stranger_id not in circle
        assert can_view_employee(user, stranger_id) is False

        # администратор не ограничен
        admin = User.query.filter_by(login="admin").first()
        assert subordinate_employee_ids(admin) is None
        assert can_view_employee(admin, stranger_id) is True


# --- аудит ---

def test_audit_records_line_and_acting_events(portal, app):
    """События функциональных линий и замещений попадают в журнал аудита."""
    with app.app_context():
        employee = _employee("Аудит подчинённый")
        manager = _employee("Аудит руководитель")
        deputy = _employee("Аудит замещающий")
        employee_id, manager_id, deputy_id = employee.id, manager.id, deputy.id

    res = portal.post("/api/reporting-lines",
                      json={"employeeId": employee_id, "managerId": manager_id,
                            "startsAt": _iso(NOW - DAY), "endsAt": _iso(NOW + DAY),
                            "comment": "Проект"})
    assert res.status_code == 201
    line_id = res.get_json()["id"]
    res = portal.post("/api/acting",
                      json={"actingEmployeeId": deputy_id, "forEmployeeId": employee_id,
                            "startsAt": _iso(NOW - DAY), "endsAt": _iso(NOW + DAY),
                            "comment": "Отпуск"})
    assert res.status_code == 201
    assignment_id = res.get_json()["id"]

    res = portal.get("/api/users/audit?entity=employee")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert all(item["entity"] == "employee" for item in items)
    actions = [item["action"] for item in items]
    assert "employee.functional_manager_added" in actions
    assert "employee.acting_assigned" in actions

    added = next(item for item in items
                 if item["action"] == "employee.functional_manager_added")
    assert added["entityId"] == str(employee_id)
    assert added["details"]["managerId"] == manager_id
    assert added["details"]["managerName"] == "Аудит руководитель"
    assert added["details"]["comment"] == "Проект"

    assigned = next(item for item in items
                    if item["action"] == "employee.acting_assigned")
    assert assigned["entityId"] == str(employee_id)
    assert assigned["details"]["actingEmployeeId"] == deputy_id
    assert assigned["details"]["actingName"] == "Аудит замещающий"

    assert portal.delete(f"/api/reporting-lines/{line_id}").status_code == 204
    assert portal.delete(f"/api/acting/{assignment_id}").status_code == 204

    res = portal.get("/api/users/audit?entity=employee")
    actions = [item["action"] for item in res.get_json()["items"]]
    assert "employee.functional_manager_removed" in actions
    assert "employee.acting_removed" in actions

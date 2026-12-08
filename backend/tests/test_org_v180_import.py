"""Тесты импорта структуры компании из CSV (релиз 1.8.0, порция 3).

Импорт идёт в два шага: план (без записи в базу) и применение (одна
транзакция). Проверяем:

  * разбор файла: разделитель, заголовки, путь подразделения, пределы;
  * план: какие отделы, сотрудники и должности появятся, где ошибки строк,
    где цикл подчинения, где превышена глубина;
  * применение: база меняется, версия структуры растёт, пишется аудит;
  * маршрут: 400 за негодный файл, 409 за ошибки в файле (и ничего не
    применено), 403 без полномочия org.manage.
"""

import io

import pytest

from app.extensions import db
from app.models import (AuditEvent, Department, DepartmentLead, Employee, Position,
                        SystemSetting, User)
from app.org import importer
from app.org.state import get_structure_version
from conftest import login, make_user


@pytest.fixture(autouse=True)
def context(app):
    """Контекст приложения на время теста — для прямых обращений к базе."""
    with app.app_context():
        yield


@pytest.fixture()
def portal(client):
    """Клиент с входом администратора."""
    login(client)
    return client


@pytest.fixture()
def plain(client):
    """Клиент с входом пользователя без полномочия org.manage."""
    make_user("ordinary", role="user", capabilities=[])
    login(client, "ordinary", "user123")
    return client


# --- помощники ---

def _csv(header: str, rows: list[str]) -> str:
    """CSV-текст: заголовок и строки, склеенные «;»."""
    return "\n".join([header] + rows) + "\n"


def _department(name: str, parent=None) -> Department:
    """Создать отдел (в своей транзакции)."""
    d = Department(name=name, parent_id=parent.id if parent is not None else None)
    db.session.add(d)
    db.session.commit()
    return d


def _employee(name: str, email=None, source_id=None, department=None,
              manager=None) -> Employee:
    """Создать сотрудника (в своей транзакции)."""
    e = Employee(full_name=name, email=email, source_id=source_id,
                 department_id=department.id if department is not None else None,
                 manager_id=manager.id if manager is not None else None)
    db.session.add(e)
    db.session.commit()
    return e


def _lead(department, employee, is_primary=True) -> DepartmentLead:
    """Назначить руководителя отдела (в своей транзакции)."""
    assignment = DepartmentLead(department_id=department.id, employee_id=employee.id,
                                 is_primary=is_primary)
    db.session.add(assignment)
    db.session.commit()
    return assignment


def _counts() -> tuple[int, int, int, int]:
    """Счётчики отделов, сотрудников, должностей и назначений."""
    return (Department.query.count(), Employee.query.count(),
            Position.query.count(), DepartmentLead.query.count())


def _has_error(row: dict, text: str) -> bool:
    """Есть ли в строке плана ошибка с таким текстом."""
    return any(text in error for error in row["errors"])


# --- разбор файла: ошибки формата ---

def test_format_error_without_identifier_column(portal):
    """Нет столбца с идентификатором сотрудника — 400 с понятным текстом."""
    res = portal.post("/api/structure/import",
                      json={"content": _csv("name;department", ["Иванов;Отдел"])})
    assert res.status_code == 400
    body = res.get_json()
    assert body["error"] == "invalid_request"
    assert "табельный номер" in body["message"]


def test_format_error_without_department_column(portal):
    """Нет столбца подразделения — 400."""
    res = portal.post("/api/structure/import",
                      json={"content": _csv("email;name", ["a@b.ru;Иванов"])})
    assert res.status_code == 400
    assert "подразделения" in res.get_json()["message"]


def test_format_error_too_many_rows(portal):
    """Больше 5000 строк — 400."""
    content = _csv("email;department",
                   [f"user{i}@example.com;Отдел" for i in range(5001)])
    res = portal.post("/api/structure/import", json={"content": content})
    assert res.status_code == 400
    assert "5000 строк" in res.get_json()["message"]


def test_empty_file_rejected(portal):
    """Пустой файл — 400."""
    res = portal.post("/api/structure/import", json={"content": "   \n"})
    assert res.status_code == 400
    body = res.get_json()
    assert body["error"] == "invalid_request"
    assert body["message"] == "Файл CSV не передан"


# --- разбор файла: разделитель и путь ---

def test_semicolon_delimiter(portal):
    """Разделитель «;» — строки разбираются."""
    res = portal.post("/api/structure/import",
                      json={"content": _csv("email;name;department",
                                            ["a@b.ru;Иванов;Отдел"])})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["rows"] == 1
    assert body["rows"][0]["name"] == "Иванов"
    assert body["rows"][0]["department"] == "Отдел"


def test_comma_delimiter(portal):
    """Разделитель «,» — строки разбираются."""
    content = "email,name,department\na@b.ru,Иванов,Отдел\n"
    res = portal.post("/api/structure/import", json={"content": content})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["rows"] == 1
    assert body["rows"][0]["name"] == "Иванов"
    assert body["rows"][0]["department"] == "Отдел"


@pytest.mark.parametrize("separator", ["/", ">", "\\"])
def test_department_path_separators(portal, separator):
    """Уровни пути разделяются «/», «>» или «\\»."""
    content = _csv("email;department", [f"a@b.ru;Компания{separator}Отдел"])
    res = portal.post("/api/structure/import", json={"content": content})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["createDepartments"] == 2
    paths = [item["path"] for item in body["departments"]]
    assert paths == ["Компания", "Компания / Отдел"]


def test_bom_and_cyrillic_headers(portal):
    """BOM в начале и кириллические заголовки разбираются."""
    content = "﻿табельный номер;подразделение;фио\nT-1;Отдел;Иванов\n"
    res = portal.post("/api/structure/import", json={"content": content})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["rows"] == 1
    assert body["rows"][0]["externalId"] == "T-1"
    assert body["rows"][0]["name"] == "Иванов"


# --- план без записи в базу ---

def test_plan_does_not_write_to_database(portal):
    """План ничего не пишет в базу."""
    before = _counts()
    content = _csv("email;name;department", ["new@b.ru;Новый;Отдел ИТ"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True})
    assert res.status_code == 200
    body = res.get_json()
    assert body["applied"] is False
    assert body["summary"]["createDepartments"] == 1
    assert body["summary"]["createEmployees"] == 1
    assert _counts() == before


def test_plan_marks_new_employee_as_create(portal):
    """Новый сотрудник помечается действием «create»."""
    content = _csv("email;name;department", ["new@b.ru;Новый;Отдел ИТ"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True})
    body = res.get_json()
    assert body["rows"][0]["action"] == "create"
    assert body["rows"][0]["employeeId"] is None


# --- отделы ---

def test_departments_created_by_path(portal):
    """Отделы создаются по пути; существующий отдел не переподчиняется."""
    root = _department("Служба импорта")
    content = _csv("email;department", ["a@b.ru;Служба импорта/Отдел импорта"])
    res = portal.post("/api/structure/import", json={"content": content})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["createDepartments"] == 1
    assert [item["path"] for item in body["departments"]] == ["Служба импорта / Отдел импорта"]
    # план базу не меняет
    assert Department.query.filter_by(name="Отдел импорта").first() is None
    # существующий отдел остался корнем
    assert db.session.get(Department, root.id).parent_id is None


def test_departments_created_after_apply(portal):
    """После применения отделы появляются в базе — с нужными родителями."""
    root = _department("Служба импорта")
    content = _csv("email;name;department", ["a@b.ru;Новый;Служба импорта/Отдел импорта"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True, "apply": True})
    assert res.status_code == 200
    created = Department.query.filter_by(name="Отдел импорта").first()
    assert created is not None
    assert created.parent_id == root.id
    # существующий отдел остался корнем
    assert db.session.get(Department, root.id).parent_id is None


def test_existing_department_not_reparented(portal):
    """Существующий отдел не переподчиняется: тот же путь — тот же отдел."""
    root = _department("Служба импорта")
    child = _department("Отдел импорта", parent=root)
    other = _department("Другая служба импорта")
    content = _csv("email;name;department",
                   ["a@b.ru;Новый;Служба импорта/Отдел импорта"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True, "apply": True})
    assert res.status_code == 200
    # «Отдел импорта» уже есть — второй такой же отдел не создаётся
    assert Department.query.filter_by(name="Отдел импорта").count() == 1
    assert db.session.get(Department, child.id).parent_id == root.id
    assert db.session.get(Department, other.id).parent_id is None


def test_same_name_in_different_branches(portal):
    """Одноимённые отделы в разных ветках — разные отделы."""
    _department("Ветка импорта А")
    _department("Ветка импорта Б")
    content = _csv("email;name;department", [
        "a@b.ru;Первый;Ветка импорта А/Отдел кадров импорта",
        "c@b.ru;Второй;Ветка импорта Б/Отдел кадров импорта",
    ])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True, "apply": True})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["createDepartments"] == 2
    twins = Department.query.filter_by(name="Отдел кадров импорта").all()
    assert len(twins) == 2
    assert len({d.parent_id for d in twins}) == 2


def test_new_department_kind_and_sort_order(portal):
    """Новый отдел получает тип и порядок по правилам импорта."""
    content = _csv("email;department", [
        "a@b.ru;Новая служба/Первый отдел",
        "b@b.ru;Новая служба/Второй отдел",
    ])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    created = {item["name"]: item for item in body["departments"]}
    assert created["Новая служба"]["kind"] == "department"
    assert created["Первый отдел"]["sortOrder"] == 110
    assert created["Второй отдел"]["sortOrder"] == 120


# --- сопоставление сотрудников ---

def test_match_by_external_id(portal):
    """Сотрудник находится по табельному номеру."""
    department = _department("Отдел импорта")
    employee = _employee("Иванов", source_id="T-1", email="ivanov@b.ru",
                         department=department)
    content = _csv("external_id;department", ["T-1;Отдел импорта"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert body["rows"][0]["employeeId"] == employee.id
    assert body["rows"][0]["action"] == "unchanged"


def test_match_by_email(portal):
    """Сотрудник находится по email."""
    employee = _employee("Иванов", email="ivanov@b.ru")
    content = _csv("email;department", ["ivanov@b.ru;Отдел"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert body["rows"][0]["employeeId"] == employee.id


def test_match_by_login(portal):
    """Сотрудник находится по логину учётной записи."""
    employee = _employee("Иванов")
    user = User(login="ivanov", display_name="Учётка", role="user",
                capabilities=[], employee_id=employee.id)
    user.set_password("user123")
    db.session.add(user)
    db.session.commit()
    content = _csv("login;department", ["IVANOV;Отдел"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert body["rows"][0]["employeeId"] == employee.id


def test_login_without_employee_is_row_error(portal):
    """Учётная запись без сотрудника — ошибка строки."""
    user = User(login="orphan", display_name="Учётка", role="user", capabilities=[])
    user.set_password("user123")
    db.session.add(user)
    db.session.commit()
    content = _csv("login;department", ["orphan;Отдел"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert _has_error(body["rows"][0], "учётная запись не привязана к сотруднику")
    assert body["canApply"] is False


def test_ambiguous_email_is_row_error(portal):
    """Один email у нескольких сотрудников — ошибка строки."""
    _employee("Первый", email="same@b.ru")
    _employee("Второй", email="same@b.ru")
    content = _csv("email;department", ["same@b.ru;Отдел"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert _has_error(body["rows"][0], "email встречается у нескольких сотрудников")
    assert body["canApply"] is False


def test_employee_not_found_without_create_missing(portal):
    """Без «создавать новых» неизвестный сотрудник — ошибка строки."""
    content = _csv("email;name;department", ["new@b.ru;Новый;Отдел"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert _has_error(body["rows"][0], "сотрудник не найден")
    assert body["rows"][0]["action"] == "error"


def test_new_employee_created_without_account(portal):
    """С «создавать новых» появляется сотрудник — без учётной записи."""
    users_before = User.query.count()
    content = _csv("email;name;department;external_id",
                   ["new@b.ru;Новый Сотрудников;Отдел ИТ;T-99"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True, "apply": True})
    assert res.status_code == 200
    assert res.get_json()["applied"] is True
    created = Employee.query.filter_by(email="new@b.ru").first()
    assert created is not None
    assert created.full_name == "Новый Сотрудников"
    assert created.source_id == "T-99"
    assert created.is_active is True
    # учётная запись не создаётся
    assert User.query.count() == users_before


def test_new_employee_requires_name(portal):
    """Для нового сотрудника нужно ФИО."""
    content = _csv("email;department", ["new@b.ru;Отдел"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True})
    body = res.get_json()
    assert _has_error(body["rows"][0], "для нового сотрудника нужно ФИО")


def test_duplicate_employee_in_file(portal):
    """Один сотрудник в двух строках — ошибка второй строки."""
    _employee("Иванов", source_id="T-1", email="ivanov@b.ru")
    content = _csv("email;external_id;department", [
        "ivanov@b.ru;T-1;Отдел",
        "other@b.ru;T-1;Отдел",
    ])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert _has_error(body["rows"][1], "сотрудник уже указан в строке 2")


def test_duplicate_email_in_file(portal):
    """Повтор email в файле — ошибка строки."""
    content = _csv("email;department", [
        "same@b.ru;Отдел",
        "same@b.ru;Отдел",
    ])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert _has_error(body["rows"][1], "email повторяется (строка 2)")


def test_duplicate_external_id_in_file(portal):
    """Повтор табельного номера в файле — ошибка строки.

    Табельный номер — ключ идемпотентности: без этой проверки две строки без
    email создали бы двух сотрудников с одинаковым ``source_id``.
    """
    content = _csv("external_id;name;department", [
        "T-77;Первый;Отдел",
        "T-77;Второй;Отдел",
    ])
    res = portal.post("/api/structure/import", json={"content": content,
                                                    "createMissing": True})
    body = res.get_json()
    assert _has_error(body["rows"][1], "табельный номер повторяется (строка 2)")
    assert body["canApply"] is False


def test_empty_department_in_row(portal):
    """Пустое подразделение — ошибка строки."""
    content = _csv("email;department", ["a@b.ru;"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert _has_error(body["rows"][0], "не указано подразделение")


# --- руководители ---

def test_manager_from_file(portal):
    """Руководитель берётся из файла по email."""
    content = _csv("email;name;department;manager_email", [
        "boss@b.ru;Босс;Отдел",
        "worker@b.ru;Рабочий;Отдел;boss@b.ru",
    ])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True})
    body = res.get_json()
    assert body["rows"][1]["manager"] == "Босс"
    assert body["rows"][1]["managerExplicit"] is True


def test_manager_from_database(portal):
    """Руководитель берётся из базы по email."""
    boss = _employee("Босс", email="boss@b.ru")
    content = _csv("email;name;department;manager_email", [
        "worker@b.ru;Рабочий;Отдел;boss@b.ru",
    ])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True, "apply": True})
    assert res.status_code == 200
    worker = Employee.query.filter_by(email="worker@b.ru").first()
    assert worker.manager_id == boss.id


def test_manager_not_found(portal):
    """Неизвестный руководитель — ошибка строки."""
    content = _csv("email;name;department;manager_email", [
        "worker@b.ru;Рабочий;Отдел;missing@b.ru",
    ])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True})
    body = res.get_json()
    assert "руководитель missing@b.ru не найден" in body["rows"][0]["errors"]


def test_manager_is_self(portal):
    """Сотрудник не может быть руководителем самого себя."""
    content = _csv("email;name;department;manager_email", [
        "worker@b.ru;Рабочий;Отдел;worker@b.ru",
    ])
    res = portal.post("/api/structure/import",
                      json={"content": content, "createMissing": True})
    body = res.get_json()
    assert "сотрудник указан своим руководителем" in body["rows"][0]["errors"]


def test_empty_manager_column_keeps_current(portal):
    """Пустой столбец руководителя сохраняет текущего руководителя."""
    boss = _employee("Босс", email="boss@b.ru")
    worker = _employee("Рабочий", email="worker@b.ru", manager=boss)
    content = _csv("email;department", ["worker@b.ru;Отдел"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 200
    assert db.session.get(Employee, worker.id).manager_id == boss.id


def test_explicit_manager_dropped_when_same_as_structure(portal):
    """Явный руководитель сбрасывается, если он же руководитель по структуре."""
    department = _department("Отдел ИТ")
    head = _employee("Главный", email="head@b.ru", department=department)
    other = _employee("Другой", email="other@b.ru")
    worker = _employee("Рабочий", email="worker@b.ru", department=department,
                       manager=other)
    _lead(department, head, is_primary=True)

    content = _csv("email;department;manager_email",
                   ["worker@b.ru;Отдел ИТ;head@b.ru"])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert body["rows"][0]["managerExplicit"] is False
    changes = {item["field"]: item for item in body["rows"][0]["changes"]}
    assert changes["manager"]["old"] == "Другой"
    assert changes["manager"]["new"] == ""

    apply_res = portal.post("/api/structure/import",
                             json={"content": content, "apply": True})
    assert apply_res.status_code == 200
    assert db.session.get(Employee, worker.id).manager_id is None


# --- руководители отделов ---

def test_department_lead_assigned(portal):
    """Столбец «руководит» назначает руководителя отдела основным."""
    department = _department("Отдел ИТ")
    head = _employee("Главный", email="head@b.ru", department=department)
    content = _csv("email;department;is_head", ["head@b.ru;Отдел ИТ;да"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 200
    assignment = DepartmentLead.query.filter_by(department_id=department.id,
                                                 employee_id=head.id).first()
    assert assignment is not None
    assert assignment.is_primary is True


def test_department_lead_not_primary_when_primary_exists(portal):
    """Если у отдела уже есть основной руководитель, новый — не основной."""
    department = _department("Отдел ИТ")
    head = _employee("Главный", email="head@b.ru", department=department)
    second = _employee("Второй", email="second@b.ru", department=department)
    _lead(department, head, is_primary=True)
    content = _csv("email;department;is_head", ["second@b.ru;Отдел ИТ;1"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 200
    assignment = DepartmentLead.query.filter_by(department_id=department.id,
                                                 employee_id=second.id).first()
    assert assignment is not None
    assert assignment.is_primary is False


def test_duplicate_department_lead_not_created(portal):
    """Дубль назначения не создаётся."""
    department = _department("Отдел ИТ")
    head = _employee("Главный", email="head@b.ru", department=department)
    _lead(department, head, is_primary=True)
    leads_before = DepartmentLead.query.count()
    content = _csv("email;department;is_head", ["head@b.ru;Отдел ИТ;да"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 200
    assert DepartmentLead.query.count() == leads_before


# --- циклы и глубина ---

def test_reporting_cycle_detected(portal):
    """Цикл подчинения виден в плане и помечает строки ошибкой."""
    first = _employee("Первый", email="first@b.ru")
    second = _employee("Второй", email="second@b.ru")
    content = _csv("email;department;manager_email", [
        "first@b.ru;Отдел;second@b.ru",
        "second@b.ru;Отдел;first@b.ru",
    ])
    res = portal.post("/api/structure/import", json={"content": content})
    body = res.get_json()
    assert body["canApply"] is False
    assert set(body["cycles"]) == {"Первый", "Второй"}
    for row in body["rows"]:
        assert "цикл подчинения: руководитель подчиняется сотруднику" in row["errors"]


def test_depth_limit_blocks_plan(portal):
    """Глубина структуры сверх предела — ошибка уровня плана."""
    db.session.add(SystemSetting(key="org_max_depth", value="2"))
    db.session.commit()
    content = _csv("email;department", ["a@b.ru;Уровень 1/Уровень 2/Уровень 3"])
    res = portal.post("/api/structure/import", json={"content": content})
    assert res.status_code == 200
    body = res.get_json()
    assert body["canApply"] is False
    assert body["errors"], "ожидалась ошибка уровня плана"
    assert "Глубина структуры превысит предел 2" in body["errors"][0]["message"]


# --- маршрут: полномочия и применение ---

def test_import_requires_org_manage(plain):
    """Без полномочия org.manage — 403."""
    res = plain.post("/api/structure/import",
                     json={"content": _csv("email;department", ["a@b.ru;Отдел"])})
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"


def test_apply_with_errors_changes_nothing(portal):
    """План с ошибками: 409 и в базе ничего не меняется."""
    before = _counts()
    content = _csv("email;name;department", ["new@b.ru;Новый;Отдел"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 409
    body = res.get_json()
    assert body["error"] == "import_has_errors"
    assert body["applied"] is False
    assert body["canApply"] is False
    assert _counts() == before


def test_apply_changes_database_and_writes_audit(portal):
    """Успешное применение меняет базу, поднимает версию и пишет аудит."""
    department = _department("Служба импорта")
    employee = _employee("Иванов", email="ivanov@b.ru", department=department)
    version_before = get_structure_version()

    content = _csv("email;department;position",
                   ["ivanov@b.ru;Служба импорта/Отдел импорта;Инженер по тестам"])
    res = portal.post("/api/structure/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 200
    body = res.get_json()
    assert body["applied"] is True
    assert body["summary"]["createDepartments"] == 1
    assert body["summary"]["createPositions"] == 1

    moved = db.session.get(Employee, employee.id)
    assert moved.department_id != department.id
    assert db.session.get(Department, moved.department_id).name == "Отдел импорта"
    assert moved.position.name == "Инженер по тестам"
    assert get_structure_version() > version_before

    event = AuditEvent.query.filter_by(action="structure.imported").first()
    assert event is not None
    assert event.entity == "structure"
    assert event.details["summary"]["createDepartments"] == 1


def test_apply_from_multipart_file(portal):
    """Файл можно прислать и multipart-запросом."""
    content = _csv("email;name;department", ["new@b.ru;Новый;Отдел ИТ"])
    data = {"file": (io.BytesIO(content.encode("utf-8")), "structure.csv"),
            "apply": "true", "createMissing": "true"}
    res = portal.post("/api/structure/import", data=data,
                      content_type="multipart/form-data")
    assert res.status_code == 200
    assert res.get_json()["applied"] is True
    assert Employee.query.filter_by(email="new@b.ru").first() is not None


# --- модуль напрямую ---

def test_plan_import_readonly():
    """plan_import ничего не пишет в базу."""
    before = _counts()
    plan = importer.plan_import(
        _csv("email;name;department", ["new@b.ru;Новый;Отдел"]),
        create_missing=True)
    assert plan.can_apply is True
    assert plan.as_dict()["summary"]["createEmployees"] == 1
    assert _counts() == before


def test_apply_import_returns_false_on_errors():
    """apply_import при ошибках возвращает (план, False) и ничего не пишет."""
    before = _counts()
    plan, applied = importer.apply_import(
        _csv("email;name;department", ["new@b.ru;Новый;Отдел"]),
        create_missing=False)
    assert applied is False
    assert plan.can_apply is False
    assert _counts() == before


def test_parse_csv_rejects_unknown_format():
    """Разбор файла без нужных столбцов поднимает ImportFormatError."""
    with pytest.raises(importer.ImportFormatError):
        importer.parse_csv("name;department\nИванов;Отдел\n")

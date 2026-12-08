"""Тесты переноса структуры между окружениями (релиз 1.8.0, порция 5а).

Перенос идёт файлом ``podelu.org-structure`` в два шага: план (без записи в
базу) и применение (одна транзакция). Проверяем:

  * выгрузку: пути подразделений, ссылки на сотрудников, линии, замещения,
    настройка глубины; сотрудников в файле нет;
  * разбор файла: имя формата, версия, обязательные поля;
  * план: сопоставление по пути от корня, обновление полей, состав
    руководителей, линии и замещения, настройки, глубина, ошибки;
  * применение: база меняется, версия структуры растёт, пишется аудит;
  * правила: отсутствующие в файле подразделения не удаляются, сотрудники не
    создаются, повторная загрузка ничего не дублирует;
  * маршрут: 400 за негодный файл, 409 за ошибки в файле (и ничего не
    применено), 403 без полномочия org.manage.
"""

import datetime as dt
import io
import json

import pytest

from app.extensions import db
from app.models import (ActingAssignment, AuditEvent, Department, DepartmentLead,
                        Employee, ReportingLine, SystemSetting, User)
from app.org import transfer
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

def _department(name: str, parent=None, **fields) -> Department:
    """Создать отдел (в своей транзакции)."""
    d = Department(name=name, parent_id=parent.id if parent is not None else None,
                   **fields)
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


def _line(employee, manager, starts_at=None, ends_at=None, comment="") -> ReportingLine:
    """Функциональная линия подчинения (в своей транзакции)."""
    line = ReportingLine(employee_id=employee.id, manager_id=manager.id,
                         kind="functional", starts_at=starts_at, ends_at=ends_at,
                         comment=comment)
    db.session.add(line)
    db.session.commit()
    return line


def _acting(acting, target, starts_at, ends_at=None, comment="") -> ActingAssignment:
    """Замещение сотрудника (в своей транзакции)."""
    record = ActingAssignment(acting_employee_id=acting.id,
                              for_employee_id=target.id,
                              starts_at=starts_at, ends_at=ends_at, comment=comment)
    db.session.add(record)
    db.session.commit()
    return record


def _user(login_value: str, employee) -> User:
    """Учётная запись, связанная с сотрудником."""
    user = User(login=login_value, display_name=f"Учётка {login_value}", role="user",
                capabilities=[], auth_source="local", employee_id=employee.id)
    user.set_password("user123")
    db.session.add(user)
    db.session.commit()
    return user


def _counts() -> tuple[int, int, int, int, int]:
    """Счётчики отделов, сотрудников, назначений, линий и замещений.

    В приложении уже есть демо-данные, поэтому проверяются изменения, а не
    абсолютные значения.
    """
    return (Department.query.count(), Employee.query.count(),
            DepartmentLead.query.count(), ReportingLine.query.count(),
            ActingAssignment.query.count())


def _ref(employee, login: str = "") -> dict:
    """Ссылка на сотрудника так, как она выглядит в файле."""
    return {"externalId": employee.source_id or "",
            "email": (employee.email or "").lower(),
            "login": login,
            "fullName": employee.full_name}


def _item(path: str, *, name=None, kind="department", sort_order=100,
          description="", reports_to_none=False, leads=None) -> dict:
    """Подразделение в файле переноса."""
    item = {"path": path,
            "name": name if name is not None else path.split(" / ")[-1],
            "kind": kind, "sortOrder": sort_order, "description": description,
            "reportsToNone": reports_to_none}
    if leads is not None:
        item["leads"] = leads
    return item


def _payload(departments, *, lines=None, acting=None, settings=None,
             fmt=transfer.FORMAT, version=transfer.FORMAT_VERSION) -> dict:
    """Файл переноса целиком."""
    data = {"format": fmt, "version": version, "departments": departments}
    if lines is not None:
        data["lines"] = lines
    if acting is not None:
        data["acting"] = acting
    if settings is not None:
        data["settings"] = settings
    return data


def _text(departments, **kwargs) -> str:
    """Файл переноса в виде текста JSON."""
    return json.dumps(_payload(departments, **kwargs), ensure_ascii=False)


# --- выгрузка ---

def test_export_contains_structure_without_employees(portal):
    """В файле — пути, ссылки на сотрудников, линии и замещения."""
    root = _department("Компания")
    sales = _department("Продажи", root)
    anna = _employee("Анна Петрова", email="anna@example.test", source_id="101",
                     department=sales)
    ivan = _employee("Иван Сидоров", email="ivan@example.test", source_id="102",
                     department=sales)
    _lead(sales, anna)
    _line(ivan, anna)
    _acting(ivan, anna, dt.datetime(2026, 3, 1))

    res = portal.get("/api/structure/transfer/export")
    assert res.status_code == 200
    assert res.headers["Cache-Control"] == "no-store"
    assert "podelu-structure-" in res.headers["Content-Disposition"]

    payload = json.loads(res.get_data(as_text=True))
    assert payload["format"] == transfer.FORMAT
    assert payload["version"] == transfer.FORMAT_VERSION
    paths = [item["path"] for item in payload["departments"]]
    assert "Компания" in paths
    assert "Компания / Продажи" in paths
    assert paths.index("Компания") < paths.index("Компания / Продажи")
    by_path = {item["path"]: item for item in payload["departments"]}
    assert by_path["Компания / Продажи"]["leads"] == [
        {"employee": _ref(anna), "isPrimary": True}]
    assert payload["lines"] == [{
        "employee": _ref(ivan), "manager": _ref(anna),
        "startsAt": None, "endsAt": None, "comment": ""}]
    assert payload["acting"] == [{
        "acting": _ref(ivan), "for": _ref(anna),
        "startsAt": "2026-03-01T00:00:00", "endsAt": None, "comment": ""}]
    assert payload["settings"] == {"orgMaxDepth": 10}
    # сотрудников в файле нет — только ссылки на них
    assert "employees" not in payload


def test_export_requires_org_manage(plain):
    """Без полномочия org.manage выгрузка недоступна."""
    res = plain.get("/api/structure/transfer/export")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"


# --- разбор файла ---

@pytest.mark.parametrize("content,text", [
    ("не json", "JSON"),
    (json.dumps(_payload([_item("A")], fmt="other")), "формата"),
    (json.dumps(_payload([_item("A")], version=2)), "Версия"),
    (json.dumps({"format": transfer.FORMAT, "version": 1, "departments": []}),
     "нет списка подразделений"),
    (json.dumps({"format": transfer.FORMAT, "version": 1,
                 "departments": [{"name": ""}]}), "нет пути"),
    (json.dumps(_payload([_item("A")], lines={"employee": {}})), "должно быть списком"),
])
def test_format_errors(portal, content, text):
    """Негодный файл — 400 с понятным текстом."""
    res = portal.post("/api/structure/transfer/import", json={"content": content})
    assert res.status_code == 400
    body = res.get_json()
    assert body["error"] == "invalid_request"
    assert text in body["message"]


def test_empty_content_is_rejected(portal):
    """Пустое тело — 400."""
    res = portal.post("/api/structure/transfer/import", json={"content": "   "})
    assert res.status_code == 400
    assert "не передан" in res.get_json()["message"]


# --- план: подразделения ---

def test_plan_creates_missing_departments(portal):
    """План показывает новые подразделения и ничего не пишет в базу."""
    _department("Компания")
    before = _counts()
    content = _text([_item("Компания"),
                     _item("Компания / Продажи"),
                     _item("Компания / Продажи / Отдел продаж")])
    res = portal.post("/api/structure/transfer/import", json={"content": content})
    body = res.get_json()
    assert res.status_code == 200
    assert body["applied"] is False
    assert body["canApply"] is True
    assert body["summary"]["createDepartments"] == 2
    assert body["summary"]["unchangedDepartments"] == 1
    assert _counts() == before


def test_apply_creates_tree_under_existing_parent(portal):
    """Родитель может отсутствовать в файле, если он уже есть в портале."""
    root = _department("Компания")
    content = _text([_item("Компания / Продажи", sort_order=5)])
    res = portal.post("/api/structure/transfer/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 200
    assert res.get_json()["applied"] is True
    sales = Department.query.filter_by(name="Продажи").one()
    assert sales.parent_id == root.id
    assert sales.sort_order == 5


def test_matched_department_fields_are_updated(portal):
    """У совпавшего подразделения обновляются описание, тип, порядок и «первое лицо»."""
    root = _department("Компания", description="Было", kind="company", sort_order=100)
    content = _text([_item("Компания", kind="holding", sort_order=7,
                           description="Стало", reports_to_none=True)])

    plan = transfer.plan_transfer(content, max_depth=10)
    row = plan.departments[0]
    assert row["action"] == "update"
    assert row["changes"] == {
        "description": ["Было", "Стало"],
        "kind": ["company", "holding"],
        "sort_order": [100, 7],
        "reports_to_none": [False, True],
    }

    plan, applied = transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert applied is True
    refreshed = db.session.get(Department, root.id)
    assert refreshed.kind == "holding"
    assert refreshed.sort_order == 7
    assert refreshed.description == "Стало"
    assert refreshed.reports_to_none is True


def test_path_matching_ignores_case_and_spaces(portal):
    """Сопоставление по пути не зависит от регистра и лишних пробелов."""
    _department("Компания")
    plan = transfer.plan_transfer(_text([_item("  КОМПАНИЯ  ")]), max_depth=10)
    assert plan.departments[0]["action"] == "unchanged"
    assert "Компания" not in plan.missing_in_file


def test_missing_in_file_is_kept(portal):
    """Подразделения, которых нет в файле, остаются и перечисляются в плане."""
    root = _department("Компания")
    _department("Разработка", root)
    before = _counts()
    res = portal.post("/api/structure/transfer/import",
                      json={"content": _text([_item("Компания")]), "apply": True})
    assert res.status_code == 200
    assert "Компания / Разработка" in res.get_json()["missingInFile"]
    assert _counts() == before


def test_renamed_department_is_a_new_path(portal):
    """Переименованный отдел — новый путь: старый остаётся на месте."""
    root = _department("Компания")
    _department("Отдел кадров", root)
    plan = transfer.plan_transfer(
        _text([_item("Компания"), _item("Компания / Служба персонала")]), max_depth=10)
    actions = {row["path"]: row["action"] for row in plan.departments}
    assert actions["Компания"] == "unchanged"
    assert actions["Компания / Служба персонала"] == "create"
    assert "Компания / Отдел кадров" in plan.missing_in_file


def test_duplicate_path_is_error(portal):
    """Один и тот же путь дважды — ошибка плана."""
    plan = transfer.plan_transfer(
        _text([_item("Компания"), _item("компания")]), max_depth=10)
    assert plan.can_apply is False
    assert any("дважды" in error for error in plan.errors)


def test_unknown_parent_is_error(portal):
    """Родителя нет ни в файле, ни в портале — ошибка плана."""
    plan = transfer.plan_transfer(
        _text([_item("Компания / Продажи / Отдел")]), max_depth=10)
    assert plan.can_apply is False
    assert any("не найден" in error for error in plan.errors)


def test_name_must_match_last_path_level(portal):
    """Название обязано совпадать с последним уровнем пути."""
    plan = transfer.plan_transfer(
        _text([_item("Компания / Продажи", name="Отдел продаж")]), max_depth=10)
    assert plan.can_apply is False
    assert any("не совпадает" in error for error in plan.errors)


def test_sort_order_must_be_a_number(portal):
    """Порядок — число."""
    item = _item("Компания")
    item["sortOrder"] = "первый"
    plan = transfer.plan_transfer(_text([item]), max_depth=10)
    assert plan.can_apply is False
    assert any("не число" in error for error in plan.errors)


def test_depth_limit_blocks_apply(portal):
    """Превышение предельной глубины блокирует применение."""
    _department("Компания")
    content = _text([_item("Компания"), _item("Компания / А"),
                     _item("Компания / А / Б"), _item("Компания / А / Б / В")])
    plan = transfer.plan_transfer(content, max_depth=3)
    assert plan.can_apply is False
    assert any("глубина" in error for error in plan.errors)


# --- план: руководители и сотрудники ---

def test_leads_are_added(portal):
    """Назначения руководителей из файла добавляются."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    content = _text([_item("Компания",
                           leads=[{"employee": _ref(anna), "isPrimary": True}])])

    plan = transfer.plan_transfer(content, max_depth=10)
    assert [row["action"] for row in plan.leads] == ["add"]

    plan, applied = transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert applied is True
    assignment = DepartmentLead.query.one()
    assert assignment.department_id == root.id
    assert assignment.employee_id == anna.id
    assert assignment.is_primary is True


def test_leads_are_not_removed_without_flag(portal):
    """Состав руководителей сокращается только с флагом replace_leads."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    _lead(root, anna)
    content = _text([_item("Компания",
                           leads=[{"employee": _ref(ivan), "isPrimary": True}])])

    plan = transfer.plan_transfer(content, max_depth=10)
    assert [row["action"] for row in plan.leads] == ["add"]

    plan = transfer.plan_transfer(content, max_depth=10, replace_leads=True)
    assert sorted(row["action"] for row in plan.leads) == ["add", "remove"]

    plan, applied = transfer.apply_transfer(content, max_depth=10, replace_leads=True)
    db.session.commit()
    assert applied is True
    assert DepartmentLead.query.count() == 1
    assert DepartmentLead.query.one().employee_id == ivan.id


def test_primary_flag_follows_file(portal):
    """Признак основного руководителя приводится к файлу."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    _lead(root, anna, is_primary=True)
    _lead(root, ivan, is_primary=False)
    content = _text([_item("Компания", leads=[
        {"employee": _ref(anna), "isPrimary": False},
        {"employee": _ref(ivan), "isPrimary": True}])])

    plan = transfer.plan_transfer(content, max_depth=10)
    updates = {row["employeeName"]: row["isPrimary"]
               for row in plan.leads if row["action"] == "update"}
    assert updates == {"Анна": False, "Иван": True}

    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert DepartmentLead.query.filter_by(employee_id=ivan.id).one().is_primary is True
    assert DepartmentLead.query.filter_by(employee_id=anna.id).one().is_primary is False


def test_two_primary_leads_in_file_is_error(portal):
    """Два основных руководителя в файле — ошибка плана."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    content = _text([_item("Компания", leads=[
        {"employee": _ref(anna), "isPrimary": True},
        {"employee": _ref(ivan), "isPrimary": True}])])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("несколько основных" in error for error in plan.errors)


def test_missing_employee_blocks_apply(portal):
    """Не найденный сотрудник — ошибка плана: 409 и в базе ничего не меняется."""
    _department("Компания")
    content = _text([_item("Компания", leads=[
        {"employee": {"email": "nobody@example.test", "fullName": "Никто"},
         "isPrimary": True}])])
    res = portal.post("/api/structure/transfer/import",
                      json={"content": content, "apply": True})
    assert res.status_code == 409
    body = res.get_json()
    assert body["error"] == "import_has_errors"
    assert body["applied"] is False
    assert body["canApply"] is False
    assert DepartmentLead.query.count() == 0


def test_skip_missing_employees(portal):
    """С флагом skip_missing_employees назначение пропускается с предупреждением."""
    _department("Компания")
    content = _text([_item("Компания", leads=[
        {"employee": {"email": "nobody@example.test", "fullName": "Никто"},
         "isPrimary": True}])])
    res = portal.post("/api/structure/transfer/import",
                      json={"content": content, "skipMissingEmployees": True,
                            "apply": True})
    assert res.status_code == 200
    body = res.get_json()
    assert body["summary"]["errors"] == 0
    assert body["summary"]["warnings"] == 1
    assert DepartmentLead.query.count() == 0


def test_employee_resolved_by_external_id_email_and_login(portal):
    """Сотрудник ищется по табельному номеру, email и логину."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", source_id="101", department=root)
    ivan = _employee("Иван", email="ivan@example.test", source_id="102", department=root)
    olga = _employee("Ольга", email="olga@example.test", source_id="103", department=root)
    _user("olga_login", olga)
    content = _text([_item("Компания", leads=[
        {"employee": {"externalId": "101"}, "isPrimary": True},
        {"employee": {"email": "IVAN@example.test"}, "isPrimary": False},
        {"employee": {"login": "OLGA_LOGIN"}, "isPrimary": False}])])

    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is True
    assert {row["employeeName"] for row in plan.leads} == {"Анна", "Иван", "Ольга"}


def test_ambiguous_reference_is_error(portal):
    """Ссылка указывает на разных сотрудников — ошибка плана."""
    _department("Компания")
    _employee("Анна", email="anna@example.test", source_id="101")
    _employee("Иван", email="ivan@example.test", source_id="102")
    content = _text([_item("Компания", leads=[
        {"employee": {"externalId": "101", "email": "ivan@example.test"},
         "isPrimary": True}])])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("разных сотрудников" in error for error in plan.errors)


def test_reference_without_identifiers_is_error(portal):
    """В ссылке нет ни табельного номера, ни email, ни логина — ошибка плана."""
    content = _text([_item("Компания", leads=[
        {"employee": {"fullName": "Кто-то"}, "isPrimary": True}])])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("ни табельного номера" in error for error in plan.errors)


def test_employees_are_not_created(portal):
    """Перенос структуры не создаёт сотрудников."""
    _department("Компания")
    before = _counts()
    content = _text([_item("Компания"), _item("Компания / Продажи", leads=[
        {"employee": {"email": "new@example.test", "fullName": "Новый сотрудник"},
         "isPrimary": True}])])
    res = portal.post("/api/structure/transfer/import",
                      json={"content": content, "skipMissingEmployees": True,
                            "apply": True})
    assert res.status_code == 200
    after = _counts()
    assert after[1] == before[1]
    assert after[2] == before[2]


# --- план: линии и замещения ---

def test_new_line_is_added(portal):
    """Новая линия планируется и записывается."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    content = _text([_item("Компания")], lines=[
        {"employee": _ref(ivan), "manager": _ref(anna),
         "startsAt": "2026-03-01T00:00:00", "endsAt": None, "comment": "Проект"}])

    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is True
    assert plan.lines_skipped == 0
    assert len(plan.lines) == 1

    before = _counts()
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert _counts()[3] == before[3] + 1
    line = ReportingLine.query.filter_by(employee_id=ivan.id, manager_id=anna.id).one()
    assert line.comment == "Проект"
    assert line.starts_at == dt.datetime(2026, 3, 1)


def test_existing_line_is_not_duplicated(portal):
    """Линия на пару в базе одна: файл её не дублирует и не меняет период."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    _line(ivan, anna, starts_at=dt.datetime(2026, 1, 1), ends_at=dt.datetime(2026, 2, 1))
    content = _text([_item("Компания")], lines=[
        {"employee": _ref(ivan), "manager": _ref(anna),
         "startsAt": "2026-01-15T00:00:00", "endsAt": "2026-01-20T00:00:00"},
        {"employee": _ref(ivan), "manager": _ref(anna),
         "startsAt": "2026-03-01T00:00:00", "endsAt": None, "comment": "Новый период"}])

    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is True
    assert plan.lines == []
    assert plan.lines_skipped == 2
    # период существующей линии отличается от файла — об этом сказано в плане
    assert any("другим периодом" in warning for warning in plan.warnings)

    before = _counts()
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert _counts() == before
    line = ReportingLine.query.one()
    assert line.starts_at == dt.datetime(2026, 1, 1)
    assert line.ends_at == dt.datetime(2026, 2, 1)


def test_line_cycle_blocks_apply(portal):
    """Линия, замыкающая подчинение, блокирует применение."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    _employee("Иван", email="ivan@example.test", department=root, manager=anna)
    ivan = Employee.query.filter_by(email="ivan@example.test").one()
    content = _text([_item("Компания")],
                    lines=[{"employee": _ref(anna), "manager": _ref(ivan)}])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("замкнёт" in error for error in plan.errors)


def test_line_to_direct_manager_is_warning(portal):
    """Линия к непосредственному руководителю — предупреждение, не ошибка."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root, manager=anna)
    content = _text([_item("Компания")],
                    lines=[{"employee": _ref(ivan), "manager": _ref(anna)}])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is True
    assert plan.lines == []
    assert any("и так подчиняется" in warning for warning in plan.warnings)


def test_acting_added_and_overlap_skipped(portal):
    """Замещение с пересекающимся периодом не дублируется."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    _acting(ivan, anna, dt.datetime(2026, 1, 1), dt.datetime(2026, 2, 1))
    content = _text([_item("Компания")], acting=[
        {"acting": _ref(ivan), "for": _ref(anna),
         "startsAt": "2026-01-10T00:00:00", "endsAt": "2026-01-20T00:00:00"},
        {"acting": _ref(ivan), "for": _ref(anna),
         "startsAt": "2026-03-01T00:00:00", "endsAt": None, "comment": "Отпуск"}])

    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is True
    assert plan.acting_skipped == 1
    assert len(plan.acting) == 1

    before = _counts()
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert _counts()[4] == before[4] + 1


def test_acting_without_start_is_error(portal):
    """Замещение без начала — ошибка плана."""
    root = _department("Компания")
    anna = _employee("Анна", email="anna@example.test", department=root)
    ivan = _employee("Иван", email="ivan@example.test", department=root)
    content = _text([_item("Компания")], acting=[
        {"acting": _ref(ivan), "for": _ref(anna), "startsAt": None}])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("не указано начало" in error for error in plan.errors)


# --- настройки ---

def test_settings_applied_only_with_flag(portal):
    """Настройка глубины применяется только с флагом apply_settings."""
    _department("Компания")
    content = _text([_item("Компания")], settings={"orgMaxDepth": 12})

    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.settings["changed"] is False
    assert plan.settings["portal"] == 10
    assert any("не применяется" in warning for warning in plan.warnings)

    plan = transfer.plan_transfer(content, max_depth=10, apply_settings=True)
    assert plan.settings["changed"] is True

    transfer.apply_transfer(content, max_depth=10, apply_settings=True)
    db.session.commit()
    assert SystemSetting.query.filter_by(key="org_max_depth").one().value == "12"


def test_settings_out_of_range_is_error(portal):
    """Глубина вне границ настройки — ошибка плана."""
    content = _text([_item("Компания")], settings={"orgMaxDepth": 99})
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("допустимо" in error for error in plan.errors)


# --- маршрут: применение, аудит, повторная загрузка ---

def test_apply_bumps_version_and_writes_audit(portal):
    """Применение поднимает версию структуры и пишет сводную запись аудита."""
    _department("Компания")
    before = get_structure_version()
    res = portal.post("/api/structure/transfer/import", json={
        "content": _text([_item("Компания"), _item("Компания / Продажи")]),
        "apply": True})
    assert res.status_code == 200
    assert get_structure_version() > before
    event = AuditEvent.query.filter_by(action="structure.transferred").one()
    assert event.details["summary"]["createDepartments"] == 1


def test_import_requires_org_manage(plain):
    """Без полномочия org.manage загрузка недоступна."""
    res = plain.post("/api/structure/transfer/import",
                     json={"content": _text([_item("Компания")])})
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"


def test_import_from_uploaded_file(portal):
    """Файл можно передать как multipart-загрузку."""
    _department("Компания")
    before = _counts()
    content = _text([_item("Компания"), _item("Компания / Продажи")])
    res = portal.post("/api/structure/transfer/import",
                      data={"file": (io.BytesIO(content.encode("utf-8")), "structure.json"),
                            "apply": "true"},
                      content_type="multipart/form-data")
    assert res.status_code == 200
    assert res.get_json()["applied"] is True
    assert _counts()[0] == before[0] + 1


def test_repeated_import_changes_nothing(portal):
    """Повторная загрузка того же файла ничего не дублирует."""
    root = _department("Компания")
    sales = _department("Продажи", root)
    anna = _employee("Анна", email="anna@example.test", source_id="101", department=sales)
    ivan = _employee("Иван", email="ivan@example.test", source_id="102", department=sales)
    _lead(sales, anna)
    _line(ivan, anna)
    _acting(ivan, anna, dt.datetime(2026, 1, 1))
    exported = portal.get("/api/structure/transfer/export").get_data(as_text=True)
    before = _counts()

    for _ in range(2):
        res = portal.post("/api/structure/transfer/import",
                          json={"content": exported, "apply": True})
        assert res.status_code == 200
        summary = res.get_json()["summary"]
        assert summary["createDepartments"] == 0
        assert summary["updateDepartments"] == 0
        assert summary["addLeads"] == 0
        assert summary["addLines"] == 0
        assert summary["addActing"] == 0
        assert summary["skipLines"] == 1
        assert summary["skipActing"] == 1

    assert _counts() == before

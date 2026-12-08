"""Тесты массового переноса сотрудников (релиз 1.8.0, порция 5б).

Перенос идёт файлом ``podelu.employees`` в два шага: план (без записи в базу) и
применение (одна транзакция). Проверяем:

  * выгрузку: JSON, CSV и ZIP с фото; сотрудников без учётных записей;
  * разбор файла: имя формата, версия, обязательные столбцы, пределы;
  * сопоставление: email, табельный номер, повторы и неоднозначность;
  * правила полей: пустое в системе заполняется, пустое в файле не стирается,
    расхождение по умолчанию остаётся за системой, решения «из файла» и «своё»;
  * правило живой синхронизации: правку человека файл не затирает;
  * подразделения и должности создаются по пути и названию;
  * подчинение: руководитель из файла, ненайденный — предупреждение, цикл —
    ошибка;
  * фото: новое записывается, то же содержимое расхождением не считается;
  * маршрут: 400 за негодный файл, 409 за ошибки (и ничего не применено),
    403 без полномочия org.manage.
"""

import datetime as dt
import io
import json
import zipfile

import pytest

from app.extensions import db
from app.models import (AuditEvent, Department, Employee, Position, User)
from app.org import employee_transfer as transfer
from app.org.state import get_structure_version
from conftest import login, make_user

# Минимальный JPEG: по сигнатуре распознаётся как изображение.
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 32
JPEG_OTHER = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x11" * 32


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
    d = Department(name=name, parent_id=parent.id if parent is not None else None, **fields)
    db.session.add(d)
    db.session.commit()
    return d


def _employee(name: str, email=None, source_id=None, department=None, manager=None,
              position=None, **fields) -> Employee:
    """Создать сотрудника (в своей транзакции)."""
    e = Employee(full_name=name, email=email, source_id=source_id,
                 department_id=department.id if department is not None else None,
                 manager_id=manager.id if manager is not None else None,
                 position_id=position.id if position is not None else None,
                 **fields)
    db.session.add(e)
    db.session.commit()
    return e


def _position(name: str) -> Position:
    """Создать должность."""
    position = Position(name=name)
    db.session.add(position)
    db.session.commit()
    return position


def _record(email: str, **fields) -> dict:
    """Запись сотрудника в файле переноса."""
    record = {"email": email, "fullName": "", "externalId": ""}
    record.update(fields)
    return record


def _document(records, **kwargs) -> dict:
    """Документ ``podelu.employees``."""
    data = {"format": transfer.FORMAT, "version": transfer.FORMAT_VERSION,
            "employees": records}
    data.update(kwargs)
    return data


def _text(records, **kwargs) -> str:
    """Документ в виде текста JSON."""
    return json.dumps(_document(records, **kwargs), ensure_ascii=False)


def _counts() -> tuple[int, int, int, int]:
    """Счётчики сотрудников, отделов, должностей и учётных записей."""
    return (Employee.query.count(), Department.query.count(),
            Position.query.count(), User.query.count())


def _field(entry: dict, key: str) -> dict | None:
    """Поле записи плана по имени."""
    return next((item for item in entry["fields"] if item["field"] == key), None)


def _edited(employee: Employee) -> Employee:
    """Сделать сотрудника правленным в портале после синхронизации."""
    moment = dt.datetime(2026, 1, 1, 12, 0, 0)
    employee.source_synced_at = moment - dt.timedelta(days=1)
    employee.updated_at = moment
    db.session.commit()
    return employee


# --- выгрузка ---

def test_export_document_contains_cards_without_accounts(portal):
    """В файле — карточки сотрудников, без логинов и паролей."""
    root = _department("Компания")
    sales = _department("Продажи", root)
    position = _position("Инженер")
    anna = _employee("Анна Петрова", email="anna@example.test", source_id="101",
                     department=sales, position=position, phone="+7 900 000-00-01",
                     telegram="@anna", work_mode="Пн–Пт", location="Москва",
                     birth_date=dt.date(1990, 5, 1))
    _employee("Иван Сидоров", email="ivan@example.test", department=sales, manager=anna)

    res = portal.get("/api/employees/transfer/export?format=json")
    assert res.status_code == 200
    assert res.headers["Cache-Control"] == "no-store"
    assert "podelu-employees-" in res.headers["Content-Disposition"]

    payload = json.loads(res.get_data(as_text=True))
    assert payload["format"] == transfer.FORMAT
    assert payload["version"] == transfer.FORMAT_VERSION
    by_email = {item["email"]: item for item in payload["employees"]}
    anna_record = by_email["anna@example.test"]
    assert anna_record["fullName"] == "Анна Петрова"
    assert anna_record["externalId"] == "101"
    assert anna_record["department"] == "Компания / Продажи"
    assert anna_record["position"] == "Инженер"
    assert anna_record["birthDate"] == "1990-05-01"
    assert anna_record["isActive"] is True
    assert by_email["ivan@example.test"]["manager"] == "anna@example.test"
    assert "login" not in anna_record
    assert "password" not in anna_record


def test_export_csv_has_russian_headers(portal):
    """CSV-выгрузка: разделитель «;» и русские заголовки."""
    _employee("Анна Петрова", email="anna@example.test", source_id="101")
    res = portal.get("/api/employees/transfer/export?format=csv")
    assert res.status_code == 200
    text = res.get_data(as_text=True).lstrip("\ufeff")
    lines = text.splitlines()
    assert lines[0].startswith("Email;Табельный номер;ФИО")
    # в приложении есть демо-данные, поэтому ищем строку по email
    assert any("anna@example.test" in line for line in lines[1:])


def test_export_zip_contains_photos(portal):
    """ZIP: employees.json со ссылкой на фото, папка avatars и README."""
    employee = _employee("Анна Петрова", email="anna@example.test")
    photos = {employee.id: ("avatars/1.jpg", JPEG)}
    data = transfer.export_zip(photos)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        assert "employees.json" in names
        assert "avatars/1.jpg" in names
        assert "README.txt" in names
        payload = json.loads(archive.read("employees.json").decode("utf-8"))
    # в приложении есть демо-данные, поэтому ищем запись по email, а не по номеру
    record = next(item for item in payload["employees"]
                  if item["email"] == "anna@example.test")
    assert record["photo"] == "avatars/1.jpg"


def test_export_requires_org_manage(plain):
    """Без полномочия org.manage выгрузка недоступна."""
    res = plain.get("/api/employees/transfer/export?format=json")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"


# --- разбор файла ---

@pytest.mark.parametrize("source,text", [
    ("не json и не csv", "email"),
    (json.dumps(_document([], format="other")), "формата"),
    (json.dumps(_document([], version=2)), "Версия"),
    (json.dumps({"format": transfer.FORMAT, "version": 1}), "нет списка сотрудников"),
    ("ФИО;Телефон\nИванов;+7", "email или табельный номер"),
    ("", "пустой"),
])
def test_format_errors(portal, source, text):
    """Негодный файл — 400 с понятным текстом."""
    res = portal.post("/api/employees/transfer/import", json={"content": source})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"
    assert text in res.get_json()["message"]


def test_too_many_records_is_rejected(portal):
    """Больше 5000 записей — 400."""
    records = [_record(f"user{i}@example.test", fullName=f"Сотрудник {i}")
               for i in range(5001)]
    res = portal.post("/api/employees/transfer/import", json={"content": _text(records)})
    assert res.status_code == 400
    assert "5000" in res.get_json()["message"]


def test_archive_limit_is_above_export_size(portal):
    """Предел архива заведомо больше выгрузки: иначе свой же файл не загрузить."""
    assert transfer.MAX_ARCHIVE_BYTES >= 200 * 1024 * 1024
    assert transfer.MAX_ARCHIVE_BYTES > transfer.MAX_BYTES


def test_too_large_archive_is_rejected(portal):
    """Архив больше предела — 400 с понятным текстом."""
    with pytest.raises(transfer.TransferFormatError) as error:
        transfer.parse_transfer(b"PK" + b"\x00" * (transfer.MAX_ARCHIVE_BYTES + 1))
    assert "200 МБ" in str(error.value)


def test_csv_with_english_headers_is_read(portal):
    """CSV понимает и английские заголовки, и разделитель «,»."""
    _department("Компания")
    text = ("email,fullName,department,position,isActive\n"
            "anna@example.test,Анна Петрова,Компания,Инженер,да\n")
    plan = transfer.plan_transfer(text, max_depth=10)
    assert plan.can_apply is True
    entry = plan.entries[0]
    assert entry["action"] == "create"
    assert entry["fullName"] == "Анна Петрова"


# --- сопоставление ---

def test_employee_matched_by_email(portal):
    """Сотрудник находится по email (регистр не важен)."""
    anna = _employee("Анна Петрова", email="anna@example.test", phone="+7 900 000-00-01")
    plan = transfer.plan_transfer(
        _text([_record("ANNA@example.test", fullName="Анна Петрова", phone="+7 900 000-00-02")]),
        max_depth=10)
    entry = plan.entries[0]
    assert entry["employeeId"] == anna.id
    assert _field(entry, "phone")["conflict"] is True


def test_employee_matched_by_external_id(portal):
    """Если email в файле нет, сотрудник ищется по табельному номеру."""
    anna = _employee("Анна Петрова", email="anna@example.test", source_id="101")
    plan = transfer.plan_transfer(
        _text([{"externalId": "101", "fullName": "Анна Петрова", "phone": "+7 900 000-00-01"}]),
        max_depth=10)
    assert plan.entries[0]["employeeId"] == anna.id


def test_ambiguous_identifiers_are_error(portal):
    """Email и табельный номер указывают на разных сотрудников — ошибка."""
    _employee("Анна Петрова", email="anna@example.test", source_id="101")
    _employee("Иван Сидоров", email="ivan@example.test", source_id="102")
    plan = transfer.plan_transfer(
        _text([_record("anna@example.test", externalId="102", fullName="Анна Петрова")]),
        max_depth=10)
    assert plan.can_apply is False
    assert any("разных сотрудников" in error for error in plan.entries[0]["errors"])


def test_duplicate_email_in_file_is_error(portal):
    """Повтор email в файле — ошибка."""
    plan = transfer.plan_transfer(
        _text([_record("anna@example.test", fullName="Анна"),
               _record("anna@example.test", fullName="Анна 2")]), max_depth=10)
    assert plan.can_apply is False
    assert any("повторяется" in error for error in plan.entries[1]["errors"])


def test_record_without_identifiers_is_error(portal):
    """Запись без email и табельного номера — ошибка."""
    plan = transfer.plan_transfer(_text([{"fullName": "Кто-то"}]), max_depth=10)
    assert plan.can_apply is False
    assert any("нет ни email" in error for error in plan.entries[0]["errors"])


def test_new_employee_is_created_without_account(portal):
    """Новый сотрудник создаётся без учётной записи, табельный номер пишется."""
    _department("Компания")
    before = _counts()
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             externalId="101", department="Компания")])
    plan, applied = transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert applied is True
    assert plan.entries[0]["action"] == "create"
    after = _counts()
    assert after[0] == before[0] + 1
    assert after[3] == before[3]          # учётных записей не прибавилось
    anna = Employee.query.filter_by(email="anna@example.test").one()
    assert anna.source_id == "101"
    assert anna.department.name == "Компания"


def test_employees_missing_from_file_are_untouched(portal):
    """Сотрудники, которых нет в файле, не отключаются."""
    _employee("Анна Петрова", email="anna@example.test", is_active=True)
    ivan = _employee("Иван Сидоров", email="ivan@example.test", is_active=True)
    content = _text([_record("anna@example.test", fullName="Анна Петрова")])
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert db.session.get(Employee, ivan.id).is_active is True


# --- правила полей ---

def test_empty_in_portal_is_filled_without_question(portal):
    """Поле, пустое в системе, заполняется из файла без расхождения."""
    anna = _employee("Анна Петрова", email="anna@example.test")
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             telegram="@anna", location="Москва")])
    plan = transfer.plan_transfer(content, max_depth=10)
    telegram = _field(plan.entries[0], "telegram")
    assert telegram["conflict"] is False
    assert telegram["choice"] == "incoming"
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    refreshed = db.session.get(Employee, anna.id)
    assert refreshed.telegram == "@anna"
    assert refreshed.location == "Москва"


def test_empty_in_file_does_not_erase(portal):
    """Пустое поле в файле ничего не стирает."""
    anna = _employee("Анна Петрова", email="anna@example.test", telegram="@anna",
                     phone="+7 900 000-00-01")
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             telegram="", phone="")])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.entries[0]["fields"] == []
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    refreshed = db.session.get(Employee, anna.id)
    assert refreshed.telegram == "@anna"
    assert refreshed.phone == "+7 900 000-00-01"


def test_conflict_keeps_portal_value_by_default(portal):
    """Расхождение по умолчанию остаётся за системой."""
    anna = _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             position="Ведущий инженер")])
    plan = transfer.plan_transfer(content, max_depth=10)
    field = _field(plan.entries[0], "position")
    assert field["conflict"] is True
    assert field["choice"] == "current"
    assert field["current"] == "Инженер"
    assert field["incoming"] == "Ведущий инженер"
    assert field["choices"] == ["current", "incoming", "custom"]
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert db.session.get(Employee, anna.id).position.name == "Инженер"


def test_decision_incoming_applies_file_value(portal):
    """Решение «из файла» записывает значение файла."""
    anna = _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             position="Ведущий инженер")])
    decisions = {"anna@example.test": {"fields": {"position": {"choice": "incoming"}}}}
    plan, applied = transfer.apply_transfer(content, max_depth=10, decisions=decisions)
    db.session.commit()
    assert applied is True
    assert db.session.get(Employee, anna.id).position.name == "Ведущий инженер"


def test_decision_custom_applies_own_value(portal):
    """Решение «своё» записывает введённое значение."""
    anna = _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             position="Ведущий инженер")])
    decisions = {"anna@example.test": {"fields": {"position": {
        "choice": "custom", "value": "Главный инженер"}}}}
    transfer.apply_transfer(content, max_depth=10, decisions=decisions)
    db.session.commit()
    assert db.session.get(Employee, anna.id).position.name == "Главный инженер"


def test_unavailable_decision_is_error(portal):
    """Решение, которого нет среди доступных, — ошибка плана."""
    _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             position="Ведущий инженер")])
    decisions = {"anna@example.test": {"fields": {"position": {"choice": "merge"}}}}
    plan = transfer.plan_transfer(content, max_depth=10, decisions=decisions)
    assert plan.can_apply is False
    assert any("недоступно" in error for error in plan.entries[0]["errors"])


def test_custom_email_must_be_free(portal):
    """Своё значение email не должно быть занято другим сотрудником."""
    _employee("Анна Петрова", email="anna@example.test")
    _employee("Иван Сидоров", email="ivan@example.test")
    content = _text([_record("anna@example.test", fullName="Анна Петрова", phone="+7 900")])
    decisions = {"anna@example.test": {"fields": {"email": {
        "choice": "custom", "value": "ivan@example.test"}}}}
    plan = transfer.plan_transfer(content, max_depth=10, decisions=decisions)
    assert plan.can_apply is False
    assert any("уже занят" in error for error in plan.entries[0]["errors"])


def test_custom_email_applies_even_when_file_matches(portal):
    """Явное решение «своё» действует и там, где файл совпадает с системой."""
    anna = _employee("Анна Петрова", email="anna@example.test")
    content = _text([_record("anna@example.test", fullName="Анна Петрова")])
    decisions = {"anna@example.test": {"fields": {"email": {
        "choice": "custom", "value": "anna.petrova@example.test"}}}}
    plan = transfer.plan_transfer(content, max_depth=10, decisions=decisions)
    assert plan.can_apply is True
    field = _field(plan.entries[0], "email")
    assert field["choice"] == "custom"
    assert "custom" in field["choices"]
    transfer.apply_transfer(content, max_depth=10, decisions=decisions)
    db.session.commit()
    assert db.session.get(Employee, anna.id).email == "anna.petrova@example.test"


def test_matching_field_without_decision_stays_out_of_plan(portal):
    """Совпадающее поле без решения в плане не показывается."""
    _employee("Анна Петрова", email="anna@example.test")
    content = _text([_record("anna@example.test", fullName="Анна Петрова")])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.entries[0]["fields"] == []


# --- правило живой синхронизации ---

def test_portal_edit_is_not_overwritten(portal):
    """Запись, правленную в портале, файл не затирает."""
    anna = _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    _edited(anna)
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             position="Ведущий инженер")])

    plan = transfer.plan_transfer(content, max_depth=10)
    field = _field(plan.entries[0], "position")
    assert field["choices"] == ["current", "custom"]
    assert "правили в портале" in field["note"]

    decisions = {"anna@example.test": {"fields": {"position": {"choice": "incoming"}}}}
    blocked = transfer.plan_transfer(content, max_depth=10, decisions=decisions)
    assert blocked.can_apply is False

    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert db.session.get(Employee, anna.id).position.name == "Инженер"


def test_portal_edit_can_be_overwritten_by_flag(portal):
    """С флагом overwrite_portal_edits значение из файла применить можно."""
    anna = _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    _edited(anna)
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             position="Ведущий инженер")])
    decisions = {"anna@example.test": {"fields": {"position": {"choice": "incoming"}}}}
    plan, applied = transfer.apply_transfer(content, max_depth=10, decisions=decisions,
                                            overwrite_portal_edits=True)
    db.session.commit()
    assert applied is True
    assert db.session.get(Employee, anna.id).position.name == "Ведущий инженер"


# --- справочники и подчинение ---

def test_departments_and_positions_are_created(portal):
    """Недостающие подразделения и должности создаются по пути и названию."""
    before = _counts()
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             department="Компания / Продажи", position="Инженер")])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.as_dict()["summary"]["newDepartments"] == 2
    assert plan.as_dict()["summary"]["newPositions"] == 1
    transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    after = _counts()
    assert after[1] == before[1] + 2
    assert after[2] == before[2] + 1
    anna = Employee.query.filter_by(email="anna@example.test").one()
    assert anna.department.name == "Продажи"
    assert anna.department.parent.name == "Компания"
    assert anna.position.name == "Инженер"


def test_manager_from_file_is_assigned(portal):
    """Руководитель может быть указан другой записью того же файла."""
    content = _text([
        _record("boss@example.test", fullName="Начальник"),
        _record("anna@example.test", fullName="Анна Петрова", manager="boss@example.test"),
    ])
    plan, applied = transfer.apply_transfer(content, max_depth=10)
    db.session.commit()
    assert applied is True
    anna = Employee.query.filter_by(email="anna@example.test").one()
    boss = Employee.query.filter_by(email="boss@example.test").one()
    assert anna.manager_id == boss.id


def test_unknown_manager_is_warning(portal):
    """Ненайденный руководитель — предупреждение, а не ошибка."""
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             manager="nobody@example.test")])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is True
    assert any("не найден" in warning for warning in plan.entries[0]["warnings"])
    assert _field(plan.entries[0], "manager") is None


def test_self_manager_is_error(portal):
    """Сотрудник не может быть своим руководителем."""
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             manager="anna@example.test")])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("своим руководителем" in error for error in plan.entries[0]["errors"])


def test_reporting_cycle_blocks_apply(portal):
    """Цикл подчинения в объединённом графе блокирует применение."""
    anna = _employee("Анна Петрова", email="anna@example.test")
    ivan = _employee("Иван Сидоров", email="ivan@example.test", manager=anna)
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             manager="ivan@example.test")])
    plan = transfer.plan_transfer(content, max_depth=10)
    assert plan.can_apply is False
    assert any("Цикл подчинения" in error for error in plan.entries[0]["errors"])
    assert db.session.get(Employee, ivan.id).manager_id == anna.id


def test_depth_limit_blocks_apply(portal):
    """Превышение предельной глубины блокирует применение."""
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             department="А / Б / В")])
    plan = transfer.plan_transfer(content, max_depth=2)
    assert plan.can_apply is False
    assert any("глубина" in error for error in plan.errors)


# --- фото ---

def _zip_with(records, photos: dict[str, bytes]) -> bytes:
    """ZIP-архив с документом и фото."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("employees.json", json.dumps(_document(records), ensure_ascii=False))
        for name, blob in photos.items():
            archive.writestr(name, blob)
    return buffer.getvalue()


def test_photo_is_written(app, portal):
    """Фото из архива записывается сотруднику."""
    anna = _employee("Анна Петрова", email="anna@example.test")
    data = _zip_with([_record("anna@example.test", fullName="Анна Петрова",
                              photo="avatars/1.jpg")],
                     {"avatars/1.jpg": JPEG})
    plan, applied = transfer.apply_transfer(data, max_depth=10,
                                            photos_dir=app.config["PHOTOS_DIR"])
    db.session.commit()
    assert applied is True
    refreshed = db.session.get(Employee, anna.id)
    assert refreshed.photo_file
    import os

    assert os.path.isfile(os.path.join(app.config["PHOTOS_DIR"], refreshed.photo_file))


def test_same_photo_is_not_a_conflict(app, portal):
    """То же самое фото расхождением не считается."""
    anna = _employee("Анна Петрова", email="anna@example.test")
    data = _zip_with([_record("anna@example.test", fullName="Анна Петрова",
                              photo="avatars/1.jpg")],
                     {"avatars/1.jpg": JPEG})
    photos_dir = app.config["PHOTOS_DIR"]
    transfer.apply_transfer(data, max_depth=10, photos_dir=photos_dir)
    db.session.commit()
    first = db.session.get(Employee, anna.id).photo_file

    plan = transfer.plan_transfer(data, max_depth=10, photos_dir=photos_dir)
    assert plan.entries[0]["fields"] == []
    transfer.apply_transfer(data, max_depth=10, photos_dir=photos_dir)
    db.session.commit()
    assert db.session.get(Employee, anna.id).photo_file == first


def test_other_photo_is_a_conflict(app, portal):
    """Другое фото — расхождение с выбором «оставить» или «заменить»."""
    anna = _employee("Анна Петрова", email="anna@example.test")
    photos_dir = app.config["PHOTOS_DIR"]
    first = _zip_with([_record("anna@example.test", fullName="Анна Петрова",
                               photo="avatars/1.jpg")],
                      {"avatars/1.jpg": JPEG})
    transfer.apply_transfer(first, max_depth=10, photos_dir=photos_dir)
    db.session.commit()
    old_file = db.session.get(Employee, anna.id).photo_file

    second = _zip_with([_record("anna@example.test", fullName="Анна Петрова",
                                photo="avatars/2.jpg")],
                       {"avatars/2.jpg": JPEG_OTHER})
    plan = transfer.plan_transfer(second, max_depth=10, photos_dir=photos_dir)
    field = _field(plan.entries[0], "photo")
    assert field["conflict"] is True
    assert field["choices"] == ["current", "incoming"]

    decisions = {"anna@example.test": {"fields": {"photo": {"choice": "incoming"}}}}
    transfer.apply_transfer(second, max_depth=10, photos_dir=photos_dir, decisions=decisions)
    db.session.commit()
    assert db.session.get(Employee, anna.id).photo_file != old_file


def test_photo_missing_in_archive_is_warning(portal):
    """Фото, которого нет в архиве, — предупреждение."""
    data = _zip_with([_record("anna@example.test", fullName="Анна Петрова",
                              photo="avatars/9.jpg")], {})
    plan = transfer.plan_transfer(data, max_depth=10)
    assert plan.can_apply is True
    assert any("в архиве нет" in warning for warning in plan.entries[0]["warnings"])


# --- маршрут: план, применение, аудит ---

def test_route_plan_does_not_write(portal):
    """План по маршруту ничего не записывает в базу."""
    before = _counts()
    res = portal.post("/api/employees/transfer/import", json={
        "content": _text([_record("anna@example.test", fullName="Анна Петрова")]),
    })
    assert res.status_code == 200
    body = res.get_json()
    assert body["applied"] is False
    assert body["canApply"] is True
    assert body["summary"]["create"] == 1
    assert _counts() == before


def test_route_apply_bumps_version_and_writes_audit(portal):
    """Применение поднимает версию структуры и пишет сводную запись аудита."""
    before = get_structure_version()
    res = portal.post("/api/employees/transfer/import", json={
        "content": _text([_record("anna@example.test", fullName="Анна Петрова")]),
        "apply": True,
    })
    assert res.status_code == 200
    assert res.get_json()["applied"] is True
    assert get_structure_version() > before
    event = AuditEvent.query.filter_by(action="employees.transferred").one()
    assert event.details["summary"]["create"] == 1


def test_route_apply_with_errors_changes_nothing(portal):
    """План с ошибками: 409 и в базе ничего не меняется."""
    before = _counts()
    res = portal.post("/api/employees/transfer/import", json={
        "content": _text([_record("anna@example.test", fullName="Анна Петрова",
                                  manager="anna@example.test")]),
        "apply": True,
    })
    assert res.status_code == 409
    body = res.get_json()
    assert body["error"] == "import_has_errors"
    assert body["applied"] is False
    assert _counts() == before


def test_route_imports_zip_file(app, portal):
    """ZIP-архив можно передать файлом: фото попадает сотруднику."""
    data = _zip_with([_record("anna@example.test", fullName="Анна Петрова",
                              photo="avatars/1.jpg")],
                     {"avatars/1.jpg": JPEG})
    res = portal.post("/api/employees/transfer/import",
                      data={"file": (io.BytesIO(data), "employees.zip"), "apply": "true"},
                      content_type="multipart/form-data")
    assert res.status_code == 200
    assert res.get_json()["applied"] is True
    anna = Employee.query.filter_by(email="anna@example.test").one()
    assert anna.photo_file


def test_route_accepts_decisions(portal):
    """Решения передаются вместе с применением."""
    _employee("Анна Петрова", email="anna@example.test", position=_position("Инженер"))
    res = portal.post("/api/employees/transfer/import", json={
        "content": _text([_record("anna@example.test", fullName="Анна Петрова",
                                  position="Ведущий инженер")]),
        "decisions": {"anna@example.test": {"fields": {"position": {"choice": "incoming"}}}},
        "apply": True,
    })
    assert res.status_code == 200
    anna = Employee.query.filter_by(email="anna@example.test").one()
    assert anna.position.name == "Ведущий инженер"


def test_import_requires_org_manage(plain):
    """Без полномочия org.manage загрузка недоступна."""
    res = plain.post("/api/employees/transfer/import",
                     json={"content": _text([_record("anna@example.test")])})
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"


def test_repeated_import_changes_nothing(portal):
    """Повторная загрузка того же файла ничего не дублирует."""
    _department("Компания")
    content = _text([_record("anna@example.test", fullName="Анна Петрова",
                             externalId="101", department="Компания",
                             position="Инженер", phone="+7 900 000-00-01")])
    first = portal.post("/api/employees/transfer/import",
                        json={"content": content, "apply": True})
    assert first.status_code == 200
    before = _counts()

    second = portal.post("/api/employees/transfer/import",
                         json={"content": content, "apply": True})
    assert second.status_code == 200
    body = second.get_json()
    assert body["summary"]["create"] == 0
    assert body["summary"]["update"] == 0
    assert body["summary"]["unchanged"] == 1
    assert _counts() == before

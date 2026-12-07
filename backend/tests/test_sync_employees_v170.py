"""Синхронизация сотрудников (релиз 1.7.0).

Проверяем исполнителя ``app.sync.appliers.employees``:

* создание записи портала из карточки источника (счётчики, изменение,
  ``source_id``, отметка о синхронизации, отдел и должность);
* обновление записи, которую в портале не правили;
* запись без изменений — счётчик ``unchanged``, без изменений в журнале;
* конфликт: запись правили в портале после синхронизации — значение
  портала сохранено, изменение помечено как конфликтом;
* ``apply_fields`` применяет значения источника, приводит дату обратно к
  типу колонки и игнорирует неизвестные ключи;
* идемпотентность: повторный запуск не создаёт дублей и изменений;
* ошибка в одной карточке не роняет остальные;
* строка без ФИО пропускается, а не считается ошибкой;
* совпавшая с источником запись отмечается синхронизированной, а правка
  в портале после этого защищена приоритетом портала.

Карточки источника синтетические: настоящие имена полей библиотеки
DocLib3 и свойства карточки в формате MetaInfo. Персональных данных
реальных людей в тестах нет. Сеть и bps-dc не используются.
"""

import datetime as dt
import json

from app.extensions import db
from app.models import Department, Employee, Position
from app.sync.appliers import employees
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED, ApplyResult, SourceSpec)
from app.sync.xml import rows_from_xml

SPEC = SourceSpec(name="employees", title="Сотрудники", entity="employee",
                  list_name="{6A0030DC-430D-4BCC-B700-426611D645D4}")


def _rows(*rows: dict) -> list[dict]:
    """Строки источника — как их отдаёт разбор ответа SharePoint."""
    parts = []
    for row in rows:
        attrs = []
        for name, value in row.items():
            text = str(value).replace("&", "&amp;")
            text = text.replace("<", "&lt;").replace(">", "&gt;")
            text = text.replace("\r\n", "&#13;&#10;")
            text = text.replace("\r", "&#13;").replace("\n", "&#10;")
            attrs.append(f"{name}='{text}'")
        parts.append("<z:row " + " ".join(attrs) + "/>")
    return rows_from_xml("".join(parts))


def _meta(*lines: str) -> str:
    """Свойства карточки в формате MetaInfo («Ключ:ТИП|значение»)."""
    return "".join(line + "\r\n" for line in lines)


# Карточка источника: библиотека DocLib3 «Сотрудники».
EMPLOYEE_ROW = {
    "ows_ID": "696",
    "ows_NameOrTitle": "Иванов Иван Иванович.jpg",
    # ОТДЕЛ
    "ows__x041f__x043e__x0434__x0440__x0430__x0437__x0434__x0435__x043b__x0435__x043d__x0438__x0435_":
        "Техническая служба",
    # Должность — ссылка на справочник
    "ows__x0414__x043e__x043b__x0436__x043d__x043e__x0441__x0442__x044c_":
        "187;#Инженер по тестированию",
    # Добавочный
    "ows__x0414__x043e__x0431__x0430__x0432__x043e__x0447__x043d__x044b__x0439_":
        "223.000000000000",
    "ows_MetaInfo": _meta(
        "vti_title:SW|Иванов Иван Иванович",
        "Электронная почта:SW|i.ivanov@example.local",
        "Контакты:SW|8-900-000-00-00",
        "Telegram:SW|@iivanov",
        "Дата рождения:SW|1990-05-17T00:00:00Z",
        "Подразделение:SW|Техническая служба",
        "Руководитель:IW|100",
    ),
}


def _record(source_id="696"):
    """Запись портала по идентификатору источника."""
    return Employee.query.filter_by(source_id=source_id).first()


def test_new_employee_created(app):
    """Новая запись портала создаётся по карточке источника."""
    with app.app_context():
        result = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        assert isinstance(result, ApplyResult)
        assert result.fetched == 1
        assert result.created == 1
        assert result.updated == 0
        assert result.conflicts == 0
        assert result.errors == 0
        assert len(result.changes) == 1

        change = result.changes[0]
        assert change.action == ACTION_CREATED
        assert change.entity == "employee"
        assert change.source_id == "696"
        assert change.entity_id is not None
        assert change.summary == "Сотрудник: Иванов Иван Иванович"

        record = _record()
        assert record.id == change.entity_id
        assert record.source_id == "696"
        assert record.full_name == "Иванов Иван Иванович"
        assert record.email == "i.ivanov@example.local"
        assert record.phone == "8-900-000-00-00"
        assert record.phone_ext == "223"        # «223.000000000000» → «223»
        assert record.telegram == "@iivanov"
        assert record.birth_date == dt.date(1990, 5, 17)
        assert record.department.name == "Техническая служба"
        assert record.position.name == "Инженер по тестированию"
        # фото, активность и руководитель источником не приходят
        assert record.photo_file is None
        assert record.is_active is True
        assert record.manager_id is None
        assert record.source_synced_at is not None
        assert record.updated_at == record.source_synced_at


def test_existing_department_is_reused(app):
    """Отдел, который уже есть в портале, не создаётся заново."""
    with app.app_context():
        before = Department.query.filter_by(name="Техническая служба").count()
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        after = Department.query.filter_by(name="Техническая служба").count()
        assert before == 1
        assert after == 1
        # должности в демо-данных нет — исполнитель её создаёт
        assert Position.query.filter_by(name="Инженер по тестированию").count() == 1


def test_employee_updated_when_portal_not_edited(app):
    """Запись, которую в портале не правили, обновляется значениями источника."""
    with app.app_context():
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        changed = dict(EMPLOYEE_ROW)
        changed["ows_MetaInfo"] = _meta(
            "vti_title:SW|Иванов Иван Иванович",
            "Электронная почта:SW|i.ivanov@example.local",
            "Контакты:SW|8-900-000-00-01",
            "Telegram:SW|@iivanov",
            "Дата рождения:SW|1990-05-17T00:00:00Z",
            "Подразделение:SW|Техническая служба",
        )
        result = employees.apply(SPEC, _rows(changed))
        db.session.commit()

        assert result.updated == 1
        assert result.created == 0
        assert result.conflicts == 0
        change = result.changes[0]
        assert change.action == ACTION_UPDATED
        assert change.source_id == "696"
        assert change.fields == {"phone": ["8-900-000-00-00",
                                           "8-900-000-00-01"]}
        assert _record().phone == "8-900-000-00-01"


def test_employee_unchanged(app):
    """Запись без расхождений — счётчик unchanged, без изменений в журнале."""
    with app.app_context():
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        result = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        assert result.unchanged == 1
        assert result.updated == 0
        assert result.created == 0
        assert result.changes == []


def test_employee_conflict_keeps_portal_value(app):
    """Правка в портале после синхронизации — конфликт, значение портала цело."""
    with app.app_context():
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        record = _record()
        record.email = "i.ivanov@portal.local"
        db.session.commit()

        changed = dict(EMPLOYEE_ROW)
        changed["ows_MetaInfo"] = _meta(
            "vti_title:SW|Иванов Иван Иванович",
            "Электронная почта:SW|i.ivanov@example.local",
            "Контакты:SW|8-900-000-00-00",
            "Telegram:SW|@iivanov",
            "Дата рождения:SW|1990-05-17T00:00:00Z",
            "Подразделение:SW|Техническая служба",
        )
        result = employees.apply(SPEC, _rows(changed))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        assert len(result.changes) == 1
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.entity == "employee"
        assert change.source_id == "696"
        assert change.entity_id == record.id
        assert change.fields == {"email": ["i.ivanov@portal.local",
                                           "i.ivanov@example.local"]}
        assert _record().email == "i.ivanov@portal.local"


def test_apply_fields_writes_source_values(app):
    """apply_fields применяет значения источника и не трогает лишнего."""
    with app.app_context():
        record = Employee(source_id="696", full_name="Иванов Иван Иванович",
                          email="старая@почта", phone="8-900-000-00-00",
                          telegram="@iivanov", birth_date=dt.date(1990, 5, 17))
        db.session.add(record)
        db.session.commit()
        synced = record.source_synced_at

        employees.apply_fields(record, {
            "email": ["старая@почта", "i.ivanov@example.local"],
            # дата в журнале хранится ISO-строкой — приводим её обратно
            "birth_date": ["1990-05-17", "1991-06-18"],
            "photo_file": ["photo.jpg", "other.jpg"],   # источник фото не присылает
            "employee_id": ["x", "y"],                   # неизвестная колонка
            "id": [record.id, 999],                     # служебная колонка
            "source_id": ["696", "999"],                # ключ идемпотентности
            "source_synced_at": [synced, None],         # отметка синхронизации
            "updated_at": [None, None],                 # отметка правки
        })

        assert record.email == "i.ivanov@example.local"
        assert record.birth_date == dt.date(1991, 6, 18)
        assert record.id != 999
        assert record.source_id == "696"
        assert record.source_synced_at == synced
        assert not hasattr(record, "employee_id")


def test_apply_is_idempotent(app):
    """Повторный запуск на тех же карточках не создаёт дублей и изменений."""
    with app.app_context():
        before = Employee.query.count()
        first = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()
        second = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        assert first.created == 1
        assert second.created == 0
        assert second.updated == 0
        assert second.unchanged == 1
        assert second.changes == []
        assert Employee.query.filter_by(source_id="696").count() == 1
        assert Employee.query.count() == before + 1


def test_row_without_name_is_skipped_not_error(app):
    """Строка без ФИО — не карточка сотрудника: она пропускается, а не даёт ошибку.

    В списке DocLib3 встречаются документы, у которых в MetaInfo нет ФИО. Если
    считать их ошибкой, каждый запуск синхронизации сотрудников был бы
    «частичным» из-за одной посторонней записи, и журнал засорялся бы одной и
    той же ошибкой.
    """
    with app.app_context():
        broken = dict(EMPLOYEE_ROW)
        broken["ows_ID"] = "999"
        broken["ows_MetaInfo"] = _meta("Контакты:SW|8-900-000-00-00")  # без ФИО
        result = employees.apply(SPEC, _rows(broken, EMPLOYEE_ROW))
        db.session.commit()

        assert result.errors == 0
        assert result.created == 1
        assert len(result.changes) == 2

        skipped = next(c for c in result.changes if c.action == ACTION_SKIPPED)
        assert skipped.source_id == "999"
        assert skipped.entity == "employee"
        assert "ФИО" in skipped.summary

        created = next(c for c in result.changes if c.action == ACTION_CREATED)
        assert created.source_id == "696"
        assert _record("696") is not None
        assert _record("999") is None


def test_bad_birth_date_is_row_error(app):
    """Неразбираемая дата рождения — ошибка карточки, а не тихий пропуск."""
    with app.app_context():
        broken = dict(EMPLOYEE_ROW)
        broken["ows_ID"] = "999"
        broken["ows_MetaInfo"] = _meta(
            "vti_title:SW|Петров Пётр Петрович",
            "Дата рождения:SW|не дата",
        )
        result = employees.apply(SPEC, _rows(broken, EMPLOYEE_ROW))
        db.session.commit()

        assert result.errors == 1
        assert result.created == 1
        error = next(c for c in result.changes if c.action == ACTION_ERROR)
        assert "дату рождения" in error.summary


def test_meta_prefix_is_stripped(app):
    """Ключ свойства с префиксом-ссылкой («748;#Telegram:SW») читается."""
    with app.app_context():
        row = dict(EMPLOYEE_ROW)
        row["ows_ID"] = "697"
        row["ows_MetaInfo"] = _meta(
            "vti_title:SW|Петров Пётр Петрович",
            "748;#Telegram:SW|@ppetrov",
            "Контакты:SW|8-900-000-00-02",
        )
        result = employees.apply(SPEC, _rows(row))
        db.session.commit()

        assert result.created == 1
        record = _record("697")
        assert record.telegram == "@ppetrov"
        # ФИО нормализуется по правилам портала: «ё» → «е»
        assert record.full_name == "Петров Петр Петрович"


def test_portal_only_columns_not_touched(app):
    """Фото, активность и руководитель синхронизация не трогает."""
    with app.app_context():
        record = Employee(source_id="696", full_name="Старое имя",
                          photo_file="photo.jpg", is_active=False)
        db.session.add(record)
        db.session.commit()

        result = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        # запись обновилась (ФИО и почта отличаются), но портальные поля целы
        assert result.updated == 1
        record = _record("696")
        assert record.photo_file == "photo.jpg"
        assert record.is_active is False
        assert record.manager_id is None


def test_conflict_fields_are_json_serializable(app):
    """Значения конфликта пригодны для JSON-журнала (даты — ISO-строкой)."""
    with app.app_context():
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        record = _record()
        record.telegram = "@portal"
        db.session.commit()

        changed = dict(EMPLOYEE_ROW)
        changed["ows_MetaInfo"] = _meta(
            "vti_title:SW|Иванов Иван Иванович",
            "Электронная почта:SW|i.ivanov@example.local",
            "Контакты:SW|8-900-000-00-00",
            "Telegram:SW|@iivanov",
            "Дата рождения:SW|1991-06-18T00:00:00Z",
            "Подразделение:SW|Техническая служба",
        )
        result = employees.apply(SPEC, _rows(changed))
        db.session.commit()

        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {
            "telegram": ["@portal", "@iivanov"],
            "birth_date": ["1990-05-17", "1991-06-18"],
        }
        json.dumps(change.fields)  # не должно бросать


def test_unchanged_record_gets_sync_mark_without_touching_updated_at(app):
    """Запись, совпавшая с источником, отмечается синхронизированной.

    ``updated_at`` при этом не сдвигается: содержимое не менялось.
    """
    with app.app_context():
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        updated_at = _record().updated_at
        source_synced_at = _record().source_synced_at
        assert source_synced_at is not None

        result = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        assert result.unchanged == 1
        record = _record()
        assert record.source_synced_at is not None
        assert record.source_synced_at >= source_synced_at
        assert record.updated_at == updated_at


def test_portal_edit_after_unchanged_sync_becomes_conflict(app):
    """Правка в портале после совпавшего запуска защищена приоритетом портала."""
    with app.app_context():
        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        record = _record()
        record.phone = "8-900-111-11-11"
        db.session.commit()

        result = employees.apply(SPEC, _rows(EMPLOYEE_ROW))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"phone": ["8-900-111-11-11",
                                           "8-900-000-00-00"]}
        assert _record().phone == "8-900-111-11-11"

"""Живая синхронизация: исполнитель реестра обязанностей (релиз 1.7.0).

Проверяем:
  * создание записи портала из строки источника и совпадение полей;
  * повторный запуск на тех же строках — запись не меняется;
  * изменение в источнике — обновление записи и отметка синхронизации;
  * правка в портале после синхронизации — конфликт, запись не тронута;
  * запись значений источника в запись портала (apply_fields);
  * строка без идентификатора — пропуск, битая строка — ошибка, остальные
    строки обрабатываются.

Сеть не используется: строки источника собираются вручную и разбираются
штатным модулем ``app.sync.xml``.
"""

import datetime as dt

from app.extensions import db
from app.models import Duty
from app.sync.appliers import duties
from app.sync.sources import source_by_name
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED)
from app.sync.xml import rows_from_xml

DUTIES = source_by_name("duties")

# Внутренние имена полей источника (список обязанностей).
F_TITLE = "ows_LinkTitle"                                # функция
F_DEPT = "ows__x041e__x0422__x0414__x0415__x04"          # ОТДЕЛ
F_RESP = "ows__x041e__x0442__x0432__x0435__x04"           # ответственный
F_STATUS = "ows__x0421__x0442__x0430__x0442__x04"         # статус
F_VERSION = "ows__x0412__x0435__x0440__x0441__x04"        # версия
F_DESC = "ows__x041e__x043f__x0438__x0441__x04"           # описание


def _row(source_id="11", **fields) -> str:
    """Строка источника в том виде, в каком её отдаёт SharePoint."""
    attributes = " ".join(
        f"{name if name.startswith('ows_') else 'ows_' + name}='{value}'"
        for name, value in fields.items())
    return f"<z:row ows_ID='{source_id}' {attributes} />"


def _rows(*raw: str) -> list[dict]:
    """Строки источника, разобранные штатным модулем синхронизации."""
    xml = "<?xml version=\"1.0\"?><root>" + "".join(raw) + "</root>"
    return rows_from_xml(xml)


def _duty(source_id="11", title="Разработка кадровых процедур",
          department="13;#Служба персонала", responsible="110;#Специалист по кадрам",
          status="НЕ ДЕЙСТВУЕТ | НА УТВЕРЖДЕНИИ", version="G2",
          description="Разработка и внедрение кадровых процедур"):
    """Строка обязанности."""
    return _row(source_id,
                LinkTitle=title,
                **{F_DEPT: department, F_RESP: responsible, F_STATUS: status,
                   F_VERSION: version, F_DESC: description})


def test_создание_записи_из_строки_источника(app):
    """Обязанность источника попадает в портал со всеми полями."""
    rows = _rows(_duty())
    with app.app_context():
        result = duties.apply(DUTIES, rows)
        db.session.commit()

        assert result.fetched == 1
        assert result.created == 1
        assert result.changes[0].action == ACTION_CREATED
        assert result.changes[0].entity == "duty"
        assert result.changes[0].entity_id is not None
        assert result.changes[0].summary == (
            "Разработка кадровых процедур — Служба персонала")

        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.source_id == "11"
        assert duty.title == "Разработка кадровых процедур"
        assert duty.department_name == "Служба персонала"
        assert duty.responsible_position == "Специалист по кадрам"
        assert duty.status == "НЕ ДЕЙСТВУЕТ"
        assert duty.version == "G2"
        assert duty.description == "Разработка и внедрение кадровых процедур"
        assert duty.source_synced_at is not None
        assert duty.updated_at == duty.source_synced_at


def test_отдел_восстанавливается_по_идентификатору(app):
    """Элемент отдела удалён из справочника — отдел известен по номеру."""
    rows = _rows(_duty(department="6;#"))
    with app.app_context():
        duties.apply(DUTIES, rows)
        db.session.commit()

        assert Duty.query.filter_by(source_id="11").one().department_name == "Финансовая служба"


def test_повторный_запуск_не_меняет_запись(app):
    """Те же строки источника — содержимое записи портала не трогаем."""
    rows = _rows(_duty())
    with app.app_context():
        duties.apply(DUTIES, rows)
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()
        updated_before = duty.updated_at
        synced_before = duty.source_synced_at

        result = duties.apply(DUTIES, rows)
        db.session.commit()

        assert result.unchanged == 1
        assert result.created == 0
        assert result.updated == 0
        assert result.conflicts == 0
        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.updated_at == updated_before, "updated_at не сдвигается"
        assert duty.title == "Разработка кадровых процедур"
        assert duty.source_synced_at >= synced_before, "отметка синхронизации обновлена"


def test_совпавшая_запись_получает_отметку_синхронизации(app):
    """Совпавшая с источником запись тоже синхронизирована.

    Иначе правка в портале осталась бы незащищённой: источник молча
    перезаписал бы её на следующем запуске.
    """
    rows = _rows(_duty())
    with app.app_context():
        duties.apply(DUTIES, rows)
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()
        updated_before = duty.updated_at

        result = duties.apply(DUTIES, rows)
        db.session.commit()

        assert result.unchanged == 1
        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.source_synced_at is not None
        assert duty.updated_at == updated_before, "updated_at не сдвигается"

        # Правка в портале после синхронизации — источник её не перезаписывает.
        duty.title = "Правка в портале"
        db.session.commit()

        result = duties.apply(DUTIES, rows)
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        assert result.changes[0].action == ACTION_CONFLICT
        assert result.changes[0].fields == {
            "title": ["Правка в портале", "Разработка кадровых процедур"]}
        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.title == "Правка в портале", "запись портала не изменена"


def test_изменение_в_источнике_обновляет_запись(app):
    """Изменилась обязанность в источнике — запись портала обновлена."""
    with app.app_context():
        duties.apply(DUTIES, _rows(_duty()))
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()
        synced = duty.source_synced_at

        result = duties.apply(DUTIES, _rows(_duty(version="G3")))
        db.session.commit()

        assert result.updated == 1
        assert result.unchanged == 0
        change = result.changes[0]
        assert change.action == ACTION_UPDATED
        assert change.fields == {"version": ["G2", "G3"]}
        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.version == "G3"
        assert duty.source_synced_at >= synced


def test_правка_в_портале_даёт_конфликт(app):
    """Запись правили в портале — источник её не перезаписывает."""
    with app.app_context():
        duties.apply(DUTIES, _rows(_duty()))
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()
        duty.title = "Правка в портале"
        # Правка человека позже последней синхронизации.
        duty.updated_at = dt.datetime.utcnow() + dt.timedelta(minutes=5)
        db.session.commit()

        result = duties.apply(DUTIES, _rows(_duty(title="Новое название")))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"title": ["Правка в портале", "Новое название"]}
        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.title == "Правка в портале", "запись портала не изменена"


def test_apply_fields_применяет_значения_источника(app):
    """Запись значений источника — по паре «портал, источник»."""
    with app.app_context():
        duties.apply(DUTIES, _rows(_duty()))
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()

        duties.apply_fields(duty, {
            "title": ["старое", "новое"],
            "status": ["ДЕЙСТВУЕТ", "НЕ ДЕЙСТВУЕТ"],
        })
        db.session.commit()

        duty = Duty.query.filter_by(source_id="11").one()
        assert duty.title == "новое"
        assert duty.status == "НЕ ДЕЙСТВУЕТ"


def test_apply_fields_принимает_значения_без_пары(app):
    """Разрешение конфликта передаёт значения без пары «портал, источник»."""
    with app.app_context():
        duties.apply(DUTIES, _rows(_duty()))
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()

        duties.apply_fields(duty, {"title": "из источника"})
        db.session.commit()

        assert Duty.query.filter_by(source_id="11").one().title == "из источника"


def test_строка_без_идентификатора_пропускается(app):
    """Строка без идентификатора элемента — пропуск, не ошибка."""
    with app.app_context():
        result = duties.apply(DUTIES, [{"LinkTitle": "Обязанность"}])
        assert result.fetched == 1
        assert result.changes[0].action == ACTION_SKIPPED
        assert Duty.query.filter(Duty.source_id.isnot(None)).count() == 0


def test_строка_без_названия_пропускается(app):
    """Без названия обязанность не создать — строка пропускается."""
    with app.app_context():
        result = duties.apply(DUTIES, _rows(_duty(title="")))
        assert result.changes[0].action == ACTION_SKIPPED
        assert Duty.query.filter(Duty.source_id.isnot(None)).count() == 0


def test_битая_строка_даёт_ошибку_и_остальные_строки_обрабатываются(app):
    """Неразбираемое значение — ошибка этой строки, остальные применяются."""
    # значение поля пришло не строкой — разобрать такую строку нельзя
    broken = {"_id": "21", "LinkTitle": "Битая обязанность", "Стат": 42}
    rows = [broken, *_rows(_duty(source_id="22"))]
    with app.app_context():
        result = duties.apply(DUTIES, rows)
        db.session.commit()

        assert result.fetched == 2
        assert result.errors == 1
        assert result.created == 1
        assert result.changes[0].action == ACTION_ERROR
        assert Duty.query.filter_by(source_id="22").count() == 1
        assert Duty.query.filter_by(source_id="22").one().title == (
            "Разработка кадровых процедур")


def test_строка_с_расшифрованными_именами_разбирается(app):
    """Поле ищется и по расшифрованному имени, если нет сырого."""
    row = {"_id": "33", "LinkTitle": "Разработка кадровых процедур",
           "ОТДЕ": "13;#Служба персонала", "Отве": "110;#Специалист по кадрам",
           "Стат": "ДЕЙСТВУЕТ", "Верс": "G1", "Опис": "Текст обязанности"}
    with app.app_context():
        result = duties.apply(DUTIES, [row])
        db.session.commit()

        assert result.created == 1
        duty = Duty.query.filter_by(source_id="33").one()
        assert duty.source_id == "33"
        assert duty.title == "Разработка кадровых процедур"
        assert duty.department_name == "Служба персонала"
        assert duty.responsible_position == "Специалист по кадрам"
        assert duty.status == "ДЕЙСТВУЕТ"
        assert duty.version == "G1"
        assert duty.description == "Текст обязанности"

"""Живая синхронизация: исполнитель корреспонденции (релиз 1.7.0).

Проверяем:
  * создание записи портала из строки источника и совпадение полей;
  * повторный запуск на тех же строках — запись не меняется;
  * изменение в источнике — обновление записи и отметка синхронизации;
  * правка в портале после синхронизации — конфликт, запись не тронута;
  * запись значений источника в запись портала (apply_fields);
  * строка без идентификатора — пропуск, битая дата — ошибка, остальные
    строки обрабатываются;
  * одинаковый идентификатор в разных направлениях — разные записи.

Сеть не используется: строки источника собираются вручную и разбираются
штатным модулем ``app.sync.xml``.
"""

import datetime as dt
import json

from app.extensions import db
from app.models import CorrespondenceRecord
from app.sync.appliers import correspondence
from app.sync.sources import source_by_name
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED)
from app.sync.xml import rows_from_xml

INCOMING = source_by_name("correspondence.incoming")
OUTGOING = source_by_name("correspondence.outgoing")

# Внутренние имена полей источника (список входящей корреспонденции).
F_REG = "ows__x0420__x0435__x0433__x002e__x21"       # Рег. №
F_REG_DATE = "ows__x0414__x0430__x0442__x0430__x001"  # дата регистрации
F_DOC_DATE = "ows__x0414__x0430__x0442__x0430__x000"  # дата документа
F_DOC_NUMBER = "ows__x0418__x0441__x0445__x043e__x04"  # исх. № письма
F_PERSON = "ows__x041d__x0430__x0438__x043c__x04"      # наименование (автор)
F_SUBJECT = "ows__x0421__x043e__x0434__x0435__x04"    # содержание
F_METHOD = "ows__x0421__x043f__x043e__x0441__x04"     # способ получения
F_RESP = "ows__x041e__x0442__x0432__x0435__x04"       # ответственный
F_EXEC = "ows__x0418__x0441__x043f__x043e__x04"        # исполнитель
F_PHONE = "ows__x041d__x043e__x043c__x0435__x040"      # номер телефона

# Внутренние имена полей исходящей корреспонденции (список отправки).
O_REG_DATE = "ows__x0414__x0430__x0442__x0430__x00"    # дата регистрации
O_PERSON = "ows__x041f__x043e__x043b__x0443__x04"      # получатель
O_SUBJECT = "ows__x0422__x0435__x043c__x0430__x00"     # тема


def _row(source_id="101", **fields) -> str:
    """Строка источника в том виде, в каком её отдаёт SharePoint."""
    attributes = " ".join(
        f"{name if name.startswith('ows_') else 'ows_' + name}='{value}'"
        for name, value in fields.items())
    return f"<z:row ows_ID='{source_id}' {attributes} />"


def _rows(*raw: str) -> list[dict]:
    """Строки источника, разобранные штатным модулем синхронизации."""
    xml = "<?xml version=\"1.0\"?><root>" + "".join(raw) + "</root>"
    return rows_from_xml(xml)


def _incoming(source_id="101", reg_number="414.000000000000",
              correspondent="ООО «Ромашка»", subject="О договоре",
              reg_date="2026-12-04 00:00:00", doc_date="2026-12-03 00:00:00"):
    """Строка входящего письма."""
    return _row(
        source_id,
        LinkTitle=correspondent,
        **{F_REG: reg_number, F_REG_DATE: reg_date, F_DOC_DATE: doc_date,
           F_DOC_NUMBER: "ИСХ-12/26", F_PERSON: "Автор письма",
           F_SUBJECT: subject, F_METHOD: "электронно",
           F_RESP: "110;#Специалист по кадрам",
           F_EXEC: "111;#Специалист по кадрам", F_PHONE: "+7 000 000-00-00"})


def _outgoing(source_id="101", reg_number="381.000000000000",
              correspondent="ООО «Ромашка»", subject="О договоре",
              reg_date="2026-12-07 00:00:00"):
    """Строка исходящего письма."""
    return _row(
        source_id,
        Title=correspondent,
        LinkTitle=correspondent,
        **{F_REG: reg_number, O_REG_DATE: reg_date, O_PERSON: "110;#Получатель",
           O_SUBJECT: subject, F_METHOD: "почта", F_EXEC: "111;#Специалист"})


def test_создание_записи_из_строки_источника(app):
    """Письмо источника попадает в портал со всеми полями."""
    rows = _rows(_incoming())
    with app.app_context():
        result = correspondence.apply(INCOMING, rows)
        db.session.commit()

        assert result.fetched == 1
        assert result.created == 1
        assert result.changes[0].action == ACTION_CREATED
        assert result.changes[0].entity == "correspondence"
        assert result.changes[0].entity_id is not None

        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.direction == "incoming"
        assert record.source_id == "101"
        assert record.reg_number == "414", "числовой рег. номер приводится к целому"
        assert record.reg_date == dt.date(2026, 12, 4)
        assert record.correspondent == "ООО «Ромашка»"
        assert record.counterparty_person == "Автор письма"
        assert record.subject == "О договоре"
        assert record.doc_number == "ИСХ-12/26"
        assert record.doc_date == dt.date(2026, 12, 3)
        assert record.delivery_method == "электронно"
        assert record.responsible == "Специалист по кадрам"
        assert record.executor == "Специалист по кадрам"
        assert record.phone == "+7 000 000-00-00"
        assert record.source_synced_at is not None
        assert record.updated_at == record.source_synced_at


def test_повторный_запуск_не_меняет_запись(app):
    """Те же строки источника — содержимое записи портала не трогаем."""
    rows = _rows(_incoming())
    with app.app_context():
        correspondence.apply(INCOMING, rows)
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        updated_before = record.updated_at
        synced_before = record.source_synced_at

        result = correspondence.apply(INCOMING, rows)
        db.session.commit()

        assert result.unchanged == 1
        assert result.created == 0
        assert result.updated == 0
        assert result.conflicts == 0
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.updated_at == updated_before, "updated_at не сдвигается"
        assert record.subject == "О договоре"
        assert record.source_synced_at >= synced_before, "отметка синхронизации обновлена"


def test_совпавшая_запись_получает_отметку_синхронизации(app):
    """Совпавшая с источником запись тоже синхронизирована.

    Иначе правка в портале осталась бы незащищённой: источник молча
    перезаписал бы её на следующем запуске.
    """
    rows = _rows(_incoming())
    with app.app_context():
        correspondence.apply(INCOMING, rows)
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        updated_before = record.updated_at

        result = correspondence.apply(INCOMING, rows)
        db.session.commit()

        assert result.unchanged == 1
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.source_synced_at is not None
        assert record.updated_at == updated_before, "updated_at не сдвигается"

        # Правка в портале после синхронизации — источник её не перезаписывает.
        record.subject = "Правка в портале"
        db.session.commit()

        result = correspondence.apply(INCOMING, rows)
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        assert result.changes[0].action == ACTION_CONFLICT
        assert result.changes[0].fields == {
            "subject": ["Правка в портале", "О договоре"]}
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.subject == "Правка в портале", "запись портала не изменена"


def test_изменение_в_источнике_обновляет_запись(app):
    """Изменилось письмо в источнике — запись портала обновлена."""
    with app.app_context():
        correspondence.apply(INCOMING, _rows(_incoming()))
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        synced = record.source_synced_at

        result = correspondence.apply(
            INCOMING, _rows(_incoming(subject="О новом договоре")))
        db.session.commit()

        assert result.updated == 1
        assert result.unchanged == 0
        change = result.changes[0]
        assert change.action == ACTION_UPDATED
        assert change.fields == {"subject": ["О договоре", "О новом договоре"]}
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.subject == "О новом договоре"
        assert record.source_synced_at is not None
        assert record.source_synced_at >= synced


def test_правка_в_портале_даёт_конфликт(app):
    """Запись правили в портале — источник её не перезаписывает."""
    with app.app_context():
        correspondence.apply(INCOMING, _rows(_incoming()))
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        record.subject = "Правка в портале"
        # Правка человека позже последней синхронизации.
        record.updated_at = dt.datetime.utcnow() + dt.timedelta(minutes=5)
        db.session.commit()

        result = correspondence.apply(
            INCOMING, _rows(_incoming(subject="О новом договоре")))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"subject": ["Правка в портале", "О новом договоре"]}
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.subject == "Правка в портале", "запись портала не изменена"


def test_конфликт_по_дате_сериализуется_в_json(app):
    """Даты в полях конфликта — ISO-строки: журнал хранит их в JSON.

    Иначе запись конфликта в журнал упала бы, и разбирать такой конфликт
    было бы нечем.
    """
    with app.app_context():
        correspondence.apply(INCOMING, _rows(_incoming()))
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        # Правка даты в портале.
        record.reg_date = dt.date(2026, 1, 15)
        db.session.commit()

        # В источнике дата другая — ждём конфликт.
        result = correspondence.apply(
            INCOMING, _rows(_incoming(reg_date="2026-02-02 00:00:00")))
        db.session.commit()

        assert result.conflicts == 1
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"reg_date": ["2026-01-15", "2026-02-02"]}
        assert json.dumps(change.fields), "поля конфликта должны быть JSON"

        # Разрешение конфликта в пользу источника возвращает дату в модель.
        correspondence.apply_fields(record, change.fields)
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert isinstance(record.reg_date, dt.date), "в базу ушла строка, а не дата"
        assert record.reg_date == dt.date(2026, 2, 2)


def test_apply_fields_применяет_значения_источника(app):
    """Запись значений источника — по паре «портал, источник»."""
    with app.app_context():
        correspondence.apply(INCOMING, _rows(_incoming()))
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()

        correspondence.apply_fields(record, {
            "subject": ["старое", "новое"],
            "reg_number": ["1", "2"],
        })
        db.session.commit()

        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.subject == "новое"
        assert record.reg_number == "2"


def test_apply_fields_принимает_значения_без_пары(app):
    """Разрешение конфликта передаёт значения без пары «портал, источник»."""
    with app.app_context():
        correspondence.apply(INCOMING, _rows(_incoming()))
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()

        correspondence.apply_fields(record, {"subject": "из источника"})
        db.session.commit()

        assert CorrespondenceRecord.query.filter_by(source_id="101").one().subject == "из источника"


def test_строка_без_идентификатора_пропускается(app):
    """Строка без идентификатора элемента — пропуск, не ошибка."""
    with app.app_context():
        result = correspondence.apply(INCOMING, [{"Рег.": "414",
                                                  "LinkTitle": "ООО «Ромашка»"}])
        assert result.fetched == 1
        assert result.changes[0].action == ACTION_SKIPPED
        assert CorrespondenceRecord.query.filter(
            CorrespondenceRecord.source_id.isnot(None)).count() == 0


def test_битая_дата_даёт_ошибку_и_остальные_строки_обрабатываются(app):
    """Неразбираемая дата — ошибка этой строки, остальные применяются."""
    rows = _rows(_incoming(source_id="101", reg_date="не дата"),
                 _incoming(source_id="102"))
    with app.app_context():
        result = correspondence.apply(INCOMING, rows)
        db.session.commit()

        assert result.fetched == 2
        assert result.errors == 1
        assert result.created == 1
        assert result.changes[0].action == ACTION_ERROR
        assert CorrespondenceRecord.query.filter_by(source_id="102").count() == 1
        assert CorrespondenceRecord.query.filter_by(source_id="102").one(
        ).reg_number == "414"


def test_одинаковый_идентификатор_в_разных_направлениях_даёт_разные_записи(app):
    """Ключ записи — направление и идентификатор источника."""
    with app.app_context():
        correspondence.apply(INCOMING, _rows(_incoming(source_id="101")))
        correspondence.apply(OUTGOING, _rows(_outgoing(source_id="101")))
        db.session.commit()

        assert CorrespondenceRecord.query.filter(
            CorrespondenceRecord.source_id.isnot(None)).count() == 2
        incoming = CorrespondenceRecord.query.filter_by(
            direction="incoming", source_id="101").one()
        outgoing = CorrespondenceRecord.query.filter_by(
            direction="outgoing", source_id="101").one()
        assert incoming.id != outgoing.id
        assert incoming.reg_number == "414"
        assert outgoing.reg_number == "381"
        assert incoming.subject == "О договоре"
        assert outgoing.subject == "О договоре"


def test_исходящая_не_трогает_поля_которых_нет_в_источнике(app):
    """В исходящей нет рег. номера документа, ответственного и телефона."""
    with app.app_context():
        correspondence.apply(OUTGOING, _rows(_outgoing()))
        db.session.commit()
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        record.doc_number = "Заполнено в портале"
        record.responsible = "Кто-то в портале"
        record.phone = "+7 000 000-00-00"
        db.session.commit()

        result = correspondence.apply(OUTGOING, _rows(_outgoing()))
        db.session.commit()

        assert result.unchanged == 1
        record = CorrespondenceRecord.query.filter_by(source_id="101").one()
        assert record.doc_number == "Заполнено в портале"
        assert record.responsible == "Кто-то в портале"
        assert record.phone == "+7 000 000-00-00"


def test_строка_с_расшифрованными_именами_разбирается(app):
    """Поле ищется и по расшифрованному имени, если нет сырого."""
    row = {"_id": "55", "Рег.": "77", "Дата": "2026-03-01 00:00:00",
           "LinkTitle": "ООО «Ромашка»", "Соде": "Тема письма"}
    with app.app_context():
        result = correspondence.apply(INCOMING, [row])
        db.session.commit()

        assert result.created == 1
        record = CorrespondenceRecord.query.filter_by(source_id="55").one()
        assert record.source_id == "55"
        assert record.reg_number == "77"
        assert record.reg_date == dt.date(2026, 3, 1)
        assert record.subject == "Тема письма"

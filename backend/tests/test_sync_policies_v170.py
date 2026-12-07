"""Синхронизация свода положений внутренней политики (релиз 1.7.0).

Проверяем исполнителя ``app.sync.appliers.policies``:

* создание записи портала из строки источника (счётчики, изменение,
  ``source_id`` и отметка о синхронизации);
* обновление записи, которую в портале не правили;
* запись без изменений — счётчик ``unchanged``, без изменений в журнале;
* конфликт: запись правили в портале после синхронизации — значение
  портала сохранено, изменение помечено как конфликт с полями
  {поле: [значение в портале, значение в источнике]};
* ``apply_fields`` применяет значения источника и игнорирует неизвестные
  ключи и служебные колонки;
* идемпотентность: повторный запуск на тех же строках не создаёт дублей
  и не плодит изменения;
* ошибка в одной строке не роняет остальные.

Строки источника синтетические: настоящие имена полей старого портала
(обрезанные до 32 символов внутреннего имени) и правдоподобные значения.
Сеть и bps-dc в тестах не используются.
"""

import datetime as dt

from app.extensions import db
from app.models import PolicyDocument
from app.sync.appliers import policies
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_UPDATED, ApplyResult)
from app.sync.xml import rows_from_xml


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


# Строка источника: «Положение о закупках» (список List17).
POLICY_ROW = {
    "ows_ID": "173",
    "ows_Title": "Положение о закупках",
    "ows_LinkTitle": "Положение о закупках",
    "ows__x041d__x043e__x043c__x0435__x04": "173.000000000000",   # Номер
    "ows__x0422__x0418__x041f__x0020__x04": "Положение",          # ТИП ДП
    "ows__x0414__x041e__x041a__x0423__x04": "3;#Общие правила работы",  # ДОКУМЕНТ
    "ows__x041e__x043f__x0438__x0441__x04": "<div>Регламент закупок.</div>",  # Описание
    "ows__x0421__x0422__x0410__x0422__x04": "ДЕЙСТВУЕТ | УТВЕРЖДЕН",  # СТАТУС
    "ows__x041e__x0442__x0432__x0435__x04": "Ответственный закупок",  # Ответственный
}


def _spec():
    """Описание источника «Свод положений внутренней политики»."""
    from app.sync.types import SourceSpec
    return SourceSpec(name="policies",
                      title="Свод положений внутренней политики",
                      entity="policy",
                      list_name="{0F7F8A80-844A-4959-B1C9-9CD378CAD7F3}")


def _record(source_id="173"):
    """Запись портала по идентификатору источника."""
    return PolicyDocument.query.filter_by(source_id=source_id).first()


def test_new_policy_created(app):
    """Новая запись портала создаётся по строке источника."""
    with app.app_context():
        result = policies.apply(_spec(), _rows(POLICY_ROW))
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
        assert change.entity == "policy"
        assert change.source_id == "173"
        assert change.entity_id is not None
        assert change.summary == "Положение: Положение о закупках"

        record = _record()
        assert record.id == change.entity_id
        assert record.source_id == "173"
        assert record.title == "Положение о закупках"
        assert record.number == "173"                 # «173.000000000000» → «173»
        assert record.doc_type == "Положение"
        assert record.section == "Общие правила работы"
        assert record.description == "Регламент закупок."
        assert record.action_status == "ДЕЙСТВУЕТ"
        assert record.approval_status == "УТВЕРЖДЕН"
        assert record.responsible == "Ответственный закупок"
        # отметка о синхронизации выставлена: следующий запуск не увидит
        # ложного конфликта
        assert record.source_synced_at is not None
        assert record.updated_at == record.source_synced_at


def test_policy_updated_when_portal_not_edited(app):
    """Запись, которую в портале не правили, обновляется значениями источника."""
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        changed = dict(POLICY_ROW)
        changed["ows__x041e__x0442__x0432__x0435__x04"] = "Новый ответственный"
        result = policies.apply(_spec(), _rows(changed))
        db.session.commit()

        assert result.updated == 1
        assert result.created == 0
        assert result.conflicts == 0
        change = result.changes[0]
        assert change.action == ACTION_UPDATED
        assert change.source_id == "173"
        assert change.fields == {"responsible": ["Ответственный закупок",
                                                 "Новый ответственный"]}
        assert _record().responsible == "Новый ответственный"


def test_policy_unchanged(app):
    """Запись без расхождений — счётчик unchanged, без изменений в журнале."""
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        result = policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        assert result.unchanged == 1
        assert result.updated == 0
        assert result.created == 0
        assert result.changes == []


def test_policy_conflict_keeps_portal_value(app):
    """Правка в портале после синхронизации — конфликт, значение портала цело."""
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        record = _record()
        record.responsible = "Правка в портале"
        db.session.commit()

        changed = dict(POLICY_ROW)
        changed["ows__x041e__x0442__x0432__x0435__x04"] = "Ответственный источника"
        result = policies.apply(_spec(), _rows(changed))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        assert len(result.changes) == 1
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.entity == "policy"
        assert change.source_id == "173"
        assert change.entity_id == record.id
        assert change.fields == {"responsible": ["Правка в портале",
                                                 "Ответственный источника"]}
        # значение портала не перезаписано
        assert _record().responsible == "Правка в портале"


def test_apply_fields_writes_source_values(app):
    """apply_fields применяет значения источника и не трогает лишнего."""
    with app.app_context():
        record = PolicyDocument(source_id="173", title="Положение о закупках",
                                doc_type="Положение",
                                responsible="Старый ответственный", number="1")
        db.session.add(record)
        db.session.commit()
        synced = record.source_synced_at

        policies.apply_fields(record, {
            "responsible": ["Старый ответственный", "Ответственный источника"],
            "number": ["1", "2"],
            "document_id": ["x", "y"],          # неизвестная колонка — игнорируется
            "id": [record.id, 999],             # служебная колонка — не трогается
            "source_id": ["173", "999"],        # ключ идемпотентности — не трогается
            "source_synced_at": [synced, None], # отметка синхронизации — не трогается
        })

        assert record.responsible == "Ответственный источника"
        assert record.number == "2"
        assert record.id != 999
        assert record.source_id == "173"
        assert record.source_synced_at == synced
        assert not hasattr(record, "document_id")


def test_apply_is_idempotent(app):
    """Повторный запуск на тех же строках не создаёт дублей и изменений."""
    with app.app_context():
        before = PolicyDocument.query.count()
        first = policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()
        second = policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        assert first.created == 1
        assert second.created == 0
        assert second.updated == 0
        assert second.unchanged == 1
        assert second.changes == []
        assert PolicyDocument.query.filter_by(source_id="173").count() == 1
        assert PolicyDocument.query.count() == before + 1


def test_error_in_one_row_does_not_stop_others(app):
    """Ошибка разбора одной строки не роняет остальные строки запуска."""
    with app.app_context():
        broken = {"ows_ID": "999", "ows_Title": ""}   # положение без названия
        result = policies.apply(_spec(), _rows(broken, POLICY_ROW))
        db.session.commit()

        assert result.errors == 1
        assert result.created == 1
        assert len(result.changes) == 2

        error = next(c for c in result.changes if c.action == ACTION_ERROR)
        assert error.source_id == "999"
        assert error.entity == "policy"
        assert "названия" in error.summary

        created = next(c for c in result.changes if c.action == ACTION_CREATED)
        assert created.source_id == "173"
        assert _record("173") is not None
        assert _record("999") is None


def test_row_without_id_is_skipped(app):
    """Строка без идентификатора источника пропускается, запуск продолжается."""
    with app.app_context():
        result = policies.apply(_spec(), _rows({"ows_Title": "Без идентификатора"},
                                               POLICY_ROW))
        db.session.commit()

        assert result.created == 1
        assert result.errors == 0
        assert len(result.changes) == 2
        skipped = next(c for c in result.changes if c.action == "skipped")
        assert skipped.entity == "policy"


def test_empty_source_value_clears_column(app):
    """Явно пустое значение источника очищает колонку портала."""
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        changed = dict(POLICY_ROW)
        changed["ows__x041e__x0442__x0432__x0435__x04"] = ""
        result = policies.apply(_spec(), _rows(changed))
        db.session.commit()

        assert result.updated == 1
        assert _record().responsible is None


def test_missing_source_field_keeps_portal_value(app):
    """Поля, которого нет в строке источника, портал не теряет."""
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        record = _record()
        record.responsible = "Введён в портале"
        db.session.commit()

        without = {key: value for key, value in POLICY_ROW.items()
                   if key != "ows__x041e__x0442__x0432__x0435__x04"}
        result = policies.apply(_spec(), _rows(without))
        db.session.commit()

        assert result.unchanged == 1
        assert _record().responsible == "Введён в портале"


def test_conflict_fields_are_json_serializable(app):
    """Значения конфликта пригодны для JSON-журнала."""
    import json

    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        record = _record()
        record.number = "999"
        db.session.commit()

        changed = dict(POLICY_ROW)
        changed["ows__x041d__x043e__x043c__x0435__x04"] = "174.000000000000"
        result = policies.apply(_spec(), _rows(changed))
        db.session.commit()

        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"number": ["999", "174"]}
        json.dumps(change.fields)  # не должно бросать


def test_mark_synced_keeps_timestamps_equal(app):
    """После применения отметки времени равны — ложного конфликта не будет."""
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        record = _record()
        assert record.updated_at == record.source_synced_at
        assert record.source_synced_at <= dt.datetime.utcnow()


def test_unchanged_record_gets_sync_mark_without_touching_updated_at(app):
    """Запись, совпавшая с источником, отмечается синхронизированной.

    ``updated_at`` при этом не сдвигается: содержимое не менялось. Иначе
    после каждого запуска все записи выглядели бы только что изменёнными.
    """
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        updated_at = _record().updated_at
        source_synced_at = _record().source_synced_at
        assert source_synced_at is not None

        result = policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        assert result.unchanged == 1
        record = _record()
        assert record.source_synced_at is not None
        assert record.source_synced_at >= source_synced_at
        assert record.updated_at == updated_at


def test_portal_edit_after_unchanged_sync_becomes_conflict(app):
    """Правка в портале после совпавшего запуска защищена приоритетом портала.

    Без отметки синхронизации запись считалась бы неправленной, и источник
    молча перезаписал бы правку человека.
    """
    with app.app_context():
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        # запуск, на котором запись совпала с источником
        policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        record = _record()
        record.responsible = "Правка в портале"
        db.session.commit()

        result = policies.apply(_spec(), _rows(POLICY_ROW))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"responsible": ["Правка в портале",
                                                 "Ответственный закупок"]}
        assert _record().responsible == "Правка в портале"

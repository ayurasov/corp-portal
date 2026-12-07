"""Синхронизация извещений (релиз 1.7.0).

Проверяем исполнителя ``app.sync.appliers.announcements``:

* создание записи портала из строки источника (счётчики, изменение,
  ``source_id``, отметка о синхронизации, дата публикации);
* обновление записи, которую в портале не правили;
* запись без изменений — счётчик ``unchanged``, без изменений в журнале;
* конфликт: запись правили в портале после синхронизации — значение
  портала сохранено, изменение помечено как конфликт;
* ``apply_fields`` применяет значения источника, приводит дату обратно к
  типу колонки и игнорирует неизвестные ключи;
* идемпотентность: повторный запуск не создаёт дублей и изменений;
* ошибка в одной строке не роняет остальные;
* совпавшая с источником запись отмечается синхронизированной, а правка
  в портале после этого защищена приоритетом портала.

Строки источника синтетические: настоящие имена полей старого портала и
правдоподобные значения. Сеть и bps-dc в тестах не используются.
"""

import datetime as dt
import json

from app.extensions import db
from app.models import Announcement
from app.sync.appliers import announcements
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_UPDATED, ApplyResult, SourceSpec)
from app.sync.xml import rows_from_xml

SPEC = SourceSpec(name="announcements", title="Извещения", entity="announcement",
                  list_name="{5FD19E7B-1E0C-40A4-B123-9DF7E63F973B}")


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


# Строка источника: список «Извещения» (библиотека документов).
ANNOUNCEMENT_ROW = {
    "ows_ID": "38",
    "ows_Title": "Плановая техническая работа",
    "ows_LinkTitle": "Плановая техническая работа",
    "ows_Created": "2019-10-11 09:02:56",
    "ows_Modified": "2019-10-11 09:02:56",
    "ows_Attachments": "1",
}


def _record(source_id="38"):
    """Запись портала по идентификатору источника."""
    return Announcement.query.filter_by(source_id=source_id).first()


def test_new_announcement_created(app):
    """Новая запись портала создаётся по строке источника."""
    with app.app_context():
        result = announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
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
        assert change.entity == "announcement"
        assert change.source_id == "38"
        assert change.entity_id is not None
        assert change.summary == "Извещение: Плановая техническая работа"

        record = _record()
        assert record.id == change.entity_id
        assert record.source_id == "38"
        assert record.title == "Плановая техническая работа"
        assert record.published_at == dt.datetime(2019, 10, 11, 9, 2, 56)
        # текста извещения в источнике нет — остаётся пустым
        assert record.body == ""
        # автора в источнике нет — остаётся автор по умолчанию
        assert record.author_name == "Администрация"
        assert record.source_synced_at is not None
        assert record.updated_at == record.source_synced_at


def test_announcement_updated_when_portal_not_edited(app):
    """Запись, которую в портале не правили, обновляется значениями источника."""
    with app.app_context():
        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        changed = dict(ANNOUNCEMENT_ROW)
        changed["ows_Title"] = "Плановая техническая работа (перенесена)"
        result = announcements.apply(SPEC, _rows(changed))
        db.session.commit()

        assert result.updated == 1
        assert result.created == 0
        assert result.conflicts == 0
        change = result.changes[0]
        assert change.action == ACTION_UPDATED
        assert change.source_id == "38"
        assert change.fields == {"title": ["Плановая техническая работа",
                                          "Плановая техническая работа (перенесена)"]}
        assert _record().title == "Плановая техническая работа (перенесена)"


def test_announcement_unchanged(app):
    """Запись без расхождений — счётчик unchanged, без изменений в журнале."""
    with app.app_context():
        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        result = announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        assert result.unchanged == 1
        assert result.updated == 0
        assert result.created == 0
        assert result.changes == []


def test_announcement_conflict_keeps_portal_value(app):
    """Правка в портале после синхронизации — конфликт, значение портала цело."""
    with app.app_context():
        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        record = _record()
        record.title = "Правка в портале"
        db.session.commit()

        changed = dict(ANNOUNCEMENT_ROW)
        changed["ows_Title"] = "Заголовок источника"
        result = announcements.apply(SPEC, _rows(changed))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        assert len(result.changes) == 1
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.entity == "announcement"
        assert change.source_id == "38"
        assert change.entity_id == record.id
        assert change.fields == {"title": ["Правка в портале",
                                          "Заголовок источника"]}
        assert _record().title == "Правка в портале"


def test_apply_fields_writes_source_values(app):
    """apply_fields применяет значения источника и не трогает лишнего."""
    with app.app_context():
        record = Announcement(source_id="38", title="Заголовок портала",
                              body="Текст портала", author_name="Администрация",
                              published_at=dt.datetime(2019, 10, 11, 9, 2, 56))
        db.session.add(record)
        db.session.commit()
        synced = record.source_synced_at

        announcements.apply_fields(record, {
            "title": ["Заголовок портала", "Заголовок источника"],
            # дата в журнале хранится ISO-строкой — приводим её обратно
            "published_at": ["2019-10-11T09:02:56", "2020-01-02T10:15:00"],
            "body": ["Текст портала", "Текст источника"],   # источник тела не присылает
            "announcement_id": ["x", "y"],                   # неизвестная колонка
            "id": [record.id, 999],                         # служебная колонка
            "source_id": ["38", "999"],                     # ключ идемпотентности
            "source_synced_at": [synced, None],             # отметка синхронизации
            "updated_at": [None, None],                     # отметка правки
        })

        assert record.title == "Заголовок источника"
        assert record.published_at == dt.datetime(2020, 1, 2, 10, 15, 0)
        assert record.id != 999
        assert record.source_id == "38"
        assert record.source_synced_at == synced
        assert not hasattr(record, "announcement_id")


def test_apply_is_idempotent(app):
    """Повторный запуск на тех же строках не создаёт дублей и изменений."""
    with app.app_context():
        before = Announcement.query.count()
        first = announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()
        second = announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        assert first.created == 1
        assert second.created == 0
        assert second.updated == 0
        assert second.unchanged == 1
        assert second.changes == []
        assert Announcement.query.filter_by(source_id="38").count() == 1
        assert Announcement.query.count() == before + 1


def test_error_in_one_row_does_not_stop_others(app):
    """Ошибка разбора одной строки не роняет остальные строки запуска."""
    with app.app_context():
        broken = dict(ANNOUNCEMENT_ROW)
        broken["ows_ID"] = "999"
        broken["ows_Created"] = "не дата"       # неразбираемая дата публикации
        result = announcements.apply(SPEC, _rows(broken, ANNOUNCEMENT_ROW))
        db.session.commit()

        assert result.errors == 1
        assert result.created == 1
        assert len(result.changes) == 2

        error = next(c for c in result.changes if c.action == ACTION_ERROR)
        assert error.source_id == "999"
        assert error.entity == "announcement"
        assert "дату" in error.summary

        created = next(c for c in result.changes if c.action == ACTION_CREATED)
        assert created.source_id == "38"
        assert _record("38") is not None
        assert _record("999") is None


def test_row_without_id_is_skipped(app):
    """Строка без идентификатора источника пропускается, запуск продолжается."""
    with app.app_context():
        result = announcements.apply(SPEC, _rows({"ows_Title": "Без идентификатора"},
                                                 ANNOUNCEMENT_ROW))
        db.session.commit()

        assert result.created == 1
        assert result.errors == 0
        assert len(result.changes) == 2
        skipped = next(c for c in result.changes if c.action == "skipped")
        assert skipped.entity == "announcement"


def test_conflict_fields_are_json_serializable(app):
    """Значения конфликта пригодны для JSON-журнала (даты — ISO-строкой)."""
    with app.app_context():
        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        record = _record()
        record.title = "Правка в портале"
        db.session.commit()

        changed = dict(ANNOUNCEMENT_ROW)
        changed["ows_Created"] = "2020-01-02 10:15:00"
        result = announcements.apply(SPEC, _rows(changed))
        db.session.commit()

        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {
            "title": ["Правка в портале", "Плановая техническая работа"],
            "published_at": ["2019-10-11T09:02:56", "2020-01-02T10:15:00"],
        }
        json.dumps(change.fields)  # не должно бросать


def test_unchanged_record_gets_sync_mark_without_touching_updated_at(app):
    """Запись, совпавшая с источником, отмечается синхронизированной.

    ``updated_at`` при этом не сдвигается: содержимое не менялось.
    """
    with app.app_context():
        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        updated_at = _record().updated_at
        source_synced_at = _record().source_synced_at
        assert source_synced_at is not None

        result = announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        assert result.unchanged == 1
        record = _record()
        assert record.source_synced_at is not None
        assert record.source_synced_at >= source_synced_at
        assert record.updated_at == updated_at


def test_portal_edit_after_unchanged_sync_becomes_conflict(app):
    """Правка в портале после совпавшего запуска защищена приоритетом портала."""
    with app.app_context():
        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        record = _record()
        record.title = "Правка в портале"
        db.session.commit()

        result = announcements.apply(SPEC, _rows(ANNOUNCEMENT_ROW))
        db.session.commit()

        assert result.conflicts == 1
        assert result.updated == 0
        change = result.changes[0]
        assert change.action == ACTION_CONFLICT
        assert change.fields == {"title": ["Правка в портале",
                                          "Плановая техническая работа"]}
        assert _record().title == "Правка в портале"

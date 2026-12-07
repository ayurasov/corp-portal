"""Исполнитель источника: извещения (релиз 1.7.0).

Источник — список «Извещения» старого портала (16 записей). Отдаёт
метаданные записи: название, дату создания, автора правки и признак
наличия вложения. Текста извещения в метаданных нет — он лежит в файле
документа, а файлы синхронизация не переносит.

Поэтому в портал приходят только название и дата публикации. Остальные
колонки остаются настройками портала и синхронизацией не меняются:

* ``body`` — текст извещения (в источнике его нет);
* ``author_name`` — автор: берётся из поля «Автор» списка, когда оно есть
  в строке источника; в текущей выгрузке его нет, и остаётся автор по
  умолчанию;
* ``is_important``, ``is_pinned`` — редакционные признаки портала
  (закреплённое извещение показывается первым независимо от даты).

Пустые значения источника не затирают то, что ввёл человек в портале:
поля, которого в строке источника нет, в колонку портала не пишется.
Запись, которую правили в портале после синхронизации, источником не
перезаписывается — она попадает в журнал как конфликт. Запись, совпавшая с
источником, тоже получает отметку о синхронизации (``mark_seen``): иначе
``source_synced_at`` остался бы пустым, и правка человека в портале не была
бы защищена. ``updated_at`` при этом не сдвигается — содержимое не менялось.
"""

from __future__ import annotations

import datetime as dt

from app.extensions import db
from app.models import Announcement
from app.sync.conflicts import (diff_fields, is_portal_edited, mark_seen,
                                mark_synced, pending_conflict)
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED, ApplyResult,
                            Change, SourceSpec)
from app.sync.xml import field, lookup
from app.text_utils import normalize_text

ENTITY = "announcement"

# Колонки портала, которые приходят из источника. Остальные (source_id,
# source_synced_at, updated_at, body, author_name, is_important, is_pinned)
# синхронизация не трогает.
COLUMNS = ("title", "published_at", "author_name")

# Поля источника: колонка портала → (префикс сырого внутреннего имени,
# расшифрованное имя).
FIELDS = {
    "title": ("Title", "Title"),
    "published_at": ("Created", "Created"),
    "author_name": ("Editor", "Editor"),
}

# Ограничения длины колонок портала.
LENGTHS = {"title": 200, "author_name": 160}


def _read(rec: dict, prefix: str, decoded: str) -> tuple[bool, str]:
    """Значение поля источника и признак, что поле в строке есть.

    Различаются два случая: поля в строке нет (источник ничего не прислал —
    колонку портала не трогаем) и поле есть, но пустое (источник прислал
    пустоту — колонку очищаем).
    """
    names = [key for key in rec
             if key.startswith("ows_")
             and key[4:].lower().startswith(prefix.lower())]
    if names:
        exact = "ows_" + prefix
        name = exact if exact in names else min(names, key=lambda key: (len(key), key))
        return True, field({name: rec.get(name, "")}, name)
    for key in sorted(rec, key=lambda name: (name.startswith("ows_"), len(name), name)):
        if key == "_id" or not key.lower().startswith(decoded.lower()):
            continue
        return True, field({key: rec.get(key, "")}, key)
    return False, ""


def _title(rec: dict) -> str:
    """Название извещения."""
    for name in ("ows_Title", "ows_LinkTitle", "Title", "LinkTitle"):
        value = (rec.get(name) or "").strip()
        if value:
            return value
    return ""


def _datetime(value: str) -> dt.datetime:
    """Дата публикации из строки источника.

    Неразбираемая дата — ошибка строки, а не тихий пропуск: извещение без
    даты публикации в портал не попадёт (колонка обязательна), и в журнале
    будет видно, что строка не применена.
    """
    text = (value or "").strip()
    if not text:
        raise ValueError("извещение без даты публикации")
    # поле «Дата создания» приходит ссылочным: «2;#2015-12-21 10:09:21»
    if ";#" in text:
        text = text.split(";#", 1)[1].strip()
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"не удалось разобрать дату «{value}»") from exc


def _values(rec: dict) -> dict:
    """Значения извещения из строки источника — в терминах колонок портала."""
    title = normalize_text(_title(rec))
    if not title:
        raise ValueError("извещение без названия")
    values: dict = {"title": title[:LENGTHS["title"]]}

    found, created = _read(rec, *FIELDS["published_at"])
    if not found:
        found, created = _read(rec, "Created_x0020_Date", "Created Date")
    if found:
        values["published_at"] = _datetime(created)

    found, author = _read(rec, *FIELDS["author_name"])
    if found and author:
        values["author_name"] = normalize_text(author)[:LENGTHS["author_name"]]

    return values


def _write(record, values: dict) -> None:
    """Записать значения источника в запись портала."""
    for name, value in values.items():
        setattr(record, name, value)


def _summary(values: dict) -> str:
    """Короткое описание извещения для журнала изменений."""
    return f"Извещение: {values.get('title') or ''}"[:255]


def _journal_fields(diff: dict) -> dict:
    """Значения изменений — в виде, пригодном для JSON-журнала.

    Даты в журнале хранятся ISO-строкой: JSON не умеет ``datetime``.
    """
    out: dict = {}
    for name, pair in (diff or {}).items():
        values = []
        for value in pair:
            if isinstance(value, dt.datetime):
                values.append(value.isoformat())
            elif isinstance(value, dt.date):
                values.append(value.isoformat())
            else:
                values.append(value)
        out[name] = values
    return out


def apply(spec: SourceSpec, rows: list[dict]) -> ApplyResult:
    """Применить строки источника к записям портала.

    Транзакцию не коммитит и в журнал не пишет — это делает воркер.
    """
    result = ApplyResult(fetched=len(rows))
    for rec in rows or []:
        source_id = str((rec or {}).get("_id") or "").strip()
        if not source_id:
            result.add(Change(ACTION_SKIPPED, entity=ENTITY,
                              summary="Строка источника без идентификатора"))
            continue
        try:
            values = _values(rec)
        except Exception as exc:
            result.add(Change(ACTION_ERROR, source_id=source_id, entity=ENTITY,
                              summary=f"Не удалось разобрать строку источника: {exc}"))
            continue
        pending = None
        try:
            # Отдельная точка сохранения на строку: ошибка записи не отменяет
            # уже применённые строки этого же запуска.
            with db.session.begin_nested():
                record = Announcement.query.filter_by(source_id=source_id).first()
                if record is None:
                    record = Announcement(source_id=source_id, **values)
                    db.session.add(record)
                    mark_synced(record)
                    db.session.flush()
                    pending = Change(ACTION_CREATED, source_id=source_id,
                                     entity=ENTITY, entity_id=record.id,
                                     summary=_summary(values))
                else:
                    diff = diff_fields(record, values)
                    if not diff:
                        result.unchanged += 1
                        # содержимое не менялось, но запись видел источник —
                        # отметка нужна, иначе правка в портале не будет
                        # защищена приоритетом портала
                        mark_seen(record)
                    elif is_portal_edited(record):
                        fields = pending_conflict(ENTITY, record.id,
                                                  _journal_fields(diff))
                        if fields:
                            pending = Change(ACTION_CONFLICT, source_id=source_id,
                                             entity=ENTITY, entity_id=record.id,
                                             summary=_summary(values),
                                             fields=fields)
                        else:
                            # решение «оставить портальное» уже принято, а
                            # источник предлагает то же значение
                            result.unchanged += 1
                    else:
                        _write(record, values)
                        mark_synced(record)
                        db.session.flush()
                        pending = Change(ACTION_UPDATED, source_id=source_id,
                                         entity=ENTITY, entity_id=record.id,
                                         summary=_summary(values),
                                         fields=_journal_fields(diff))
            if pending is not None:
                result.add(pending)
        except Exception as exc:
            result.add(Change(ACTION_ERROR, source_id=source_id, entity=ENTITY,
                              summary=f"Не удалось применить строку источника: {exc}"))
    return result


def apply_fields(record, fields: dict) -> None:
    """Записать значения источника в запись портала.

    ``fields`` — {поле: [значение в портале, значение в источнике]}: берётся
    значение источника. Принимается и словарь {поле: значение} — так его
    передаёт разрешение конфликта. Дата приходит ISO-строкой (так её хранит
    журнал) и приводится обратно к типу колонки.
    """
    for name, pair in (fields or {}).items():
        if name not in COLUMNS:
            continue
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            value = pair[1]
        else:
            value = pair
        if name == "published_at" and isinstance(value, str):
            try:
                value = dt.datetime.fromisoformat(value)
            except ValueError:
                continue
        setattr(record, name, value)

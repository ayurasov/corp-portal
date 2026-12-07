"""Правила разрешения конфликтов между порталом и источником.

Приоритет у портала: если запись правили в портале после последней
синхронизации, источник её не перезаписывает, а конфликт попадает в журнал.

Признак правки в портале — ``updated_at`` позже ``source_synced_at``.
У записей, которые ещё ни разу не синхронизировались
(``source_synced_at`` пусто), приоритет у источника: это первичный перенос.

Решение человека «оставить портальное» хранится в журнале, а не в отметках
времени: запись остаётся правленной в портале, и поле, по которому решение
принято, из расхождения убирается — пока источник предлагает то же самое
значение. Предложит новое — поле вернётся в расхождение и потребует нового
решения. Так решение не теряется молча и не превращается в вечный конфликт.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy.orm.attributes import flag_modified

from app.models import SyncChange
from app.sync.types import ACTION_CONFLICT, RESOLUTION_PORTAL


def is_portal_edited(record) -> bool:
    """Правили ли запись в портале после последней синхронизации."""
    synced = getattr(record, "source_synced_at", None)
    if synced is None:
        return False
    updated = getattr(record, "updated_at", None)
    return updated is not None and updated > synced


def diff_fields(record, values: dict) -> dict:
    """Поля, которые отличаются: {поле: [значение в портале, значение в источнике]}.

    ``values`` — нормализованные значения источника в терминах колонок модели
    портала. Сравнение по ``!=``; ``None`` и пустая строка считаются разными,
    потому что источник может явно очистить поле.
    """
    changed: dict = {}
    for name, source_value in values.items():
        portal_value = getattr(record, name, None)
        if portal_value != source_value:
            changed[name] = [portal_value, source_value]
    return changed


def values_from_diff(fields: dict) -> dict:
    """Значения источника из записи конфликта: {поле: значение источника}."""
    return {name: pair[1] for name, pair in (fields or {}).items()
            if isinstance(pair, (list, tuple)) and len(pair) == 2}


def portal_kept_values(entity: str, entity_id: int | None) -> dict:
    """Значения источника, отклонённые человеком в пользу портала.

    Берётся последнее решение по каждому полю записи: если последним было
    «оставить портальное», поле считается решённым в пользу портала. Позже
    принятое решение «взять из источника» это отменяет.

    Возвращает {поле: значение источника, которое человек отклонил}.
    """
    if not entity_id:
        return {}
    rows = (SyncChange.query
            .filter(SyncChange.entity == entity,
                    SyncChange.entity_id == entity_id,
                    SyncChange.action == ACTION_CONFLICT,
                    SyncChange.resolution.isnot(None))
            .order_by(SyncChange.resolved_at, SyncChange.id)
            .all())
    decisions: dict = {}
    for row in rows:
        for name, pair in (row.fields or {}).items():
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                decisions[name] = (row.resolution, pair[1])
    return {name: value for name, (resolution, value) in decisions.items()
            if resolution == RESOLUTION_PORTAL}


def pending_conflict(entity: str, entity_id: int | None, fields: dict) -> dict:
    """Поля расхождения, которые ещё требуют решения человека.

    ``fields`` — расхождение в том же виде, в котором оно попадает в журнал
    (``{поле: [значение в портале, значение в источнике]}``). Поля, по которым
    человек уже решил «оставить портальное», убираются, пока источник
    предлагает то же значение. Пустой словарь — расхождение полностью покрыто
    решением, и конфликт заново не поднимается.
    """
    kept = portal_kept_values(entity, entity_id)
    if not kept:
        return fields
    return {name: pair for name, pair in fields.items()
            if name not in kept or kept[name] != pair[1]}


def mark_synced(record, when: dt.datetime | None = None) -> None:
    """Отметить запись синхронизированной.

    Обе отметки времени выставляются явно и равны друг другу: если положиться
    на ``onupdate`` у ``updated_at``, он сдвинет время на микросекунды позже
    ``source_synced_at``, и следующая синхронизация увидит ложный конфликт.
    """
    when = when or dt.datetime.utcnow()
    if hasattr(record, "updated_at"):
        record.updated_at = when
    record.source_synced_at = when


def mark_seen(record, when: dt.datetime | None = None) -> None:
    """Отметить запись совпавшей с источником (содержимое не менялось).

    Запись, которая совпала с источником, тоже обязана получить отметку
    синхронизации. Иначе ``source_synced_at`` останется пустым, и правки,
    сделанные в портале позже, никогда не будут защищены приоритетом портала:
    ``is_portal_edited`` считает несинхронизированную запись неправленной.

    ``updated_at`` при этом не сдвигается — содержимое не менялось, иначе после
    каждого запуска все записи выглядели бы только что изменёнными. Присваивать
    колонке прежнее значение бесполезно: SQLAlchemy не считает это изменением,
    и ``onupdate`` всё равно подставит текущее время — уже позже
    ``source_synced_at``, то есть ложный конфликт на следующем запуске.
    Поэтому колонка принудительно включается в UPDATE через ``flag_modified``.
    """
    when = when or dt.datetime.utcnow()
    if hasattr(record, "updated_at"):
        record.updated_at = record.updated_at
        flag_modified(record, "updated_at")
    record.source_synced_at = when

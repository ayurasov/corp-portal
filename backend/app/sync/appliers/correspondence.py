"""Исполнитель источника: корреспонденция (входящая и исходящая) (релиз 1.7.0).

Разбор полей перенесён из ``scripts/import_correspondence.py``: те же
префиксы имён, те же правила дат, очистки текста и усечения по длине
колонки — чтобы синхронизация не расходилась с импортом.

Правила применения отличаются от импорта в двух местах:

* неразбираемая дата — ошибка строки, а не тихий пропуск: в журнале видно,
  какая строка не применена, а остальные строки обрабатываются дальше;
  строка без обязательного поля (нет даты регистрации или корреспондента)
  пропускается — так же, как при импорте;
* в исходящей корреспонденции источник не отдаёт рег. номер документа,
  ответственного и телефон — эти колонки синхронизация исходящей не
  трогает, как и при импорте.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import inspect
from sqlalchemy.exc import NoInspectionAvailable

from app.extensions import db
from app.models import CorrespondenceRecord
from app.sync.conflicts import (diff_fields, is_portal_edited, mark_seen,
                                mark_synced, pending_conflict)
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED, ApplyResult,
                            Change, SourceSpec)
from app.sync.xml import field, lookup
from app.text_utils import normalize_text

ENTITY = "correspondence"


class RowSkipped(Exception):
    """Строку источника нельзя применить: не хватает обязательного поля.

    Это не поломка данных, поэтому строка попадает в журнал как пропущенная,
    а не как ошибка — так же, как при импорте.
    """


# Ограничения длины колонок портала: старый портал хранит в полях произвольный
# текст, поэтому значения усекаются.
LENGTHS = {
    "reg_number": 32, "doc_number": 64, "delivery_method": 48,
    "responsible": 160, "executor": 160, "phone": 48,
    "counterparty_person": 250, "correspondent": 250, "subject": 500,
}

# Колонки портала, которые приходят из источника. Остальные (source_id,
# counterparty_id, created_by) синхронизация не трогает.
COLUMNS = (
    "reg_number", "reg_date", "correspondent", "counterparty_person", "subject",
    "doc_number", "doc_date", "delivery_method", "responsible", "executor",
    "phone",
)

# Поля источника: колонка портала → (префикс сырого внутреннего имени,
# расшифрованное имя). Сырое имя нужно, потому что источник обрезает длинные
# имена полей, а расшифрованные имена у разных полей могут совпадать.
TEXT_FIELDS = {
    "incoming": {
        "reg_number": ("_x0420__x0435__x0433", "Рег."),
        "doc_number": ("_x0418__x0441__x0445__x043e", "Исхо"),
        "counterparty_person": ("_x041d__x0430__x0438__x043c", "Наим"),
        "subject": ("_x0421__x043e__x0434__x0435", "Соде"),
        "delivery_method": ("_x0421__x043f__x043e__x0441", "Спос"),
        "responsible": ("_x041e__x0442__x0432__x0435", "Отве"),
        "executor": ("_x0418__x0441__x043f__x043e", "Испо"),
        "phone": ("_x041d__x043e__x043c__x0435__x040", "Номе"),
    },
    "outgoing": {
        "reg_number": ("_x0420__x0435__x0433", "Рег."),
        "counterparty_person": ("_x041f__x043e__x043b__x0443", "Полу"),
        "subject": ("_x0422__x0435__x043c__x0430", "Тема"),
        "delivery_method": ("_x0421__x043f__x043e__x0441", "Спос"),
        "executor": ("_x0418__x0441__x043f__x043e", "Испо"),
    },
}

# Внутренние имена полей дат: у источника два поля с расшифрованным именем
# «Дата» — дата регистрации и дата документа, — и различаются они только
# последними символами имени.
DATE_NAMES = {
    "incoming": ("ows__x0414__x0430__x0442__x0430__x001",   # дата регистрации
                 "ows__x0414__x0430__x0442__x0430__x000"),  # дата документа
    "outgoing": ("ows__x0414__x0430__x0442__x0430__x00",    # дата регистрации
                 "ows__x0414__x0430__x0442__x0430__x000"),  # дата документа
}


def _raw_value(rec: dict, prefix: str, exclude: tuple[str, ...] = ()) -> str:
    """Значение поля по сырому внутреннему имени источника.

    Источник обрезает длинные имена полей, поэтому ищем по префиксу. При
    нескольких совпадениях берём самое короткое имя: точное совпадение важнее
    более длинного.
    """
    names = [key for key in rec
             if key.startswith("ows_") and key not in exclude
             and key[4:].lower().startswith(prefix.lower())]
    if not names:
        return ""
    exact = "ows_" + prefix
    name = exact if exact in names else min(names, key=lambda key: (len(key), key))
    return field({name: rec[name]}, name)


def _value(rec: dict, prefix: str, decoded: str) -> str:
    """Значение поля источника: сначала сырое имя, затем расшифрованное."""
    return _raw_value(rec, prefix) or field(rec, decoded)


def _date_values(rec: dict, direction: str) -> tuple[str, str]:
    """Даты письма: дата регистрации и дата документа (пусто — даты нет)."""
    reg_name, doc_name = DATE_NAMES[direction]
    reg = _raw_value(rec, reg_name[4:], exclude=(doc_name,))
    doc = _raw_value(rec, doc_name[4:], exclude=(reg_name,))
    if reg or doc:
        return reg, doc
    # Строка собрана без сырых имён: единственное поле «Дата» — дата
    # регистрации, отличить её от даты документа нечем.
    return field(rec, "Дата"), ""


def _correspondent(rec: dict) -> str:
    """Корреспондент письма: название организации."""
    for name in ("ows_Title", "ows_LinkTitle", "Title", "LinkTitle"):
        value = (rec.get(name) or "").strip()
        if value:
            return value
    return ""


def _lookup_name(value: str) -> str:
    """Название из ссылочного поля источника («110;#Специалист по кадрам»)."""
    _, names = lookup(value or "")
    return names[0] if names else ""


def _clean(value: str | None, limit: int) -> str | None:
    """Нормализация текста (NFC, без диакритик) и усечение до лимита колонки."""
    if value is None:
        return None
    text = normalize_text(value)
    return (text[:limit] if limit else text) or None


def _to_date(value: str) -> dt.date | None:
    """Дата из строки источника.

    Неразбираемая дата — ошибка строки: в журнале будет видно, что строка не
    применена, а остальные строки разбора продолжатся.
    """
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.strip()).date()
    except ValueError as exc:
        raise ValueError(f"не удалось разобрать дату «{value}»") from exc


def _values(rec: dict, direction: str) -> dict:
    """Значения письма из строки источника — в терминах колонок портала."""
    fields = TEXT_FIELDS[direction]
    reg_raw, doc_raw = _date_values(rec, direction)
    reg_date = _to_date(reg_raw)
    if reg_date is None:
        # Рег. номер без даты — берём дату создания элемента на источнике,
        # как при импорте.
        reg_date = _to_date(_raw_value(rec, "Created"))
    doc_date = _to_date(doc_raw)
    if reg_date is None:
        raise RowSkipped("письмо без даты регистрации")
    correspondent = _clean(_correspondent(rec), LENGTHS["correspondent"])
    if not correspondent:
        raise RowSkipped("письмо без корреспондента")
    # Рег. номер приходит числом («414.000000000000») — оставляем целую часть.
    reg_number = (_value(rec, *fields["reg_number"]) or "").split(".")[0]
    values = {
        "reg_number": _clean(reg_number, LENGTHS["reg_number"]) or "б/н",
        "reg_date": reg_date,
        "correspondent": correspondent,
        "counterparty_person": _clean(
            _lookup_name(_value(rec, *fields["counterparty_person"])),
            LENGTHS["counterparty_person"]),
        "subject": _clean(_value(rec, *fields["subject"]), LENGTHS["subject"]),
        "doc_date": doc_date,
        "delivery_method": _clean(_value(rec, *fields["delivery_method"]),
                                  LENGTHS["delivery_method"]),
        "executor": _clean(_lookup_name(_value(rec, *fields["executor"])),
                            LENGTHS["executor"]),
    }
    if direction == "incoming":
        values["doc_number"] = _clean(_value(rec, *fields["doc_number"]),
                                      LENGTHS["doc_number"])
        values["responsible"] = _clean(
            _lookup_name(_value(rec, *fields["responsible"])),
            LENGTHS["responsible"])
        values["phone"] = _clean(_value(rec, *fields["phone"]), LENGTHS["phone"])
    return values


def _write(record, values: dict) -> None:
    """Записать значения источника в запись портала."""
    for name, value in values.items():
        setattr(record, name, value)


def _summary(values: dict, direction: str) -> str:
    """Короткое описание письма для журнала изменений."""
    kind = "Входящее" if direction == "incoming" else "Исходящее"
    number = values.get("reg_number") or "б/н"
    return f"{kind} № {number} — {values.get('correspondent') or ''}"[:255]


def _json_value(value):
    """Значение в виде, который понимает JSON.

    Даты и время приходят из модели как объекты ``datetime`` — в колонку
    JSON журнала они не пишутся, поэтому приводим их к ISO-строке.
    """
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)
    if isinstance(value, tuple):
        return list(value)
    return value


def _journal_fields(diff: dict) -> dict:
    """Расхождения в виде, пригодном для журнала изменений.

    Колонка ``SyncChange.fields`` — JSON, а расхождения содержат значения
    колонок модели: даты, которые JSON не понимает. Без приведения запись
    конфликта в журнал упала бы, и разбирать такой конфликт было бы нечем.
    Само сравнение (``diff_fields``) при этом остаётся в типах модели:
    иначе «2026-01-15» и ``date(2026, 1, 15)`` дали бы ложное расхождение.
    """
    fields: dict = {}
    for name, pair in (diff or {}).items():
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        fields[name] = [_json_value(pair[0]), _json_value(pair[1])]
    return fields


def _column_type(record, name: str):
    """Тип колонки модели — нужен, чтобы вернуть дату из ISO-строки."""
    try:
        return inspect(type(record)).columns[name].type
    except (KeyError, NoInspectionAvailable):
        return None


def _to_model_value(record, name: str, value):
    """Значение из журнала приводим к типу колонки модели.

    В журнале даты лежат ISO-строками: вернуть их в модель нужно датой,
    иначе в базу уйдёт строка и SQLAlchemy пойдёт по текстовому пути.
    """
    if not isinstance(value, str) or not value:
        return value
    column_type = _column_type(record, name)
    # Сначала время: в некоторых версиях SQLAlchemy DateTime наследует Date.
    if isinstance(column_type, db.DateTime):
        try:
            return dt.datetime.fromisoformat(value)
        except ValueError:
            return value
    if isinstance(column_type, db.Date):
        try:
            return dt.date.fromisoformat(value)
        except ValueError:
            return value
    return value


def apply(spec: SourceSpec, rows: list[dict]) -> ApplyResult:
    """Применить строки источника к записям портала.

    Транзакцию не коммитит и в журнал не пишет — это делает воркер.
    """
    result = ApplyResult(fetched=len(rows))
    direction = spec.direction if spec.direction in TEXT_FIELDS else "incoming"
    for rec in rows or []:
        raw_id = rec.get("_id") if isinstance(rec, dict) else None
        source_id = str(raw_id or "").strip()
        if not source_id:
            result.add(Change(ACTION_SKIPPED, entity=ENTITY,
                              summary="Строка источника без идентификатора"))
            continue
        try:
            values = _values(rec, direction)
        except RowSkipped as exc:
            result.add(Change(ACTION_SKIPPED, source_id=source_id, entity=ENTITY,
                              summary=f"Строка источника пропущена: {exc}"))
            continue
        except Exception as exc:
            result.add(Change(ACTION_ERROR, source_id=source_id, entity=ENTITY,
                              summary=f"Не удалось разобрать строку источника: {exc}"))
            continue
        pending = None
        try:
            # Отдельная точка сохранения на строку: ошибка записи не отменяет
            # уже применённые строки этого же запуска.
            with db.session.begin_nested():
                record = CorrespondenceRecord.query.filter_by(
                    direction=direction, source_id=source_id).first()
                if record is None:
                    record = CorrespondenceRecord(direction=direction,
                                                  source_id=source_id, **values)
                    db.session.add(record)
                    mark_synced(record)
                    db.session.flush()
                    pending = Change(ACTION_CREATED, source_id=source_id,
                                     entity=ENTITY, entity_id=record.id,
                                     summary=_summary(values, direction))
                else:
                    diff = diff_fields(record, values)
                    if not diff:
                        # Запись совпала с источником: отметку синхронизации
                        # всё равно ставим, иначе правка в портале останется
                        # незащищённой. Содержимое и updated_at не трогаем.
                        mark_seen(record)
                        db.session.flush()
                        result.unchanged += 1
                    elif is_portal_edited(record):
                        fields = pending_conflict(ENTITY, record.id,
                                                  _journal_fields(diff))
                        if fields:
                            pending = Change(ACTION_CONFLICT, source_id=source_id,
                                             entity=ENTITY, entity_id=record.id,
                                             summary=_summary(values, direction),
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
                                         summary=_summary(values, direction),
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
    передаёт разрешение конфликта.

    Значения из журнала приходят в JSON-виде: даты — ISO-строками. Их нужно
    вернуть к типу колонки, иначе в базу уйдёт строка.
    """
    for name, pair in (fields or {}).items():
        if name not in COLUMNS:
            continue
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            value = pair[1]
        else:
            value = pair
        setattr(record, name, _to_model_value(record, name, value))

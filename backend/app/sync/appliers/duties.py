"""Исполнитель источника: реестр функциональных обязанностей (релиз 1.7.0).

Разбор полей перенесён из ``scripts/import_duties.py``: те же префиксы
имён, те же правила разбора ссылочных полей, статусов и описания — чтобы
синхронизация не расходилась с импортом.

Сопоставление записей — по идентификатору элемента источника (``source_id``):
названия обязанностей на источнике обрезаны, а у разных отделов они
совпадают, поэтому сопоставление только по названию небезопасно.

Строка без названия пропускается (так же, как при импорте), неразбираемое
значение — ошибка этой строки: остальные строки запуска обрабатываются дальше.
"""

from __future__ import annotations

import html
import re

from app.extensions import db
from app.models import Duty
from app.sync.conflicts import (diff_fields, is_portal_edited, mark_seen,
                                mark_synced, pending_conflict)
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED, ApplyResult,
                            Change, SourceSpec)
from app.sync.xml import field, lookup
from app.text_utils import normalize_text

ENTITY = "duty"


class RowSkipped(Exception):
    """Строку источника нельзя применить: не хватает обязательного поля.

    Это не поломка данных, поэтому строка попадает в журнал как пропущенная,
    а не как ошибка — так же, как при импорте.
    """


# Колонки портала, которые приходят из источника. Остальные (source_id,
# source_synced_at, updated_at) синхронизация не трогает.
COLUMNS = ("title", "department_name", "responsible_position", "status",
           "version", "description")

# Поля источника (список List13): колонка портала → (префикс сырого
# внутреннего имени, расшифрованное имя).
TEXT_FIELDS = {
    "title": ("LinkTitle", "LinkTitle"),
    "department": ("_x041e__x0422__x0414__x0415__x04", "ОТДЕ"),
    "responsible": ("_x041e__x0442__x0432__x0435__x04", "Отве"),
    "status": ("_x0421__x0442__x0430__x0442__x04", "Стат"),
    "version": ("_x0412__x0435__x0440__x0441__x04", "Верс"),
    "description": ("_x041e__x043f__x0438__x0441__x04", "Опис"),
}

# Статусы реестра: источник отдаёт «СТАТУС | СОСТОЯНИЕ», берём ведущую часть.
STATUSES = ("НЕ ДЕЙСТВУЕТ", "ДЕЙСТВУЕТ", "УТВЕРЖДЕН", "НА УТВЕРЖДЕНИИ",
            "ГОТОВИТСЯ", "ТРЕБУЕТ ОБНОВЛЕНИЯ")

# Отделы источника: «ОТДЕЛ» — ссылка SharePoint, приходит как «ID;#Название».
# Если элемент отдела удалён из справочника, название приходит пустым, и
# остаётся только идентификатор. Такие отделы восстанавливаем по содержанию
# обязанностей: 5 — ИТ (все записи за подписью «Руководитель ИТ-отдела»),
# 6 — финансы (главный бухгалтер, бухгалтер), 9 — юридическая служба
# (юристы) и служба маркетинга (менеджеры по ключевым клиентам).
DEPARTMENT_IDS = {
    "3": "Экспертно-аналитический отдел",
    "4": "Аппарат ГД",
    "5": "ИТ служба",
    "6": "Финансовая служба",
    "7": "Административно хозяйственный отдел",
    "8": "Проектный и продуктовый офис",
    "9": "Юридическая служба",
    "13": "Служба персонала",
    "14": "Юридическая служба",
    "15": "Техническая служба",
    "16": "Финансовая служба",
    "17": "Служба маркетинга",
    "18": "Отдел по стратегии и инвестициям",
    "21": "ИТ служба",
    "22": "Операционное направление",
    "23": "Партнерское направление",
    "24": "Клиентское направление",
}

# Отдел 9 на источнике объединил юридическую службу и службу маркетинга:
# маркетинговые записи узнаются по ответственному.
MARKETING_RESPONSIBLE = ("Ведущий менеджер", "Менеджер по маркетингу")

# Отдельные записи источника оставлены без отдела — отдел восстанавливаем
# по содержанию обязанности.
DEPARTMENT_BY_TITLE = {
    "Финансовый контроль": "Финансовая служба",
    "Развитие продаж через технологическое партнерство": "Отдел продаж",
}

_TAG = re.compile(r"<[^>]+>")


def _raw_value(rec: dict, prefix: str) -> str:
    """Значение поля по сырому внутреннему имени источника.

    Источник обрезает длинные имена полей, поэтому ищем по префиксу; при
    нескольких совпадениях берём самое короткое имя.
    """
    names = [key for key in rec
             if key.startswith("ows_")
             and key[4:].lower().startswith(prefix.lower())]
    if not names:
        return ""
    exact = "ows_" + prefix
    name = exact if exact in names else min(names, key=lambda key: (len(key), key))
    return field({name: rec[name]}, name)


def _value(rec: dict, prefix: str, decoded: str) -> str:
    """Значение поля источника: сначала сырое имя, затем расшифрованное."""
    return _raw_value(rec, prefix) or field(rec, decoded)


def _title(rec: dict) -> str:
    """Название обязанности (функция)."""
    value = _value(rec, *TEXT_FIELDS["title"])
    if value:
        return value
    for name in ("ows_Title", "Title"):
        value = (rec.get(name) or "").strip()
        if value:
            return value
    return ""


def _lookup_name(value: str) -> str:
    """Название из ссылочного поля источника («110;#Специалист по кадрам»)."""
    _, names = lookup(value or "")
    return normalize_text(names[0]) if names else ""


def _department(value: str, responsible: str) -> str:
    """Название отдела из ссылочного поля «ОТДЕЛ».

    Значение приходит как «13;#Служба персонала». Если элемент отдела
    удалён из справочника источника, название пустое — тогда отдел
    определяется по идентификатору, а для объединённого отдела 9 — по
    ответственному.
    """
    dept_id, names = lookup(value or "")
    if names:
        return normalize_text(names[0])[:160]
    if dept_id == "9" and any(m in (responsible or "") for m in MARKETING_RESPONSIBLE):
        return "Служба маркетинга"
    return DEPARTMENT_IDS.get(dept_id, "")[:160]


def _description(value: str) -> str:
    """Описание обязанности: HTML → текст, переносы строк сохраняются."""
    if not value:
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<(br|/p|/div|/li)\s*/?>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def _status(value: str) -> str:
    """Статус обязанности приводим к одному из значений реестра."""
    if not value:
        return "ДЕЙСТВУЕТ"
    upper = value.upper()
    for status in STATUSES:
        if status in upper:
            return status
    return value[:48]


def _values(rec: dict) -> dict:
    """Значения обязанности из строки источника — в терминах колонок портала."""
    title = normalize_text(_title(rec))
    if not title:
        raise RowSkipped("обязанность без названия")
    responsible = _lookup_name(_value(rec, *TEXT_FIELDS["responsible"]))
    department = _department(_value(rec, *TEXT_FIELDS["department"]), responsible)
    if not department:
        department = DEPARTMENT_BY_TITLE.get(title, "")
    version = normalize_text(_value(rec, *TEXT_FIELDS["version"]))[:16] or None
    return {
        "title": title[:250],
        "department_name": department[:160] or None,
        "responsible_position": responsible[:160] or None,
        "status": _status(normalize_text(_value(rec, *TEXT_FIELDS["status"]))),
        "version": version,
        "description": _description(_value(rec, *TEXT_FIELDS["description"])),
    }


def _write(record, values: dict) -> None:
    """Записать значения источника в запись портала."""
    for name, value in values.items():
        setattr(record, name, value)


def _summary(values: dict) -> str:
    """Короткое описание обязанности для журнала изменений."""
    title = values.get("title") or ""
    department = values.get("department_name") or ""
    if department:
        return f"{title} — {department}"[:255]
    return title[:255]


def apply(spec: SourceSpec, rows: list[dict]) -> ApplyResult:
    """Применить строки источника к записям портала.

    Транзакцию не коммитит и в журнал не пишет — это делает воркер.
    """
    result = ApplyResult(fetched=len(rows))
    for rec in rows or []:
        raw_id = rec.get("_id") if isinstance(rec, dict) else None
        source_id = str(raw_id or "").strip()
        if not source_id:
            result.add(Change(ACTION_SKIPPED, entity=ENTITY,
                              summary="Строка источника без идентификатора"))
            continue
        try:
            values = _values(rec)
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
                record = Duty.query.filter_by(source_id=source_id).first()
                if record is None:
                    record = Duty(source_id=source_id, **values)
                    db.session.add(record)
                    mark_synced(record)
                    db.session.flush()
                    pending = Change(ACTION_CREATED, source_id=source_id,
                                     entity=ENTITY, entity_id=record.id,
                                     summary=_summary(values))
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
                        fields = pending_conflict(ENTITY, record.id, diff)
                        if fields:
                            pending = Change(ACTION_CONFLICT, source_id=source_id,
                                             entity=ENTITY, entity_id=record.id,
                                             summary=_summary(values),
                                             fields=fields)
                        else:
                            # Человек уже решил оставить портальное значение, а
                            # источник предлагает то же самое: конфликт заново
                            # не поднимаем и запись не трогаем.
                            result.unchanged += 1
                    else:
                        _write(record, values)
                        mark_synced(record)
                        db.session.flush()
                        pending = Change(ACTION_UPDATED, source_id=source_id,
                                         entity=ENTITY, entity_id=record.id,
                                         summary=_summary(values), fields=diff)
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
    """
    for name, pair in (fields or {}).items():
        if name not in COLUMNS:
            continue
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            value = pair[1]
        else:
            value = pair
        setattr(record, name, value)

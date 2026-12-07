"""Исполнитель источника: свод положений внутренней политики (релиз 1.7.0).

Сопоставление полей перенесено из ``scripts/import_policies.py`` (список
List17 «Свод положений внутренней политики»): те же внутренние имена полей
источника, те же правила разбора номера, типа документа, статуса и описания.

Отличия от импорта:

* вложения и файлы не переносятся — синхронизируются только метаданные
  записи (колонка ``file_url`` остаётся заделом);
* «Фокус-группа» источника не переносится. В портале это настройка
  видимости документов («Вся компания» или названия подразделений через
  «;»), а источник отдаёт там ссылку на группу компаний («ГК "АЛМИ"»).
  Перенос такого значения скрыл бы документы положения от пользователей;
* пустые значения источника не затирают то, что ввёл человек в портале:
  поля, которого в строке источника нет, в колонку портала не пишется.
  Явно пустое значение (поле есть, содержимое пустое) очищает колонку и
  попадает в журнал как изменение;
* запись, которую правили в портале после синхронизации, источником не
  перезаписывается — она попадает в журнал как конфликт;
* запись, совпавшая с источником, тоже получает отметку о синхронизации
  (``mark_seen``): иначе ``source_synced_at`` остался бы пустым, и правка
  человека в портале не была бы защищена. ``updated_at`` при этом не
  сдвигается — содержимое не менялось.
"""

from __future__ import annotations

import html
import re

from app.extensions import db
from app.models import PolicyDocument
from app.sync.conflicts import (diff_fields, is_portal_edited, mark_seen,
                                mark_synced, pending_conflict)
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED, ApplyResult,
                            Change, SourceSpec)
from app.sync.xml import field, lookup
from app.text_utils import normalize_text

ENTITY = "policy"

# Колонки портала, которые приходят из источника. Остальные (source_id,
# source_synced_at, updated_at, version, file_url, focus_groups)
# синхронизация не трогает.
COLUMNS = ("number", "doc_type", "section", "title", "description",
           "action_status", "approval_status", "responsible")

# Поля источника (список List17): колонка портала → (префикс сырого
# внутреннего имени, расшифрованное имя). Источник обрезает длинные имена
# полей до 32 символов внутреннего имени, поэтому ищем по префиксу.
FIELDS = {
    "number": ("_x041d__x043e__x043c__x0435__x04", "Номе"),
    "doc_type": ("_x0422__x0418__x041f__x0020__x04", "ТИП "),
    "section": ("_x0414__x041e__x041a__x0423__x04", "ДОКУ"),
    "description": ("_x041e__x043f__x0438__x0441__x04", "Опис"),
    "status": ("_x0421__x0422__x0410__x0422__x04", "СТАТ"),
    "responsible": ("_x041e__x0442__x0432__x0435__x04", "Отве"),
}

# Ограничения длины колонок портала.
LENGTHS = {"number": 32, "doc_type": 48, "section": 160, "title": 250,
           "responsible": 160, "action_status": 32, "approval_status": 32}

# Статусы реестра: источник отдаёт «СТАТУС ДЕЙСТВИЯ | СТАТУС УТВЕРЖДЕНИЯ».
ACTION_STATUSES = ("ДЕЙСТВУЕТ", "НЕ ДЕЙСТВУЕТ")
APPROVAL_STATUSES = ("УТВЕРЖДЕН", "НА УТВЕРЖДЕНИИ", "ГОТОВИТСЯ",
                     "ТРЕБУЕТ ОБНОВЛЕНИЯ", "ОТМЕНЕН", "КОНСТАТАЦИЯ ПОТРЕБНОСТИ")

# Типы документов приводим к единому виду: «ПРАВИЛО» → «Правило».
DOC_TYPES = {
    "ПРАВИЛО": "Правило",
    "ПРИКАЗ": "Приказ",
    "РЕГЛАМЕНТ": "Регламент",
    "ПРОЦЕДУРА": "Процедура",
    "Учетная политика": "Учетная политика",
    "Положение": "Положение",
    "ИНФОРМАЦИОННАЯ ЗАПИСКА": "Информационная записка",
    "ИНФОРМ.ЗАПИСЬ": "Информационная записка",
}

# Значение типа документа по умолчанию — колонка обязательна.
DEFAULT_DOC_TYPE = "Положение"

_TAG = re.compile(r"<[^>]+>")


def _read(rec: dict, prefix: str, decoded: str) -> tuple[bool, str]:
    """Значение поля источника и признак, что поле в строке есть.

    Сначала ищем по сырому внутреннему имени (источник обрезает длинные
    имена, поэтому сверяемся по префиксу), затем — по расшифрованному имени.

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
    """Название положения."""
    for name in ("ows_Title", "ows_LinkTitle", "Title", "LinkTitle"):
        value = (rec.get(name) or "").strip()
        if value:
            return value
    return ""


def _lookup_name(value: str) -> str:
    """Название из ссылочного поля источника («3;#Общие правила работы ГК»)."""
    _, names = lookup(value or "")
    return normalize_text(names[0]) if names else ""


def _doc_type(value: str) -> str:
    """Тип документа в едином виде."""
    text = normalize_text(value)
    if not text:
        return DEFAULT_DOC_TYPE
    return DOC_TYPES.get(text, DOC_TYPES.get(text.upper(), text.title()))


def _split_status(value: str) -> tuple[str, str]:
    """«ДЕЙСТВУЕТ | УТВЕРЖДЕН» → («ДЕЙСТВУЕТ», «УТВЕРЖДЕН»)."""
    parts = [part.strip() for part in (value or "").split("|") if part.strip()]
    action = next((part for part in parts if part in ACTION_STATUSES),
                  "НЕ ДЕЙСТВУЕТ")
    approval = next((part for part in parts if part in APPROVAL_STATUSES),
                    "ГОТОВИТСЯ")
    return action, approval


def _description(value: str) -> str:
    """Описание положения: HTML → текст.

    Ссылки на файлы SharePoint (file://bps-dc/...) пользователю ничего не
    дают — вырезаем их вместе с разметкой, содержательный текст сохраняем.
    """
    if not value:
        return ""
    text = re.sub(r"<a\b[^>]*>.*?</a>", " ", value, flags=re.S | re.I)
    text = re.sub(r"<(br|/p|/div|/li|/tr)\s*/?>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def _values(rec: dict) -> dict:
    """Значения положения из строки источника — в терминах колонок портала."""
    title = normalize_text(_title(rec))
    if not title:
        raise ValueError("положение без названия")
    values: dict = {"title": title[:LENGTHS["title"]]}

    found, number = _read(rec, *FIELDS["number"])
    if found:
        values["number"] = number[:LENGTHS["number"]] or None

    found, doc_type = _read(rec, *FIELDS["doc_type"])
    values["doc_type"] = (_doc_type(doc_type)[:LENGTHS["doc_type"]]
                          if found else DEFAULT_DOC_TYPE)

    found, section = _read(rec, *FIELDS["section"])
    if found:
        name = _lookup_name(section)
        values["section"] = name[:LENGTHS["section"]] if name else None

    found, description = _read(rec, *FIELDS["description"])
    if found:
        values["description"] = _description(description)

    found, status = _read(rec, *FIELDS["status"])
    if found and status:
        action, approval = _split_status(status)
        values["action_status"] = action[:LENGTHS["action_status"]]
        values["approval_status"] = approval[:LENGTHS["approval_status"]]

    found, responsible = _read(rec, *FIELDS["responsible"])
    if found:
        values["responsible"] = (normalize_text(responsible)
                                 [:LENGTHS["responsible"]] or None)

    return values


def _write(record, values: dict) -> None:
    """Записать значения источника в запись портала."""
    for name, value in values.items():
        setattr(record, name, value)


def _summary(values: dict) -> str:
    """Короткое описание положения для журнала изменений."""
    return f"Положение: {values.get('title') or ''}"[:255]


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
                record = PolicyDocument.query.filter_by(source_id=source_id).first()
                if record is None:
                    record = PolicyDocument(source_id=source_id, **values)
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
                        fields = pending_conflict(ENTITY, record.id, diff)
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

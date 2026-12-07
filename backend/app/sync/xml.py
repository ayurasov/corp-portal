"""Разбор ответов источника: строки списков и перечень списков.

SharePoint 2007 отдаёт элементы списка как ``<z:row ows_ID='12' ows_Title='…'/>``.
Нелатинские имена полей приходят в кодировке ``_x041F_`` (это UTF-16 в
шестнадцатеричном виде), а длинные имена полей источник обрезает до 32
символов внутреннего имени — поэтому «Ответственный» приходит как
``ows__x041e__x0442__x0432__x0435__x04``. Из-за этого поля ищутся по началу
имени, а не по точному совпадению.

Модуль не знает про модели портала: на вход — текст XML, на выход — строки с
сырыми и расшифрованными именами полей.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

# Полная группа кодировки: _x041F_ ; неполная в конце (_x04) — обрезанное имя.
_ENCODED = re.compile(r"_x([0-9A-Fa-f]{4})_")
_TRAILING_PARTIAL = re.compile(r"_x[0-9A-Fa-f]{0,3}$")
_ROW = re.compile(r"<z:row\s+([^>]+?)/>")
_ATTRIBUTE = re.compile(r"([^\s=]+)='([^']*)'")
# Число с дробной частью из нулей: «173.000000000000» → «173».
_TRAILING_ZEROS = re.compile(r"^(-?\d+)\.0+$")
_ITEM_COUNT = re.compile(r'ItemCount="(\d+)"')
_LIST_ELEMENT = re.compile(r"<(?:s:)?List\s+([^>]+?)/?>")


def decode_name(raw: str) -> str:
    """Имя поля источника в читаемом виде.

    Полные группы ``_xHHHH_`` расшифровываются, незавершённый хвост
    (``_x04`` у обрезанного имени) отбрасывается.
    """
    name = raw[4:] if raw.startswith("ows_") else raw
    name = _ENCODED.sub(lambda match: chr(int(match.group(1), 16)), name)
    return _TRAILING_PARTIAL.sub("", name)


def rows_from_xml(xml: str | Path) -> list[dict]:
    """Строки списка: сырые имена полей плюс расшифрованные.

    Ключ ``_id`` — идентификатор элемента на источнике (``ows_ID``).
    """
    text = xml if isinstance(xml, str) else Path(xml).read_text(
        encoding="utf-8", errors="replace")
    rows: list[dict] = []
    for attributes in _ROW.findall(text):
        rec: dict = {}
        for raw_name, raw_value in _ATTRIBUTE.findall(attributes):
            value = html.unescape(raw_value)
            rec[raw_name] = value
            decoded = decode_name(raw_name)
            if decoded != raw_name:
                rec[decoded] = value
        rec["_id"] = rec.get("ows_ID") or rec.get("ID") or ""
        rows.append(rec)
    return rows


def field(rec: dict, *prefixes: str, default: str = "") -> str:
    """Значение первого поля, чьё имя начинается с одного из префиксов.

    Сравнение без учёта регистра; числовые значения приводятся к целому виду
    («173.000000000000» → «173»). Пустые значения пропускаются.
    """
    if not prefixes:
        return default
    wanted = tuple(prefix.lower() for prefix in prefixes)
    # сначала расшифрованные имена, затем сырые — так приоритет у понятных
    for key in sorted(rec, key=lambda name: (name.startswith("ows_"), name)):
        if key == "_id":
            continue
        lowered = key.lower()
        if not lowered.startswith(wanted):
            continue
        value = (rec.get(key) or "").strip()
        if not value:
            continue
        match = _TRAILING_ZEROS.match(value)
        return match.group(1) if match else value
    return default


def lookup(value: str) -> tuple[str, list[str]]:
    """Разбор ссылочного поля SharePoint: «110;#Специалист по кадрам».

    Возвращает идентификатор элемента (может быть пустым) и список названий.
    """
    if not value:
        return "", []
    parts = [part.strip() for part in str(value).split(";#")]
    if len(parts) == 1:
        return "", [parts[0]] if parts[0] else []
    # «id;#название» — нечётные части считаем названиями
    titles = [parts[index] for index in range(1, len(parts), 2) if parts[index]]
    return parts[0], titles


def item_count(xml: str) -> int:
    """Количество элементов в ответе GetListItems (``rs:data ItemCount``)."""
    match = _ITEM_COUNT.search(xml or "")
    return int(match.group(1)) if match else 0


def lists_from_collection(xml: str) -> list[dict]:
    """Перечень списков источника из ответа GetListCollection."""
    lists: list[dict] = []
    for attributes in _LIST_ELEMENT.findall(xml or ""):
        raw = dict(_ATTRIBUTE.findall(attributes))
        # в этом ответе атрибуты могут быть в двойных кавычках
        if not raw:
            raw = dict(re.findall(r'([A-Za-z]+)="([^"]*)"', attributes))
        lists.append({
            "id": html.unescape(raw.get("ID", "")),
            "title": html.unescape(raw.get("Title", "")),
            "itemCount": int(raw.get("ItemCount") or 0),
            "baseType": raw.get("BaseType", ""),          # 0 — список, 1 — библиотека
            "serverTemplate": raw.get("ServerTemplate", ""),
            "hidden": (raw.get("Hidden") or "").lower() == "true",
            "defaultViewUrl": raw.get("DefaultViewUrl", ""),
        })
    return lists


def list_meta_from_xml(xml: str) -> dict:
    """Описание одного списка из ответа GetList: имя и число элементов."""
    match = re.search(r"<(?:s:)?List\s+([^>]+?)/?>", xml or "")
    if not match:
        return {}
    raw = dict(re.findall(r'([A-Za-z]+)="([^"]*)"', match.group(1)))
    return {
        "id": html.unescape(raw.get("ID", "")),
        "title": html.unescape(raw.get("Title", "")),
        "itemCount": int(raw.get("ItemCount") or 0),
        "baseType": raw.get("BaseType", ""),
        "serverTemplate": raw.get("ServerTemplate", ""),
        "hidden": (raw.get("Hidden") or "").lower() == "true",
    }

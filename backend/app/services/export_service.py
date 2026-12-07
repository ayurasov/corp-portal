"""Выгрузка табличных данных в файлы: CSV и XLSX.

Раньше CSV-ответ собирался вручную в трёх местах (портал, пользователи,
дашборд) с разными разделителями. Здесь — один помощник: CSV в формате,
который открывает русский Excel (разделитель «;» + BOM), и XLSX на openpyxl
с закреплённой шапкой, автофильтром и шириной колонок по содержимому.

Модуль не знает про модели: на вход — заголовки и строки, на выход — готовый
ответ Flask. Права и отбор данных остаются на стороне маршрута.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from urllib.parse import quote

from flask import current_app
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

XLSX_MIMETYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Ширина колонки в символах: узкая шапка не должна сжимать таблицу,
# а очень длинный текст не должен разносить лист.
MIN_WIDTH = 10
MAX_WIDTH = 60


def _content_disposition(file_name: str) -> str:
    """Заголовок скачивания: ASCII-имя как раньше + UTF-8 вариант для кириллицы."""
    ascii_name = file_name.encode("ascii", "ignore").decode("ascii") or "export"
    quoted = quote(file_name, safe="")
    return f"attachment; filename={ascii_name}; filename*=UTF-8''{quoted}"


def _cell(value):
    """Значение для ячейки XLSX: даты и числа остаются типами, остальное — текст."""
    if value is None or isinstance(value, (str, int, float, bool, dt.date, dt.datetime, dt.time)):
        return value
    return str(value)


def as_text(value) -> str:
    """Значение для текстовых представлений: даты — ДД.ММ.ГГГГ, None — пусто.

    Общий помощник для CSV и печатных форм (v1.6.1): на бумаге дата в том же
    виде, что и в выгрузке. Целые числа, пришедшие из Float-колонок (ядра,
    память), печатаются без «.0» — так же, как их показывает таблица портала.
    """
    if value is None:
        return ""
    if isinstance(value, (dt.date, dt.datetime)):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# Старое внутреннее имя — оставлено для совместимости вызовов внутри модуля.
_as_text = as_text


def csv_response(rows, headers, file_name: str, delimiter: str = ";"):
    """CSV-файл: разделитель «;» и BOM, чтобы Excel не ломал кириллицу."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter)
    writer.writerow(list(headers))
    for row in rows:
        writer.writerow([_as_text(value) for value in row])
    data = "\ufeff" + buf.getvalue()
    return current_app.response_class(
        data,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": _content_disposition(file_name),
            "Cache-Control": "no-store",
        },
    )


def xlsx_response(rows, headers, file_name: str, sheet_title: str = "Выгрузка"):
    """XLSX-файл: шапка закреплена, включён автофильтр, колонки по содержимому."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = (sheet_title or "Выгрузка")[:31]

    headers = list(headers)
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    # Ширина считается по уже записанным строкам, чтобы не обходить данные дважды.
    widths = [len(str(header)) for header in headers]
    for row in rows:
        values = [_cell(value) for value in row]
        sheet.append(values)
        for index, value in enumerate(values[:len(widths)]):
            text = "" if value is None else (value.strftime("%d.%m.%Y")
                                             if isinstance(value, (dt.date, dt.datetime))
                                             else str(value))
            widths[index] = max(widths[index], len(text))

    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = \
            max(MIN_WIDTH, min(MAX_WIDTH, width + 2))
    sheet.freeze_panes = "A2"
    if sheet.max_row >= 1 and sheet.max_column >= 1:
        sheet.auto_filter.ref = sheet.dimensions

    buffer = io.BytesIO()
    workbook.save(buffer)
    return current_app.response_class(
        buffer.getvalue(),
        mimetype=XLSX_MIMETYPE,
        headers={
            "Content-Disposition": _content_disposition(file_name),
            "Cache-Control": "no-store",
        },
    )


def export_response(rows, headers, file_name: str, fmt: str = "csv",
                    sheet_title: str = "Выгрузка"):
    """Единая точка выбора формата: 'csv' или 'xlsx'.

    Имя файла получает расширение по формату — вызывающему коду не нужно
    следить за этим самому.
    """
    fmt = (fmt or "csv").lower()
    base = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
    if fmt == "xlsx":
        return xlsx_response(rows, headers, f"{base}.xlsx", sheet_title=sheet_title)
    return csv_response(rows, headers, f"{base}.csv")

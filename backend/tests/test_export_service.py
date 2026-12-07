"""Тесты общего сервиса выгрузки (CSV и XLSX).

Сервис не знает про модели: на вход — заголовки и строки, на выход — ответ
Flask. Проверяем формат файла, а не содержимое конкретного реестра.
"""

import datetime as dt
import io

from openpyxl import load_workbook

from app.services.export_service import csv_response, export_response, xlsx_response

ROWS = [
    ["ООО «Ромашка»", 42, dt.date(2026, 12, 7), None],
    ["ИП Иванов", 7, dt.date(2026, 1, 3), "примечание"],
]
HEADERS = ["Название", "Записей", "Дата", "Примечание"]


def test_csv_разделитель_и_bom(app):
    with app.app_context():
        response = csv_response(ROWS, HEADERS, "registry.csv")
    body = response.get_data(as_text=True)
    assert body.startswith("\ufeff")
    assert "Название;Записей;Дата;Примечание" in body
    assert "ООО «Ромашка»;42;07.12.2026;" in body
    assert response.mimetype == "text/csv"


def test_csv_заголовок_скачивания(app):
    with app.app_context():
        response = csv_response(ROWS, HEADERS, "контрагенты.csv")
    disposition = response.headers["Content-Disposition"]
    assert disposition.startswith("attachment;")
    assert "filename=export" in disposition or "filename=" in disposition
    assert "filename*=UTF-8''" in disposition


def test_xlsx_читается_и_содержит_данные(app):
    with app.app_context():
        response = xlsx_response(ROWS, HEADERS, "registry.xlsx", sheet_title="Контрагенты")
    assert response.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    workbook = load_workbook(io.BytesIO(response.get_data()))
    sheet = workbook.active
    assert sheet.title == "Контрагенты"
    assert [cell.value for cell in sheet[1]] == HEADERS
    assert sheet["A2"].value == "ООО «Ромашка»"
    assert sheet["B2"].value == 42
    # openpyxl читает ячейку с датой как datetime с нулевым временем
    assert sheet["C2"].value == dt.datetime(2026, 12, 7)
    assert sheet["D2"].value is None
    assert sheet.freeze_panes == "A2"


def test_xlsx_заголовок_выделен_жирным(app):
    with app.app_context():
        response = xlsx_response(ROWS, HEADERS, "registry.xlsx")
    sheet = load_workbook(io.BytesIO(response.get_data())).active
    assert all(cell.font.bold for cell in sheet[1])


def test_export_response_подставляет_расширение(app):
    with app.app_context():
        csv_file = export_response(ROWS, HEADERS, "counterparties.csv", fmt="csv")
        xlsx_file = export_response(ROWS, HEADERS, "counterparties.csv", fmt="xlsx")
    assert "counterparties.csv" in csv_file.headers["Content-Disposition"]
    assert "counterparties.xlsx" in xlsx_file.headers["Content-Disposition"]


def test_пустая_выгрузка_содержит_только_шапку(app):
    with app.app_context():
        response = csv_response([], HEADERS, "empty.csv")
    lines = response.get_data(as_text=True).lstrip("\ufeff").splitlines()
    assert lines == ["Название;Записей;Дата;Примечание"]


def test_значения_неизвестного_типа_приводятся_к_строке(app):
    with app.app_context():
        response = csv_response([[{"ключ": "значение"}]], ["Поле"], "odd.csv")
    assert "ключ" in response.get_data(as_text=True)

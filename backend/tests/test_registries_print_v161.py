"""Тесты печатных форм корпоративных реестров (релиз 1.6.1).

Проверяем:
  * печать всего отфильтрованного набора: фильтр поиска и фильтр реестра;
  * печать по ids: только перечисленные записи, порядок как в выгрузке;
  * формат дат в ячейках (ДД.ММ.ГГГГ) и пустые значения;
  * права: 401 без входа, 403 для инфраструктуры без infra.view и 200
    с полномочием;
  * пустой результат (нет записей по фильтру);
  * ошибки: 400 при превышении лимита ids и при некорректном ids;
  * совпадение заголовков колонок печати с колонками выгрузки.
"""

import csv
import datetime as dt
import io

import pytest

from app.extensions import db
from app.models import Counterparty, DemoStand, MediaMention, ServerNode, SoftwareItem

from conftest import login, make_user

# Все пять реестров: контрагенты, ПО, инфраструктура, СМИ, стенды.
REGISTRY_PRINT_URLS = ("/api/counterparties/print", "/api/software/print",
                       "/api/infrastructure/print", "/api/media/print",
                       "/api/stands/print")
# Предел числа записей в одном запросе печати (как у выгрузки).
PRINT_MAX_IDS = 1000


# --- помощники ---


def _add_counterparty(name, **kwargs):
    row = Counterparty(name=name, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_software(name, **kwargs):
    row = SoftwareItem(name=name, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_server(internal_ip, **kwargs):
    row = ServerNode(internal_ip=internal_ip, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_media(url, **kwargs):
    row = MediaMention(url=url, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _add_stand(product, **kwargs):
    row = DemoStand(product=product, **kwargs)
    db.session.add(row)
    db.session.commit()
    return row


def _csv_rows(response):
    """Строки CSV-ответа: заголовок и данные, без BOM."""
    text = response.get_data(as_text=True).lstrip("\ufeff")
    return list(csv.reader(io.StringIO(text), delimiter=";"))


# --- печать всего отфильтрованного набора ---


def test_print_returns_title_columns_and_rows(client, app):
    """Печать набора: название реестра, колонки и строки записей."""
    with app.app_context():
        _add_counterparty("Контрагент-161-1", contact_person="Иванов", phone="+7 900 000-00-01")
        _add_counterparty("Контрагент-161-2", email="partner161@test.local")

    login(client)
    res = client.get("/api/counterparties/print")
    assert res.status_code == 200
    data = res.get_json()
    assert data["title"] == "Контрагенты"
    assert [column["header"] for column in data["columns"]] == [
        "Название", "Контактное лицо", "Телефон", "Электронная почта"]
    assert data["total"] == 2
    assert len(data["rows"]) == 2
    assert data["rows"][0] == ["Контрагент-161-1", "Иванов", "+7 900 000-00-01", ""]
    assert data["rows"][1] == ["Контрагент-161-2", "", "", "partner161@test.local"]


def test_print_respects_search_filter(client, app):
    """Фильтр поиска (q) ограничивает набор печати."""
    with app.app_context():
        _add_counterparty("Контрагент-161-поиск")
        _add_counterparty("Другая запись")

    login(client)
    res = client.get("/api/counterparties/print", query_string={"q": "поиск"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][0] == "Контрагент-161-поиск"
    assert data["filters"]["q"] == "поиск"


def test_print_respects_registry_filters(client, app):
    """Фильтры реестра (категория, статус, назначение, даты) учитываются."""
    with app.app_context():
        _add_software("ПО-161-совместимое", category="Совместимо", status="Новая запись")
        _add_software("ПО-161-несовместимое", category="Не совместимо", status="Новая запись")
        _add_stand("Стенд-161-свободный", status="Свободен")
        _add_stand("Стенд-161-занятый", status="Занят")
        _add_media("https://example.local/161-1", source="Издание",
                   published_at=dt.date(2024, 3, 15))
        _add_media("https://example.local/161-2", source="Издание",
                   published_at=dt.date(2024, 6, 1))

    login(client)
    res = client.get("/api/software/print", query_string={"category": "Совместимо"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][0] == "ПО-161-совместимое"
    assert data["filters"]["category"] == "Совместимо"

    res = client.get("/api/stands/print", query_string={"status": "Занят"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][0] == "Стенд-161-занятый"
    assert data["filters"]["status"] == "Занят"

    res = client.get("/api/media/print", query_string={"from": "2024-05-01"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][3] == "https://example.local/161-2"
    assert data["filters"]["from"] == "2024-05-01"


def test_print_respects_counterparties_contacts_filter(client, app):
    """Особый фильтр контрагентов (только с контактами) работает и при печати."""
    with app.app_context():
        _add_counterparty("Контрагент-161-с-контактом", phone="+7 900 000-00-02")
        _add_counterparty("Контрагент-161-без-контактов")

    login(client)
    res = client.get("/api/counterparties/print", query_string={"hasContacts": "1"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][0] == "Контрагент-161-с-контактом"


def test_print_uses_registry_sorting(client, app):
    """Порядок строк печати — как сортировка реестра (по умолчанию — по названию)."""
    with app.app_context():
        _add_counterparty("Б-контрагент-161")
        _add_counterparty("А-контрагент-161")

    login(client)
    res = client.get("/api/counterparties/print")
    assert res.status_code == 200
    data = res.get_json()
    assert [row[0] for row in data["rows"]] == ["А-контрагент-161", "Б-контрагент-161"]

    res = client.get("/api/counterparties/print", query_string={"sort": "name", "dir": "desc"})
    assert res.status_code == 200
    data = res.get_json()
    assert [row[0] for row in data["rows"]] == ["Б-контрагент-161", "А-контрагент-161"]


# --- печать по выбранным записям ---


def test_print_by_ids_returns_only_selected(client, app):
    """Отбор по ids: в печать попадают только перечисленные записи."""
    with app.app_context():
        first_id = _add_counterparty("Контрагент-161-1").id
        _add_counterparty("Контрагент-161-2")

    login(client)
    res = client.get("/api/counterparties/print", query_string={"ids": f"{first_id}"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][0] == "Контрагент-161-1"


def test_print_by_ids_keeps_export_order(client, app):
    """С отбором по ids порядок строк такой же, как в выгрузке."""
    with app.app_context():
        first_id = _add_counterparty("Б-контрагент-161").id
        second_id = _add_counterparty("А-контрагент-161").id
        _add_counterparty("В-контрагент-161")

    login(client)
    export = client.get("/api/counterparties/export", query_string={"format": "csv"})
    export_rows = _csv_rows(export)[1:]

    res = client.get("/api/counterparties/print",
                     query_string={"ids": f"{first_id},{second_id}"})
    assert res.status_code == 200
    data = res.get_json()
    assert [row[0] for row in data["rows"]] == [row[0] for row in export_rows[:2]]


def test_print_by_ids_ignores_list_filters(client, app):
    """С отбором по ids печатаются именно эти записи — фильтры списка не применяются."""
    with app.app_context():
        first_id = _add_counterparty("Контрагент-161-1").id
        _add_counterparty("Контрагент-161-2", phone="+7 900 000-00-03")

    login(client)
    res = client.get("/api/counterparties/print",
                     query_string={"ids": f"{first_id}", "hasContacts": "1"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 1
    assert data["rows"][0][0] == "Контрагент-161-1"


# --- значения ячеек ---


def test_print_formats_dates_and_empty_values(client, app):
    """Даты в ячейках — ДД.ММ.ГГГГ, пустые значения — пустая строка."""
    with app.app_context():
        _add_media("https://example.local/161", title="Заголовок-161",
                   source="Издание", published_at=dt.date(2024, 3, 15))
        _add_stand("Стенд-161", status="Свободен", reserved_until=dt.date(2024, 12, 31))

    login(client)
    res = client.get("/api/media/print")
    assert res.status_code == 200
    data = res.get_json()
    assert data["rows"][0][0] == "15.03.2024"
    assert data["rows"][0][4] == ""  # комментария нет — пустая ячейка

    res = client.get("/api/stands/print")
    assert res.status_code == 200
    data = res.get_json()
    assert data["rows"][0][3] == "31.12.2024"
    assert data["rows"][0][2] == ""  # контакта нет — пустая ячейка


def test_print_rows_are_strings(client, app):
    """Все значения ячеек — строки (числа тоже): лист печатается как есть."""
    with app.app_context():
        _add_server("10.0.0.161", purpose="Веб-сервер", platform="Linux", cpu=8)

    login(client)
    res = client.get("/api/infrastructure/print")
    assert res.status_code == 200
    data = res.get_json()
    assert data["rows"][0][3] == "8"
    assert all(isinstance(cell, str) for cell in data["rows"][0])


# --- пустой результат ---


def test_print_empty_result(client, app):
    """Нет записей по фильтру — пустой лист, total = 0."""
    with app.app_context():
        _add_counterparty("Контрагент-161")

    login(client)
    res = client.get("/api/counterparties/print", query_string={"q": "несуществующий"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["total"] == 0
    assert data["rows"] == []
    assert data["columns"]


# --- права ---


def test_print_requires_login(client):
    """Без входа печатная форма недоступна."""
    for url in REGISTRY_PRINT_URLS:
        res = client.get(url)
        assert res.status_code == 401, url
        assert res.get_json()["error"] == "auth_required", url


def test_print_infrastructure_requires_infra_view(client, app):
    """Печать инфраструктуры — по полномочию infra.view."""
    with app.app_context():
        _add_server("10.0.0.161", purpose="Веб-сервер", platform="Linux")
        make_user("plain161")
        make_user("infra161", capabilities=["infra.view"])

    login(client, "plain161", "user123")
    res = client.get("/api/infrastructure/print")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"

    login(client, "infra161", "user123")
    res = client.get("/api/infrastructure/print")
    assert res.status_code == 200
    data = res.get_json()
    assert data["title"] == "Серверная инфраструктура"
    assert data["rows"][0][0] == "10.0.0.161"


def test_print_available_in_all_registries(client, app):
    """Печатная форма есть во всех пяти реестрах."""
    login(client)
    expected = {
        "/api/counterparties/print": "Контрагенты",
        "/api/software/print": "Совместимое ПО",
        "/api/media/print": "Контроль СМИ",
        "/api/stands/print": "Демо-стенды",
    }
    for url, title in expected.items():
        res = client.get(url)
        assert res.status_code == 200, url
        assert res.get_json()["title"] == title, url


# --- ошибки запроса ---


def test_print_rejects_malformed_ids(client):
    """Некорректный список ids — 400."""
    login(client)
    res = client.get("/api/counterparties/print", query_string={"ids": "1,abc"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"
    assert res.get_json()["message"]


def test_print_rejects_too_many_ids(client):
    """Слишком длинный список ids — 400 (лимит как у выгрузки)."""
    login(client)
    ids = ",".join(str(index) for index in range(1, PRINT_MAX_IDS + 2))
    res = client.get("/api/counterparties/print", query_string={"ids": ids})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"
    assert "не больше" in res.get_json()["message"]


# --- совпадение с выгрузкой ---


def test_print_columns_match_export_headers(client, app):
    """Заголовки колонок печати совпадают с колонками выгрузки."""
    with app.app_context():
        _add_counterparty("Контрагент-161")
        _add_software("ПО-161", category="Совместимо", status="Новая запись")
        _add_media("https://example.local/161", source="Издание")
        _add_stand("Стенд-161", status="Свободен")

    login(client)
    pairs = (
        ("/api/counterparties", "counterparties"),
        ("/api/software", "software"),
        ("/api/media", "media"),
        ("/api/stands", "stands"),
    )
    for base, name in pairs:
        export = client.get(f"{base}/export", query_string={"format": "csv"})
        export_headers = _csv_rows(export)[0]
        res = client.get(f"{base}/print")
        assert res.status_code == 200, base
        print_headers = [column["header"] for column in res.get_json()["columns"]]
        assert print_headers == export_headers, base
        assert len(print_headers) == len(res.get_json()["rows"][0]), base

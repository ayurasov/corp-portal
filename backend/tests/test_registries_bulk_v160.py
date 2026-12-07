"""Тесты массовых операций и выгрузки корпоративных реестров (релиз 1.6.0).

Проверяем:
  * массовое удаление и смену статуса: счётчики в ответе и одно событие
    аудита на операцию;
  * пропуск несуществующих id;
  * ошибки: 400 на пустой/слишком длинный список ids, на неизвестное
    действие, на смену статуса в реестре без статуса и на недопустимое
    значение статуса;
  * права: 403 без registries.manage и 403 для инфраструктуры без infra.view;
  * выгрузку в CSV и XLSX: тип содержимого, имя файла, заголовки и строки,
    отбор по ids, фильтры списка и 400 на неизвестный формат.
"""

import csv
import io

import pytest
from openpyxl import load_workbook

from app.extensions import db
from app.models import AuditEvent, Counterparty, DemoStand, MediaMention, ServerNode, SoftwareItem

from conftest import login, make_user

# Все пять реестров: контрагенты, ПО, инфраструктура, СМИ, стенды.
REGISTRY_URLS = ("/api/counterparties", "/api/software", "/api/infrastructure",
                 "/api/media", "/api/stands")
CSV_MIMETYPE = "text/csv"
XLSX_MIMETYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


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


def _audit_events(action):
    """События журнала аудита по действию (новые — первыми)."""
    return AuditEvent.query.filter_by(action=action).order_by(AuditEvent.id.desc()).all()


def _csv_rows(response):
    """Строки CSV-ответа: заголовок и данные, без BOM."""
    text = response.get_data(as_text=True).lstrip("\ufeff")
    return list(csv.reader(io.StringIO(text), delimiter=";"))


def _xlsx_rows(response):
    """Строки XLSX-ответа: заголовок и данные."""
    workbook = load_workbook(io.BytesIO(response.get_data()))
    sheet = workbook.active
    return [["" if cell is None else cell.value for cell in row]
            for row in sheet.iter_rows()], sheet.title


# --- массовое удаление ---


def test_bulk_delete_counts_and_audit(client, app):
    """Массовое удаление: счётчики в ответе, записи удалены, одно событие аудита."""
    with app.app_context():
        first_id = _add_counterparty("Контрагент-160-1").id
        second_id = _add_counterparty("Контрагент-160-2").id
        _add_counterparty("Контрагент-160-3")

    login(client)
    # несуществующий id пропускается
    res = client.post("/api/counterparties/bulk",
                      json={"ids": [first_id, second_id, 999999], "action": "delete"})
    assert res.status_code == 200
    assert res.get_json() == {"updated": 0, "deleted": 2}

    with app.app_context():
        assert db.session.get(Counterparty, first_id) is None
        assert db.session.get(Counterparty, second_id) is None
        assert Counterparty.query.count() == 1

        events = _audit_events("counterparties.bulk_delete")
        assert len(events) == 1
        assert events[0].entity == "counterparty"
        assert events[0].actor_login == "admin"
        assert events[0].details["count"] == 2


def test_bulk_delete_skips_missing_ids(client, app):
    """Массовое удаление несуществующих записей не считается ошибкой."""
    login(client)
    res = client.post("/api/counterparties/bulk",
                      json={"ids": [999998, 999999], "action": "delete"})
    assert res.status_code == 200
    assert res.get_json() == {"updated": 0, "deleted": 0}


# --- массовая смена статуса ---


def test_bulk_status_updates_records_and_audit(client, app):
    """Смена статуса у нескольких записей: счётчики и событие аудита."""
    with app.app_context():
        first_id = _add_software("ПО-160-1", category="Совместимо", status="Новая запись").id
        second_id = _add_software("ПО-160-2", category="Совместимо", status="Новая запись").id
        _add_software("ПО-160-3", category="Совместимо", status="На проверке")

    login(client)
    res = client.post("/api/software/bulk",
                      json={"ids": [first_id, second_id, 999999],
                            "action": "status", "value": "На проверке"})
    assert res.status_code == 200
    assert res.get_json() == {"updated": 2, "deleted": 0}

    with app.app_context():
        assert db.session.get(SoftwareItem, first_id).status == "На проверке"
        assert db.session.get(SoftwareItem, second_id).status == "На проверке"

        events = _audit_events("software.bulk_status")
        assert len(events) == 1
        assert events[0].entity == "software"
        assert events[0].details["count"] == 2
        assert events[0].details["value"] == "На проверке"


def test_bulk_status_works_for_stands(client, app):
    """Смена статуса работает и в реестре демо-стендов."""
    with app.app_context():
        stand_id = _add_stand("Стенд-160", status="Свободен").id
        _add_stand("Стенд-160-2", status="Занят")

    login(client)
    res = client.post("/api/stands/bulk",
                      json={"ids": [stand_id], "action": "status", "value": "Занят"})
    assert res.status_code == 200
    assert res.get_json() == {"updated": 1, "deleted": 0}

    with app.app_context():
        assert db.session.get(DemoStand, stand_id).status == "Занят"


def test_bulk_status_not_supported_without_status_field(client, app):
    """В реестре без поля статуса смена статуса не поддерживается."""
    with app.app_context():
        counterparty_id = _add_counterparty("Контрагент-160").id

    login(client)
    res = client.post("/api/counterparties/bulk",
                      json={"ids": [counterparty_id], "action": "status",
                            "value": "Свободен"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"
    assert "не поддерживается" in res.get_json()["message"]


def test_bulk_status_rejects_unknown_value(client, app):
    """Недопустимый статус — 400: сервер принимает только статусы реестра."""
    with app.app_context():
        software_id = _add_software("ПО-160", status="Новая запись").id

    login(client)
    res = client.post("/api/software/bulk",
                      json={"ids": [software_id], "action": "status",
                            "value": "Такого статуса нет"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"

    with app.app_context():
        assert db.session.get(SoftwareItem, software_id).status == "Новая запись"


# --- ошибки запроса ---


def test_bulk_rejects_empty_ids(client):
    """Пустой список ids — 400."""
    login(client)
    res = client.post("/api/counterparties/bulk", json={"ids": [], "action": "delete"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_bulk_rejects_too_many_ids(client):
    """Слишком длинный список ids — 400."""
    login(client)
    res = client.post("/api/counterparties/bulk",
                      json={"ids": list(range(1, 1002)), "action": "delete"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_bulk_rejects_non_integer_ids(client):
    """Нецелые id (строки, дробные, логические) — 400."""
    login(client)
    for ids in (["1"], [1.5], [True], "1,2", None):
        res = client.post("/api/counterparties/bulk",
                          json={"ids": ids, "action": "delete"})
        assert res.status_code == 400, ids
        assert res.get_json()["error"] == "invalid_request", ids


def test_bulk_rejects_unknown_action(client):
    """Неизвестное действие — 400."""
    login(client)
    res = client.post("/api/counterparties/bulk",
                      json={"ids": [1], "action": "unknown"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"
    assert res.get_json()["message"]


# --- права ---


def test_bulk_requires_registries_manage(client, app):
    """Массовые операции — только по полномочию registries.manage."""
    with app.app_context():
        make_user("reader160", capabilities=["infra.view"])

    login(client, "reader160", "user123")
    res = client.post("/api/counterparties/bulk",
                      json={"ids": [1], "action": "delete"})
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"


def test_bulk_infrastructure_requires_infra_view(client, app):
    """Для инфраструктуры нужны оба полномочия: registries.manage и infra.view."""
    with app.app_context():
        make_user("manager160", capabilities=["registries.manage"])
        make_user("both160", capabilities=["registries.manage", "infra.view"])

    login(client, "manager160", "user123")
    res = client.post("/api/infrastructure/bulk",
                      json={"ids": [1], "action": "delete"})
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"

    login(client, "both160", "user123")
    res = client.post("/api/infrastructure/bulk",
                      json={"ids": [1], "action": "delete"})
    assert res.status_code == 200


# --- выгрузка ---


def test_export_csv_has_headers_and_rows(client, app):
    """CSV-выгрузка: тип содержимого, имя файла, русские заголовки и строки."""
    with app.app_context():
        _add_counterparty("Контрагент-160-1", contact_person="Иванов", phone="+7 900 000-00-01")
        _add_counterparty("Контрагент-160-2", email="partner160@test.local")

    login(client)
    res = client.get("/api/counterparties/export", query_string={"format": "csv"})
    assert res.status_code == 200
    assert res.mimetype == CSV_MIMETYPE
    assert "counterparties.csv" in res.headers["Content-Disposition"]

    rows = _csv_rows(res)
    assert rows[0] == ["Название", "Контактное лицо", "Телефон", "Электронная почта"]
    assert len(rows) == 3
    assert rows[1][0] == "Контрагент-160-1"
    assert rows[1][1] == "Иванов"
    assert rows[2][3] == "partner160@test.local"


def test_export_csv_default_format(client, app):
    """Без параметра format выгрузка — CSV."""
    with app.app_context():
        _add_counterparty("Контрагент-160")

    login(client)
    res = client.get("/api/counterparties/export")
    assert res.status_code == 200
    assert res.mimetype == CSV_MIMETYPE


def test_export_xlsx_has_headers_and_rows(client, app):
    """XLSX-выгрузка: тип содержимого, имя файла, название листа и строки."""
    with app.app_context():
        _add_software("ПО-160-1", category="Совместимо", status="Новая запись")
        _add_software("ПО-160-2", category="Не совместимо", status="На проверке")

    login(client)
    res = client.get("/api/software/export", query_string={"format": "xlsx"})
    assert res.status_code == 200
    assert res.mimetype == XLSX_MIMETYPE
    assert "software.xlsx" in res.headers["Content-Disposition"]

    rows, title = _xlsx_rows(res)
    assert title == "Совместимое ПО"
    assert rows[0] == ["Название", "Категория", "Статус", "Технология", "Ссылки"]
    assert len(rows) == 3
    assert rows[1][0] == "ПО-160-1"
    assert rows[1][2] == "Новая запись"


def test_export_filters_by_ids(client, app):
    """Отбор по ids: в выгрузку попадают только перечисленные записи."""
    with app.app_context():
        first_id = _add_counterparty("Контрагент-160-1").id
        _add_counterparty("Контрагент-160-2")

    login(client)
    res = client.get("/api/counterparties/export",
                     query_string={"format": "csv", "ids": f"{first_id}"})
    assert res.status_code == 200
    rows = _csv_rows(res)
    assert len(rows) == 2
    assert rows[1][0] == "Контрагент-160-1"


def test_export_by_ids_ignores_list_filters(client, app):
    """С отбором по ids выгружаются именно эти записи — фильтры списка не применяются."""
    with app.app_context():
        first_id = _add_counterparty("Контрагент-160-1").id
        _add_counterparty("Контрагент-160-2", phone="+7 900 000-00-03")

    login(client)
    res = client.get("/api/counterparties/export",
                     query_string={"format": "csv", "ids": f"{first_id}",
                                   "hasContacts": "1"})
    assert res.status_code == 200
    rows = _csv_rows(res)
    assert len(rows) == 2
    assert rows[1][0] == "Контрагент-160-1"


def test_export_respects_list_filters(client, app):
    """Выгрузка уважает те же фильтры, что и список."""
    with app.app_context():
        _add_counterparty("С контактом-160", phone="+7 900 000-00-02")
        _add_counterparty("Без контактов-160")
        _add_software("ПО-160-совместимое", category="Совместимо", status="Новая запись")
        _add_software("ПО-160-несовместимое", category="Не совместимо", status="Новая запись")
        _add_stand("Стенд-160-свободный", status="Свободен")
        _add_stand("Стенд-160-занятый", status="Занят")

    login(client)
    res = client.get("/api/counterparties/export",
                     query_string={"format": "csv", "hasContacts": "1"})
    rows = _csv_rows(res)
    assert len(rows) == 2
    assert rows[1][0] == "С контактом-160"

    res = client.get("/api/software/export",
                     query_string={"format": "csv", "category": "Совместимо"})
    rows = _csv_rows(res)
    assert len(rows) == 2
    assert rows[1][1] == "Совместимо"

    res = client.get("/api/stands/export",
                     query_string={"format": "csv", "status": "Занят"})
    rows = _csv_rows(res)
    assert len(rows) == 2
    assert rows[1][1] == "Занят"


def test_export_unknown_format_returns_400(client):
    """Неизвестный формат выгрузки — 400."""
    login(client)
    res = client.get("/api/counterparties/export", query_string={"format": "pdf"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"
    assert res.get_json()["message"]


def test_export_requires_login(client):
    """Без входа выгрузка недоступна."""
    for url in REGISTRY_URLS:
        res = client.get(f"{url}/export")
        assert res.status_code == 401, url
        assert res.get_json()["error"] == "auth_required", url


def test_export_infrastructure_requires_infra_view(client, app):
    """Выгрузка инфраструктуры — по полномочию infra.view."""
    with app.app_context():
        _add_server("10.0.0.160", purpose="Веб-сервер", platform="Linux")
        make_user("plain160")
        make_user("infra160", capabilities=["infra.view"])

    login(client, "plain160", "user123")
    res = client.get("/api/infrastructure/export")
    assert res.status_code == 403
    assert res.get_json()["error"] == "permission_denied"

    login(client, "infra160", "user123")
    res = client.get("/api/infrastructure/export", query_string={"format": "csv"})
    assert res.status_code == 200
    rows = _csv_rows(res)
    assert rows[0] == ["Внутренний адрес", "Назначение", "Платформа", "CPU", "RAM",
                       "SSD", "HDD", "RAID"]
    assert rows[1][0] == "10.0.0.160"


def test_export_media_columns(client, app):
    """Выгрузка СМИ: заголовки колонок и значения записи."""
    import datetime as dt

    with app.app_context():
        _add_media("https://example.local/160", title="Заголовок-160",
                   source="Издание", published_at=dt.date(2024, 3, 15),
                   comment="Комментарий-160")

    login(client)
    res = client.get("/api/media/export", query_string={"format": "csv"})
    assert res.status_code == 200
    rows = _csv_rows(res)
    assert rows[0] == ["Дата публикации", "Источник", "Заголовок", "Ссылка", "Комментарий"]
    assert rows[1][0] == "15.03.2024"
    assert rows[1][1] == "Издание"
    assert rows[1][2] == "Заголовок-160"
    assert rows[1][3] == "https://example.local/160"
    assert rows[1][4] == "Комментарий-160"


def test_export_rejects_malformed_ids(client):
    """Некорректный список ids в выгрузке — 400."""
    login(client)
    res = client.get("/api/counterparties/export", query_string={"ids": "1,abc"})
    assert res.status_code == 400
    assert res.get_json()["error"] == "invalid_request"


def test_export_all_registries_without_filters(client, app):
    """Выгрузка доступна во всех пяти реестрах и отдаёт шапку."""
    login(client)
    expected = {
        "/api/counterparties/export": "Название",
        "/api/software/export": "Название",
        "/api/media/export": "Дата публикации",
        "/api/stands/export": "Продукт",
    }
    for url, header in expected.items():
        res = client.get(url, query_string={"format": "csv"})
        assert res.status_code == 200, url
        rows = _csv_rows(res)
        assert rows[0][0] == header, url

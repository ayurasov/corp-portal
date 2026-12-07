"""Импорт корпоративных реестров компании: разбор, идемпотентность, отчёт.

Проверяем на временных JSON-выгрузках (tmp_path):
  * создание записей во всех пяти реестрах;
  * идемпотентность: повторный импорт не создаёт дублей;
  * обновление записи, когда поле источника изменилось;
  * разбор поля «URL» у упоминаний в СМИ (url/source/title);
  * разбор чисел (CPU/RAM/SSD/HDD) и дат;
  * --dry-run ничего не пишет в БД;
  * пропуск записей без URL.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.models import (  # noqa: E402
    Counterparty,
    DemoStand,
    MediaMention,
    ServerNode,
    SoftwareItem,
)
from scripts import import_registries  # noqa: E402

COUNTERPARTIES = [
    {"ID": "101", "Title": "  ООО «Ромашка»  ",
     "WorkPhone": "8 (831) 466-95-81", "Email": "info@romashka.ru"},
    {"ID": "102", "Title": "АО \"Восход\"", "FirstName": "Иванов Иван",
     "WorkPhone": "-"},
    {"ID": "103", "Title": "ПАО \"Заря\"", "Company": "Ганяева Наталия",
     "WorkPhone": "8 (4922) 54-24-05", "Email": "info@zarya.ru"},
]

SOFTWARE = [
    {"ID": "29", "Клас": "Антивирусы", "Назв": "Dr.Web", "Стат": "Совместимо",
     "Ссыл": "https://www.drweb.ru/, https://www.drweb.ru/", "Техн": "Есть",
     "Доп.": "Проверено на стенде", "Title": "Последняя",
     "Created Date": "2020-01-30 12:15:02"},
    {"ID": "168", "Клас": "Архиваторы", "Назв": "7zip", "Стат": "Совместимо",
     "Техн": "Нет", "Доп.": "Работает только через командную строку",
     "Title": "-", "Created Date": "2021-11-29 16:36:32"},
    {"ID": "21", "Клас": "Браузеры", "Назв": "Спутник",
     "Стат": "Частично совместимо (есть ограничения)",
     "Ссыл": "https://www.sputnik.ru/", "Вари": "До версии 2.0", "Верс": "2.0",
     "Title": "Последняя", "Created Date": "2020-01-30 12:08:46"},
]

INFRASTRUCTURE = [
    {"ID": "1", "Title": "10.100.0.4", "Внеш": "95.79.46.147",
     "Плат": "Windows Server 2016 Datacenter", "Конф": "Intel i7 6800k, 96 Gb RAM",
     "RAID Кон": "Нет", "CPU": "6.00000000000000", "RAM": "96.0000000000000",
     "SSD": "2120.00000000000", "HDD": None, "Назн": "1C", "VMs": "1c, storageserver",
     "Прое": "Проект А", "Комм": "Физически выключен", "Пров": "проверен",
     "Created Date": "2024-10-29 11:55:02"},
    {"ID": "2", "Title": "10.100.0.5", "Плат": "Windows Server 2019",
     "CPU": "4.00000000000000", "RAM": "32.0000000000000",
     "HDD": "1500.00000000000", "Назн": "1CCRM", "VMs": "-",
     "Created Date": "2024-10-29 11:55:26"},
    {"ID": "3", "Title": "10.100.1.5", "CPU": "мусор", "RAM": "",
     "HDD": "0.000000000000", "Назн": "Инфра", "Created Date": "2024-10-29 11:55:28"},
]

MEDIA = [
    {"ID": "1",
     "URL": "https://www.gazeta.ru/tech/2019/09/05_a_12629911.shtml, "
            "Газета.ru - Бросается в глаза идентичное визуальное оформление",
     "URLwMenu": "https://www.gazeta.ru/tech/2019/09/05_a_12629911.shtml",
     "Дата": "2019-09-06 00:00:00", "Comments": "Новость-оригинал"},
    {"ID": "2",
     "URL": "https://www.cnews.ru/news/top/2019-11-21, "
            "Cnews_Из Реестра российского ПО изгнали офисный пакет",
     "Дата": "2019-11-21 00:00:00"},
    # запись без ссылки — пропускается
    {"ID": "43", "Дата": "2019-09-06 00:00:00"},
]

STANDS = [
    {"ID": "1", "Title": "АльтерОфис Веб",
     "Стен": "https://demo04-web2025.alteroffice.ru/",
     "URL дем_": "https://demo04-web2025.alteroffice.ru/", "Стат": "Занят",
     "Конт": "Орлов Демо РГ", "Дата": "2027-05-04 00:00:00", "Данн": "5;#",
     "Created Date": "2025-11-12 07:42:30"},
    {"ID": "3", "Title": "АльтерОфис Веб", "Стен": "https://demo02-web2025.alteroffice.ru/",
     "Стат": "Свободен", "Дата": None, "Created Date": "2025-11-12 14:27:54"},
    # пустой «Стен» — берётся запасной «URL дем_»
    {"ID": "10", "Title": "АльтерОфис + АльтерОС", "Стен": "",
     "URL дем_": "https://demo10.alteroffice.ru/", "Стат": "Свободен",
     "Created Date": "2025-11-20 07:43:32"},
]

SOURCES = {
    "parsed_list12_contractors.json": COUNTERPARTIES,
    "parsed_list2_software.json": SOFTWARE,
    "parsed_list42_infrastructure.json": INFRASTRUCTURE,
    "parsed_list7_media.json": MEDIA,
    "parsed_list67_stands.json": STANDS,
}


@pytest.fixture()
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "AUTO_CREATE": True,
        "SECRET_KEY": "test-secret-key",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "SESSION_TYPE": "filesystem",
        "SESSION_FILE_DIR": str(tmp_path / "sessions"),
        "PHOTOS_DIR": str(tmp_path / "photos"),
        "WTF_CSRF_ENABLED": False,
        "LOGIN_RATE_LIMIT": "100 per minute",
    })
    yield app


def write_sources(tmp_path, name, rows):
    """Кладёт выгрузку реестра во временный каталог."""
    (tmp_path / name).write_text(
        json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return str(tmp_path)


def write_all(tmp_path):
    for name, rows in SOURCES.items():
        (tmp_path / name).write_text(
            json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return str(tmp_path)


def do_import(app, directory, dry_run=False, only=None):
    with app.app_context():
        return import_registries.run_import(app, directory, dry_run=dry_run,
                                            only=only)


def test_creates_records_in_all_registries(app, tmp_path):
    directory = write_all(tmp_path)
    report = do_import(app, directory)

    assert report["counterparties"]["created"] == 3
    assert report["software"]["created"] == 3
    assert report["infrastructure"]["created"] == 3
    assert report["media"]["created"] == 2
    assert report["stands"]["created"] == 3

    with app.app_context():
        assert Counterparty.query.count() == 3
        assert SoftwareItem.query.count() == 3
        assert ServerNode.query.count() == 3
        assert MediaMention.query.count() == 2
        assert DemoStand.query.count() == 3


def test_counterparty_fields(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)

    with app.app_context():
        first = Counterparty.query.filter_by(source_id="101").first()
        assert first.name == "ООО «Ромашка»", "пробелы схлопываются"
        assert first.phone == "8 (831) 466-95-81"
        assert first.email == "info@romashka.ru"

        second = Counterparty.query.filter_by(source_id="102").first()
        assert second.contact_person == "Иванов Иван", "FirstName как контакт"
        assert second.phone is None, "«-» — пустое значение"

        third = Counterparty.query.filter_by(source_id="103").first()
        assert third.contact_person == "Ганяева Наталия", "Company важнее FirstName"


def test_software_fields(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)

    with app.app_context():
        item = SoftwareItem.query.filter_by(source_id="29").first()
        assert item.name == "Dr.Web"
        assert item.category == "Антивирусы"
        assert item.status == "Совместимо"
        assert item.technology == "Есть"
        assert item.links == "https://www.drweb.ru/, https://www.drweb.ru/"
        assert item.notes == "Проверено на стенде"
        assert item.title == "Последняя"
        assert item.source_created_at.year == 2020
        assert item.source_created_at.month == 1
        assert item.source_created_at.day == 30

        archive = SoftwareItem.query.filter_by(source_id="168").first()
        assert archive.title is None, "«-» — пустое значение"
        assert archive.links is None


def test_infrastructure_numbers_and_dates(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)

    with app.app_context():
        node = ServerNode.query.filter_by(source_id="1").first()
        assert node.internal_ip == "10.100.0.4"
        assert node.external_ip == "95.79.46.147"
        assert node.platform == "Windows Server 2016 Datacenter"
        assert node.cpu == 6.0
        assert node.ram == 96.0
        assert node.ssd == 2120.0
        assert node.hdd is None
        assert node.raid_config == "Нет"
        assert node.purpose == "1C"
        assert node.vms == "1c, storageserver"
        assert node.project == "Проект А"
        assert node.comment == "Физически выключен"
        assert node.check_note == "проверен"
        assert node.source_created_at.year == 2024
        assert node.source_created_at.hour == 11

        second = ServerNode.query.filter_by(source_id="2").first()
        assert second.hdd == 1500.0
        assert second.vms is None, "«-» — пустое значение"

        broken = ServerNode.query.filter_by(source_id="3").first()
        assert broken.cpu is None, "мусорное значение — не число"
        assert broken.ram is None
        assert broken.hdd is None, "нулевой маркер SharePoint — пустое значение"


def test_media_url_is_split_into_url_source_title(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)

    with app.app_context():
        item = MediaMention.query.filter_by(source_id="1").first()
        assert item.url == "https://www.gazeta.ru/tech/2019/09/05_a_12629911.shtml"
        assert item.source == "Газета.ru"
        assert item.title == "Бросается в глаза идентичное визуальное оформление"
        assert item.published_at.year == 2019
        assert item.published_at.month == 9
        assert item.published_at.day == 6
        assert item.comment == "Новость-оригинал"

        plain = MediaMention.query.filter_by(source_id="2").first()
        assert plain.url == "https://www.cnews.ru/news/top/2019-11-21"
        assert plain.source is None, "без « - » издание не определяется"
        assert plain.title == "Cnews_Из Реестра российского ПО изгнали офисный пакет"


def test_media_without_url_is_skipped(app, tmp_path):
    directory = write_all(tmp_path)
    report = do_import(app, directory)

    assert report["media"]["skipped"] == 1
    assert report["media"]["created"] == 2
    with app.app_context():
        assert MediaMention.query.filter_by(source_id="43").first() is None


def test_stand_fields(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)

    with app.app_context():
        stand = DemoStand.query.filter_by(source_id="1").first()
        assert stand.product == "АльтерОфис Веб"
        assert stand.url == "https://demo04-web2025.alteroffice.ru/"
        assert stand.status == "Занят"
        assert stand.contact == "Орлов Демо РГ"
        assert stand.reserved_until.year == 2027
        assert stand.reserved_until.month == 5
        assert stand.reserved_until.day == 4
        assert stand.source_created_at.year == 2025

        fallback = DemoStand.query.filter_by(source_id="10").first()
        assert fallback.url == "https://demo10.alteroffice.ru/", "берётся «URL дем_»"


def test_repeat_import_creates_no_duplicates(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)
    report = do_import(app, directory)

    for name in ("counterparties", "software", "infrastructure", "stands"):
        assert report[name]["created"] == 0, name
        assert report[name]["updated"] == 0, name
        assert report[name]["unchanged"] == 3, name
    assert report["media"]["unchanged"] == 2

    with app.app_context():
        assert Counterparty.query.count() == 3
        assert SoftwareItem.query.count() == 3
        assert ServerNode.query.count() == 3
        assert MediaMention.query.count() == 2
        assert DemoStand.query.count() == 3


def test_changed_source_field_updates_record(app, tmp_path):
    directory = write_all(tmp_path)
    do_import(app, directory)

    rows = json.loads(
        (tmp_path / "parsed_list12_contractors.json").read_text(encoding="utf-8"))
    rows[0]["Title"] = "ООО «Ромашка-2»"
    (tmp_path / "parsed_list12_contractors.json").write_text(
        json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    report = do_import(app, directory)
    assert report["counterparties"]["updated"] == 1
    assert report["counterparties"]["unchanged"] == 2
    assert report["counterparties"]["created"] == 0

    with app.app_context():
        item = Counterparty.query.filter_by(source_id="101").first()
        assert item.name == "ООО «Ромашка-2»"
        assert Counterparty.query.count() == 3, "дублей не появляется"


def test_dry_run_writes_nothing(app, tmp_path, capsys):
    directory = write_all(tmp_path)
    report = do_import(app, directory, dry_run=True)

    assert report["counterparties"]["created"] == 3
    assert report["media"]["created"] == 2

    with app.app_context():
        assert Counterparty.query.count() == 0
        assert SoftwareItem.query.count() == 0
        assert ServerNode.query.count() == 0
        assert MediaMention.query.count() == 0
        assert DemoStand.query.count() == 0

    out = capsys.readouterr().out
    assert "dry-run" in out
    assert "created=3" in out
    assert "skipped=1" in out


def test_only_imports_single_registry(app, tmp_path):
    directory = write_all(tmp_path)
    report = do_import(app, directory, only="media")

    assert set(report) == {"media"}
    with app.app_context():
        assert MediaMention.query.count() == 2
        assert Counterparty.query.count() == 0
        assert DemoStand.query.count() == 0


def test_cli_dry_run_through_main(app, tmp_path, monkeypatch, capsys):
    """Прогон через main(): отчёт печатается, в БД ничего не пишется."""
    directory = write_all(tmp_path)
    monkeypatch.setattr(import_registries, "build_app", lambda: app)

    import_registries.main(["--dir", directory, "--dry-run"])

    out = capsys.readouterr().out
    assert "counterparties" in out
    assert "created=3" in out
    assert "unchanged=0" in out
    with app.app_context():
        assert Counterparty.query.count() == 0


def test_cli_import_through_main(app, tmp_path, monkeypatch):
    directory = write_all(tmp_path)
    monkeypatch.setattr(import_registries, "build_app", lambda: app)

    import_registries.main(["--dir", directory])

    with app.app_context():
        assert Counterparty.query.count() == 3
        assert MediaMention.query.count() == 2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

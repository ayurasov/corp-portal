"""Сверка списков источника с записями портала (релиз 1.7.0).

Проверяем:

  * расхождение «в источнике больше, чем в портале» считается верно;
  * записи портала без источника попадают в «extra»;
  * ошибка по одному списку не роняет весь отчёт;
  * в отчёте есть общее число списков на источнике;
  * «не хватает» считается по выборке синхронизации, а не по всему списку;
  * сбойный запуск не подменяет размер выборки нулевым.
"""

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import CorrespondenceRecord, Duty, SyncRun  # noqa: E402
from app.sync import reconcile, sources  # noqa: E402
from app.sync.client import SourceError  # noqa: E402
from app.sync.types import STATUS_FAILED, STATUS_SUCCESS  # noqa: E402

DUTIES_LIST = sources.source_by_name("duties").list_name
EMPLOYEES_LIST = sources.source_by_name("employees").list_name
INCOMING_LIST = sources.source_by_name("correspondence.incoming").list_name
OUTGOING_LIST = sources.source_by_name("correspondence.outgoing").list_name


def _meta(item_count: int, title: str = "Обязанности") -> str:
    """Ответ GetList: описание списка."""
    return (f'<?xml version="1.0"?><soap:Body><GetListResult>'
            f'<List ID="1" Title="{title}" ItemCount="{item_count}" '
            f'BaseType="0" Hidden="false" /></GetListResult></soap:Body>')


class FakeClient:
    """Клиент источника без сети: описания списков заданы заранее."""

    def __init__(self, meta=None, collection=None, broken_list=None):
        self.meta = meta or {}
        self.collection = collection or "<root/>"
        self.broken_list = broken_list

    def list_meta(self, list_name):
        if list_name == self.broken_list:
            raise SourceError("Источник ответил HTTP 500")
        return self.meta.get(list_name, "<root/>")

    def list_collection(self):
        return self.collection


@pytest.fixture()
def portal_records(app):
    """В портале — две записи со ссылкой на источник и одна без неё.

    Возвращает ожидаемые счётчики после добавления: в базе уже есть
    демо-данные, поэтому считаем от них.
    """
    with app.app_context():
        before_total = Duty.query.count()
        before_linked = Duty.query.filter(Duty.source_id.isnot(None),
                                          Duty.source_id != "").count()
        db.session.add(Duty(source_id="1", title="Одна"))
        db.session.add(Duty(source_id="2", title="Две"))
        db.session.add(Duty(title="Заведена вручную"))
        db.session.commit()
        yield {"total": before_total + 3, "linked": before_linked + 2}


def test_source_greater_than_portal(portal_records):
    """В источнике больше записей, чем в портале: «missing» считается верно."""
    client = FakeClient(meta={DUTIES_LIST: _meta(5)})
    items = reconcile.collect(client)

    item = next(i for i in items if i["source"] == "duties")
    assert item["sourceCount"] == 5
    assert item["portalLinked"] == portal_records["linked"]
    assert item["portalTotal"] == portal_records["total"]
    assert item["missing"] == 5 - portal_records["linked"]
    assert item["extra"] == portal_records["total"] - portal_records["linked"]
    assert item["sourceTitle"] == "Обязанности"
    assert item["listName"] == DUTIES_LIST


def test_portal_extra_without_source(portal_records):
    """Записи портала без источника попадают в «extra»."""
    client = FakeClient(meta={DUTIES_LIST: _meta(2)})
    item = next(i for i in reconcile.collect(client)
                if i["source"] == "duties")
    assert item["missing"] == 2 - portal_records["linked"]
    assert item["extra"] == portal_records["total"] - portal_records["linked"]


def test_error_on_one_list_does_not_break_report(portal_records):
    """Ошибка по одному списку не роняет отчёт."""
    client = FakeClient(meta={EMPLOYEES_LIST: _meta(9, "Сотрудники")},
                         broken_list=DUTIES_LIST)
    items = reconcile.collect(client)

    assert len(items) == len(sources.SOURCES)
    broken = next(i for i in items if i["source"] == "duties")
    assert "HTTP 500" in broken["error"]
    assert broken["sourceCount"] == 0

    good = next(i for i in items if i["source"] == "employees")
    assert "error" not in good
    assert good["sourceCount"] == 9


def test_build_report_counts_source_lists(portal_records):
    """В отчёте — общее число списков на источнике."""
    collection = ("<root>"
                  "<List ID='1' Title='Обязанности' ItemCount='5' />"
                  "<List ID='2' Title='Сотрудники' ItemCount='9' />"
                  "</root>")
    report = reconcile.build_report(FakeClient(collection=collection))

    assert report["sourceLists"] == 2
    assert len(report["lists"]) == len(sources.SOURCES)


def test_build_report_survives_list_collection_error(portal_records):
    """Ошибка перечня списков не роняет отчёт."""
    class BrokenClient(FakeClient):
        def list_collection(self):
            raise SourceError("Источник ответил HTTP 500")

    report = reconcile.build_report(BrokenClient())
    assert report["sourceLists"] == 0
    assert "HTTP 500" in report["error"]
    assert len(report["lists"]) == len(sources.SOURCES)


def test_correspondence_counts_only_own_direction(app):
    """У корреспонденции входящие и исходящие считаются раздельно."""
    with app.app_context():
        db.session.add(CorrespondenceRecord(direction="incoming", source_id="1",
                                            reg_number="1",
                                            reg_date=dt.date(2026, 1, 15),
                                            correspondent="ООО «Ромашка»"))
        db.session.add(CorrespondenceRecord(direction="incoming", source_id="2",
                                            reg_number="2",
                                            reg_date=dt.date(2026, 1, 16),
                                            correspondent="ООО «Ромашка»"))
        db.session.add(CorrespondenceRecord(direction="incoming",
                                            reg_number="3",
                                            reg_date=dt.date(2026, 1, 17),
                                            correspondent="ООО «Ромашка»"))
        db.session.add(CorrespondenceRecord(direction="outgoing", source_id="3",
                                            reg_number="7",
                                            reg_date=dt.date(2026, 1, 18),
                                            correspondent="АО «Вектор»"))
        db.session.commit()

        client = FakeClient(meta={INCOMING_LIST: _meta(10, "Входящая"),
                                  OUTGOING_LIST: _meta(1, "Исходящая")})
        items = reconcile.collect(client)

        incoming = next(i for i in items if i["source"] == "correspondence.incoming")
        outgoing = next(i for i in items if i["source"] == "correspondence.outgoing")

        # по входящей — только входящие записи
        assert incoming["portalLinked"] == 2
        assert incoming["portalTotal"] == 3
        assert incoming["missing"] == 10 - 2
        assert incoming["missing"] >= 0
        assert incoming["extra"] == 1

        # по исходящей — только исходящие
        assert outgoing["portalLinked"] == 1
        assert outgoing["portalTotal"] == 1
        assert outgoing["missing"] == 0
        assert outgoing["extra"] == 0


def _run(source: str, *, fetched: int, status: str, finished: dt.datetime) -> None:
    """Завершённый запуск в журнале: источник, сколько прочитано, статус."""
    db.session.add(SyncRun(source=source, trigger="schedule", status=status,
                           fetched=fetched,
                           started_at=finished - dt.timedelta(minutes=1),
                           finished_at=finished))
    db.session.commit()


def _duties_item(client) -> dict:
    """Элемент отчёта по обязанностям."""
    return next(i for i in reconcile.collect(client) if i["source"] == "duties")


def test_missing_counted_by_fetched_not_by_list(portal_records):
    """«Не хватает» считается по выборке, а не по всему списку источника."""
    _run("duties", fetched=3, status=STATUS_SUCCESS,
         finished=dt.datetime(2026, 12, 7, 10, 0))

    item = _duties_item(FakeClient(meta={DUTIES_LIST: _meta(5)}))

    assert item["sourceCount"] == 5
    assert item["sourceFetched"] == 3
    assert item["notInView"] == 2
    assert item["missing"] == 3 - portal_records["linked"]


def test_failed_run_does_not_hide_earlier_fetched(portal_records):
    """Сбойный запуск не подменяет размер выборки нулевым."""
    _run("duties", fetched=4, status=STATUS_SUCCESS,
         finished=dt.datetime(2026, 12, 6, 10, 0))
    _run("duties", fetched=0, status=STATUS_FAILED,
         finished=dt.datetime(2026, 12, 7, 10, 0))

    item = _duties_item(FakeClient(meta={DUTIES_LIST: _meta(5)}))

    assert item["sourceFetched"] == 4
    assert item["notInView"] == 1


def test_without_runs_falls_back_to_list_count(portal_records):
    """Пока запусков не было, «не хватает» считается по всему списку."""
    item = _duties_item(FakeClient(meta={DUTIES_LIST: _meta(5)}))

    assert item["sourceFetched"] is None
    assert item["notInView"] == 0
    assert item["missing"] == 5 - portal_records["linked"]


def test_run_of_other_source_is_not_used(portal_records):
    """Запуск чужого источника размер выборки не подменяет."""
    _run("employees", fetched=117, status=STATUS_SUCCESS,
         finished=dt.datetime(2026, 12, 7, 10, 0))

    item = _duties_item(FakeClient(meta={DUTIES_LIST: _meta(5)}))

    assert item["sourceFetched"] is None
    assert item["missing"] == 5 - portal_records["linked"]

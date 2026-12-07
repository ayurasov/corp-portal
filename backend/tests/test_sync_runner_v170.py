"""Воркер синхронизации: запуск источника, очередь, плановый прогон (1.7.0).

Сеть не нужна: клиент источника подменяется, исполнители (``APPLIERS``) —
тоже. Проверяем:

  * успешный запуск источника: счётчики, статус и записи в журнале;
  * сбой источника: статус failed, понятное сообщение, откат изменений;
  * сбой одного источника не отменяет остальные;
  * разбор очереди: ручное задание выполняется и закрывается;
  * задание в очереди ждёт, если источник уже выполняется;
  * плановый прогон не создаёт запись в очереди и не дублирует источник;
  * сверка кладёт отчёт в details запуска.
"""

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import Duty, SyncChange, SyncRun  # noqa: E402
from app.sync import journal, runner, sources  # noqa: E402
from app.sync.client import SourceError  # noqa: E402
from app.sync.types import (ACTION_CREATED, ACTION_UPDATED, STATUS_FAILED,
                            STATUS_QUEUED, STATUS_RUNNING, STATUS_SUCCESS,
                            TRIGGER_MANUAL, ApplyResult, Change)  # noqa: E402

ITEMS_XML = ("<?xml version='1.0'?><root>"
             "<z:row ows_ID='1' ows_Title='Первая' />"
             "<z:row ows_ID='2' ows_Title='Вторая' />"
             "</root>")


class FakeClient:
    """Клиент источника без сети: ответы заданы заранее."""

    def __init__(self, items: str = ITEMS_XML, meta=None, collection=None,
                 error=None):
        self.items = items
        self.meta = meta or {}
        self.collection = collection or "<root/>"
        self.error = error
        self.calls: list[tuple] = []

    def list_items(self, list_name, row_limit=1000):
        self.calls.append(("items", list_name, row_limit))
        if self.error is not None:
            raise self.error
        return self.items

    def list_meta(self, list_name):
        self.calls.append(("meta", list_name))
        if self.error is not None:
            raise self.error
        return self.meta.get(list_name, "<root/>")

    def list_collection(self):
        self.calls.append(("collection",))
        if self.error is not None:
            raise self.error
        return self.collection


def _fake_applier(spec, rows):
    """Простой исполнитель: одна запись создана, одна обновлена."""
    result = ApplyResult(fetched=len(rows))
    result.add(Change(ACTION_CREATED, source_id="1", entity=spec.entity,
                      summary="создана"))
    result.add(Change(ACTION_UPDATED, source_id="2", entity=spec.entity,
                      summary="обновлена"))
    return result


@pytest.fixture()
def appliers(monkeypatch):
    """Подменить исполнителей на простые функции."""
    table = {spec.name: _fake_applier for spec in sources.SOURCES}
    monkeypatch.setattr(sources, "APPLIERS", table)
    return table


# --- запуск источника -----------------------------------------------------------


def test_run_source_success(app, appliers):
    """Успешный запуск: счётчики, статус success и записи в журнале."""
    with app.app_context():
        spec = sources.source_by_name("duties")
        run = runner.run_source(FakeClient(), spec)

        assert run.status == STATUS_SUCCESS
        assert run.source == "duties"
        assert run.fetched == 2
        assert run.created == 1
        assert run.updated == 1
        assert run.unchanged == 0
        assert run.conflicts == 0
        assert run.errors == 0
        assert "создано 1" in run.message

        changes = SyncChange.query.filter_by(run_id=run.id).all()
        assert len(changes) == 2
        assert {c.action for c in changes} == {ACTION_CREATED, ACTION_UPDATED}
        assert {c.source for c in changes} == {"duties"}


def test_run_source_uses_row_limit_of_source(app, appliers):
    """Источник читается со своим ограничением на число строк."""
    with app.app_context():
        spec = sources.source_by_name("correspondence.outgoing")
        client = FakeClient()
        runner.run_source(client, spec)
        assert ("items", spec.list_name, spec.row_limit) in client.calls


def test_run_source_failure_is_not_raised(app, appliers):
    """Ошибка источника: запуск failed с понятным сообщением."""
    with app.app_context():
        spec = sources.source_by_name("duties")
        client = FakeClient(error=SourceError("Источник ответил HTTP 500"))
        run = runner.run_source(client, spec)

        assert run.status == STATUS_FAILED
        assert "недоступен" in run.message
        assert "HTTP 500" in run.message
        assert SyncChange.query.filter_by(run_id=run.id).count() == 0


def test_failed_run_rolls_back_applied_changes(app, monkeypatch):
    """Сбой исполнителя откатывает уже сделанные изменения."""
    def _half_broken(spec, rows):
        db.session.add(Duty(source_id="1", title="Обязанность"))
        db.session.flush()
        raise RuntimeError("сбой после записи")

    table = {spec.name: _fake_applier for spec in sources.SOURCES}
    table["duties"] = _half_broken
    monkeypatch.setattr(sources, "APPLIERS", table)

    with app.app_context():
        before = Duty.query.count()
        run = runner.run_source(FakeClient(), sources.source_by_name("duties"))
        assert run.status == STATUS_FAILED
        assert "сбой после записи" in run.message
        assert Duty.query.count() == before


def test_failed_source_does_not_stop_others(app, monkeypatch):
    """Сбой одного источника не отменяет остальные."""
    def _boom(spec, rows):
        raise RuntimeError("исполнитель сломался")

    table = {spec.name: _fake_applier for spec in sources.SOURCES}
    table["duties"] = _boom
    monkeypatch.setattr(sources, "APPLIERS", table)

    with app.app_context():
        runs = runner.run_all(FakeClient())
        by_source = {run.source: run for run in runs}
        assert len(by_source) == len(sources.enabled_sources())
        assert by_source["duties"].status == STATUS_FAILED
        assert "сломался" in by_source["duties"].message
        assert by_source["employees"].status == STATUS_SUCCESS
        assert by_source["employees"].created == 1


# --- очередь ручных заданий -----------------------------------------------------


def test_process_queued_runs_manual_request(app, appliers):
    """Ручное задание из очереди выполняется и закрывается."""
    with app.app_context():
        queued = journal.request_manual_run("duties", "admin")
        assert queued.status == STATUS_QUEUED

        runs = runner.process_queued(FakeClient())

        assert len(runs) == 1
        assert runs[0].id == queued.id
        assert runs[0].status == STATUS_SUCCESS
        assert runs[0].trigger == TRIGGER_MANUAL
        assert runs[0].requested_by == "admin"
        assert db.session.get(SyncRun, queued.id).status == STATUS_SUCCESS


def test_process_queued_all_sources(app, appliers):
    """Задание «все источники»: запуск по каждому источнику и сводный."""
    with app.app_context():
        queued = journal.request_manual_run("all", "admin")
        runs = runner.process_queued(FakeClient())

        group = db.session.get(SyncRun, queued.id)
        assert group.status == STATUS_SUCCESS
        assert group.source == "all"
        assert group.created == len(sources.enabled_sources())
        assert len(runs) == len(sources.enabled_sources()) + 1


def test_queued_task_waits_while_source_is_running(app, appliers):
    """Задание ждёт в очереди, если источник уже выполняется."""
    with app.app_context():
        db.session.add(SyncRun(source="duties", trigger="schedule",
                              status=STATUS_RUNNING))
        db.session.commit()
        queued = journal.request_manual_run("duties", "admin")

        runs = runner.process_queued(FakeClient())

        assert runs == []
        assert db.session.get(SyncRun, queued.id).status == STATUS_QUEUED


def test_scheduled_run_skips_running_source(app, appliers):
    """Плановый прогон не создаёт второй запуск уже выполняющегося источника."""
    with app.app_context():
        db.session.add(SyncRun(source="duties", trigger="schedule",
                              status=STATUS_RUNNING))
        db.session.commit()

        runs = runner.run_scheduled(FakeClient(), sources=["duties"])

        assert runs == []
        assert SyncRun.query.filter_by(source="duties",
                                       trigger="schedule").count() == 1


def test_scheduled_run_creates_no_queued_record(app, appliers):
    """Плановый запуск сразу работающий — в очереди он не появляется."""
    with app.app_context():
        runs = runner.run_scheduled(FakeClient(), sources=["duties"])
        assert len(runs) == 1
        assert runs[0].status == STATUS_SUCCESS
        assert runs[0].trigger == "schedule"
        assert SyncRun.query.filter_by(status=STATUS_QUEUED).count() == 0


def test_run_once_takes_queue_first(app, appliers):
    """Один проход: сначала очередь, иначе плановый прогон."""
    with app.app_context():
        queued = journal.request_manual_run("duties", "admin")
        runs = runner.run_once(FakeClient())
        assert [run.id for run in runs] == [queued.id]
        assert db.session.get(SyncRun, queued.id).status == STATUS_SUCCESS

        # очередь пуста — идёт плановый прогон по переданным источникам
        runs = runner.run_once(FakeClient(), sources=["employees"])
        assert len(runs) == 1
        assert runs[0].source == "employees"
        assert runs[0].trigger == "schedule"


# --- зависшие запуски ------------------------------------------------------------


def test_reap_stale_runs_closes_old_and_keeps_fresh(app, appliers):
    """Зависший запуск закрывается, свежий — остаётся работать."""
    with app.app_context():
        old = SyncRun(source="duties", trigger="schedule",
                      status=STATUS_RUNNING,
                      started_at=dt.datetime.utcnow() - dt.timedelta(hours=2))
        fresh = SyncRun(source="employees", trigger="schedule",
                        status=STATUS_RUNNING,
                        started_at=dt.datetime.utcnow())
        db.session.add_all([old, fresh])
        db.session.commit()

        closed = runner.reap_stale_runs()

        assert [run.id for run in closed] == [old.id]
        assert db.session.get(SyncRun, old.id).status == STATUS_FAILED
        assert db.session.get(SyncRun, old.id).finished_at is not None
        assert "прерван" in db.session.get(SyncRun, old.id).message
        assert db.session.get(SyncRun, fresh.id).status == STATUS_RUNNING


def test_reap_stale_runs_frees_source(app, appliers):
    """После закрытия зависшего запуска источник снова доступен."""
    with app.app_context():
        db.session.add(SyncRun(source="duties", trigger="schedule",
                              status=STATUS_RUNNING,
                              started_at=dt.datetime.utcnow() - dt.timedelta(hours=2)))
        db.session.commit()

        assert runner.run_scheduled(FakeClient(), sources=["duties"]) == []

        runner.reap_stale_runs()

        runs = runner.run_scheduled(FakeClient(), sources=["duties"])
        assert len(runs) == 1
        assert runs[0].status == STATUS_SUCCESS


def test_reap_stale_runs_closes_run_without_started_at(app, appliers):
    """Запуск без времени начала тоже считается зависшим."""
    with app.app_context():
        run = SyncRun(source="duties", trigger="schedule", status=STATUS_RUNNING,
                      started_at=None)
        db.session.add(run)
        db.session.commit()

        closed = runner.reap_stale_runs()

        assert [item.id for item in closed] == [run.id]
        assert db.session.get(SyncRun, run.id).status == STATUS_FAILED


# --- сверка ----------------------------------------------------------------------


def test_run_reconcile_writes_report_into_details(app):
    """Отчёт сверки кладётся в details запуска."""
    with app.app_context():
        client = FakeClient(
            collection="<root><List ID='1' Title='Обязанности' "
                       "ItemCount='5'/></root>")
        run = runner.run_reconcile(client)

        assert run.source == "reconcile"
        assert run.status == STATUS_SUCCESS
        assert run.details["sourceLists"] == 1
        assert len(run.details["lists"]) == len(sources.SOURCES)
        item = next(i for i in run.details["lists"] if i["source"] == "duties")
        assert set(item) >= {"source", "title", "listName", "sourceTitle",
                             "sourceCount", "portalLinked", "portalTotal",
                             "missing", "extra"}

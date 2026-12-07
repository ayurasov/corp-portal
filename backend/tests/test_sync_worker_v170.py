"""Воркер синхронизации как скрипт (релиз 1.7.0).

Сеть не нужна: клиент источника подменяется. Проверяем:

  * разбор аргументов командной строки;
  * один проход (``--once``) с подменённым клиентом;
  * ``--dry-run`` ничего не меняет в БД;
  * без учётных данных — понятное сообщение и ненулевой код возврата;
  * два таймера: очередь обрабатывается на первом опросе, а плановый прогон
    ждёт своего интервала (и ручной запуск его не сбрасывает).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import Duty, SyncChange, SyncRun  # noqa: E402
from app.sync import journal, sources  # noqa: E402
from app.sync.client import CredentialsError  # noqa: E402
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_UPDATED,  # noqa: E402
                            ApplyResult, Change)
from scripts import sync_worker  # noqa: E402

ITEMS_XML = ("<?xml version='1.0'?><root>"
             "<z:row ows_ID='1' ows_Title='Первая' />"
             "<z:row ows_ID='2' ows_Title='Вторая' />"
             "</root>")


class FakeClient:
    """Клиент источника без сети: ответы заданы заранее."""

    def __init__(self, items: str = ITEMS_XML):
        self.items = items
        self.calls: list[tuple] = []

    def list_items(self, list_name, row_limit=1000):
        self.calls.append(("items", list_name, row_limit))
        return self.items

    def list_meta(self, list_name):
        self.calls.append(("meta", list_name))
        return "<root/>"

    def list_collection(self):
        self.calls.append(("collection",))
        return "<root/>"


class FakeClock:
    """Монотонные часы: время двигается только во сне."""

    def __init__(self):
        self.value = 0.0

    def now(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.value += max(0.0, float(seconds))


def _applier(spec, rows):
    """Простой исполнитель: одна запись создана."""
    result = ApplyResult(fetched=len(rows))
    result.add(Change(ACTION_CREATED, source_id="1", entity=spec.entity))
    return result


def _mixed_applier(spec, rows):
    """Исполнитель для проверки пробного режима.

    Создаёт запись портала (её не должно остаться после отката), и даёт
    совпадение, обновление и конфликт.
    """
    result = ApplyResult(fetched=len(rows))
    db.session.add(Duty(source_id="new-1", title="Новая обязанность"))
    db.session.flush()
    result.add(Change(ACTION_CREATED, source_id="new-1", entity="duty",
                      summary="Новая обязанность"))
    result.add(Change(ACTION_UPDATED, source_id="upd-1", entity="duty",
                      summary="Обновляемая обязанность"))
    result.add(Change(ACTION_CONFLICT, source_id="conf-1", entity="duty",
                      summary="Конфликтная обязанность",
                      fields={"title": ["Старое название", "Новое название"]}))
    result.unchanged = 1
    return result


@pytest.fixture()
def appliers(monkeypatch):
    """Подменить исполнителей на простые функции."""
    monkeypatch.setattr(sources, "APPLIERS",
                        {spec.name: _applier for spec in sources.SOURCES})


# --- разбор аргументов ------------------------------------------------------------


def test_parse_args_modes():
    """Режимы работы разбираются верно."""
    assert sync_worker.parse_args(["--once"]).once
    assert sync_worker.parse_args(["--watch"]).watch
    # без указаний режима — один проход
    assert sync_worker.parse_args([]).once
    assert sync_worker.parse_args(["--reconcile"]).reconcile

    args = sync_worker.parse_args(["--source", "duties", "--limit", "5",
                                    "--dry-run"])
    assert args.source == "duties"
    assert args.limit == 5
    assert args.dry_run


def test_parse_args_rejects_wrong_combinations():
    """Неверные сочетания аргументов — ошибка разбора."""
    with pytest.raises(SystemExit):
        sync_worker.parse_args(["--once", "--watch"])
    with pytest.raises(SystemExit):
        sync_worker.parse_args(["--source", "нетакого"])
    with pytest.raises(SystemExit):
        sync_worker.parse_args(["--limit", "0"])


def test_timers_read_environment(monkeypatch):
    """Таймеры берутся из переменных окружения."""
    monkeypatch.setenv("SYNC_INTERVAL_SECONDS", "1800")
    monkeypatch.setenv("SYNC_QUEUE_POLL_SECONDS", "15")
    assert sync_worker.interval_seconds() == 1800
    assert sync_worker.queue_poll_seconds() == 15


# --- один проход -----------------------------------------------------------------


def test_once_with_fake_client(app, monkeypatch, appliers):
    """Один проход с подменённым клиентом: запуск выполнен и закрыт."""
    with app.app_context():
        client = FakeClient()
        monkeypatch.setattr(sync_worker, "build_client", lambda: client)

        code = sync_worker.main(["--once", "--source", "duties"], app=app)

        assert code == 0
        runs = SyncRun.query.all()
        assert len(runs) == 1
        assert runs[0].source == "duties"
        assert runs[0].status == "success"
        assert runs[0].created == 1
        assert client.calls


def test_once_limit_limits_read_rows(app, monkeypatch, appliers):
    """--limit ограничивает число прочитанных строк."""
    with app.app_context():
        client = FakeClient()
        monkeypatch.setattr(sync_worker, "build_client", lambda: client)

        sync_worker.main(["--once", "--source", "duties", "--limit", "1"],
                         app=app)

        assert ("items", sources.source_by_name("duties").list_name, 1) \
            in client.calls


def test_dry_run_changes_nothing(app, monkeypatch, appliers):
    """--dry-run читает источник, но в базе ничего не меняет."""
    with app.app_context():
        client = FakeClient()
        monkeypatch.setattr(sync_worker, "build_client", lambda: client)

        code = sync_worker.main(["--once", "--dry-run"], app=app)

        assert code == 0
        assert client.calls, "источник должен быть прочитан"
        assert SyncRun.query.count() == 0
        assert SyncChange.query.count() == 0


def test_dry_run_previews_changes_and_rolls_back(app, monkeypatch):
    """Пробный режим показывает, что изменится, и ничего не оставляет."""
    monkeypatch.setattr(sources, "APPLIERS",
                        {spec.name: _mixed_applier for spec in sources.SOURCES})
    with app.app_context():
        before_duties = Duty.query.count()
        client = FakeClient()

        preview = sync_worker.dry_run(client, source="duties")

        # счётчики показывают, что было бы сделано
        item = preview[0]
        assert item["source"] == "duties"
        assert item["fetched"] == 2
        assert item["created"] == 1
        assert item["updated"] == 1
        assert item["unchanged"] == 1
        assert item["conflicts"] == 1
        assert item["errors"] == 0
        assert item["createdItems"] == ["Новая обязанность"]
        assert item["updatedItems"] == ["Обновляемая обязанность"]
        assert item["conflictItems"][0]["summary"] == "Конфликтная обязанность"
        assert item["conflictItems"][0]["fields"]["title"] == ["Старое название",
                                                              "Новое название"]

        # в базе ничего не осталось
        assert Duty.query.count() == before_duties
        assert SyncRun.query.count() == 0
        assert SyncChange.query.count() == 0


def test_dry_run_via_cli_leaves_no_records(app, monkeypatch):
    """Пробный режим через командную строку тоже ничего не оставляет."""
    monkeypatch.setattr(sources, "APPLIERS",
                        {spec.name: _mixed_applier for spec in sources.SOURCES})
    with app.app_context():
        before_duties = Duty.query.count()
        monkeypatch.setattr(sync_worker, "build_client", lambda: FakeClient())

        code = sync_worker.main(["--once", "--dry-run", "--source", "duties"],
                                app=app)

        assert code == 0
        assert Duty.query.count() == before_duties
        assert SyncRun.query.count() == 0
        assert SyncChange.query.count() == 0


def test_once_without_credentials(app, monkeypatch):
    """Без учётных данных — понятное сообщение и ненулевой код возврата."""
    def _boom():
        raise CredentialsError("Учётные данные источника не заданы")

    monkeypatch.setattr(sync_worker, "build_client", _boom)

    with app.app_context():
        code = sync_worker.main(["--once"], app=app)

        assert code != 0
        failed = SyncRun.query.filter_by(status="failed").all()
        assert len(failed) == 1
        assert "не заданы" in failed[0].message


# --- рабочий цикл: два таймера ---------------------------------------------------


def test_watch_processes_queue_and_waits_for_schedule(app, monkeypatch,
                                                       appliers):
    """Очередь разбирается на первом опросе, план ждёт своего интервала."""
    monkeypatch.setenv("SYNC_INTERVAL_SECONDS", "1800")
    monkeypatch.setenv("SYNC_QUEUE_POLL_SECONDS", "15")

    with app.app_context():
        clock = FakeClock()
        client = FakeClient()
        queued = journal.request_manual_run("duties", "admin")

        sync_worker.watch_loop(client_factory=lambda: client, now=clock.now,
                               sleep=clock.sleep, max_polls=2)

        # задание из очереди выполнено уже на первом опросе
        assert db.session.get(SyncRun, queued.id).status == "success"
        assert db.session.get(SyncRun, queued.id).created == 1
        # плановый прогон не выполнялся: интервал ещё не прошёл
        assert SyncRun.query.filter_by(trigger="schedule").count() == 0
        assert clock.value == 30


def test_watch_runs_schedule_when_interval_passed(app, monkeypatch, appliers):
    """Плановый прогон выполняется, когда прошёл нужный интервал."""
    monkeypatch.setenv("SYNC_INTERVAL_SECONDS", "600")
    monkeypatch.setenv("SYNC_QUEUE_POLL_SECONDS", "300")

    with app.app_context():
        clock = FakeClock()
        client = FakeClient()

        sync_worker.watch_loop(client_factory=lambda: client, now=clock.now,
                               sleep=clock.sleep, max_polls=3)

        scheduled = SyncRun.query.filter_by(trigger="schedule").all()
        assert len(scheduled) == len(sources.enabled_sources())
        assert all(run.status == "success" for run in scheduled)
        # в очереди плановый прогон не появляется
        assert SyncRun.query.filter_by(status="queued").count() == 0


def test_manual_run_does_not_reset_schedule_timer(app, monkeypatch, appliers):
    """Ручной запуск из очереди таймер планового прогона не сбрасывает."""
    monkeypatch.setenv("SYNC_INTERVAL_SECONDS", "1800")
    monkeypatch.setenv("SYNC_QUEUE_POLL_SECONDS", "300")

    with app.app_context():
        clock = FakeClock()
        client = FakeClient()
        journal.request_manual_run("duties", "admin")

        sync_worker.watch_loop(client_factory=lambda: client, now=clock.now,
                               sleep=clock.sleep, max_polls=5)

        # 1500 с прошло, а план ждёт 1800 с
        assert SyncRun.query.filter_by(trigger="schedule").count() == 0


def test_watch_survives_missing_credentials(app, monkeypatch):
    """Без учётных данных воркер не падает, а пишет failed-запуск."""
    def _boom():
        raise CredentialsError("Учётные данные источника не заданы")

    monkeypatch.setenv("SYNC_INTERVAL_SECONDS", "1800")
    monkeypatch.setenv("SYNC_QUEUE_POLL_SECONDS", "15")

    with app.app_context():
        clock = FakeClock()
        sync_worker.watch_loop(client_factory=_boom, now=clock.now,
                               sleep=clock.sleep, max_polls=2)

        failed = SyncRun.query.filter_by(status="failed").all()
        assert len(failed) == 2
        assert all("не заданы" in run.message for run in failed)

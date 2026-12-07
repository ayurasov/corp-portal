"""Уведомления о синхронизации (релиз 1.7.0).

Проверяем:

  * уведомление создаётся, когда в запуске есть изменения;
  * пустой запуск не уведомляет никого;
  * получатели — только пользователи с полномочием integrations.manage;
  * текст уведомления понятен человеку, конфликты выделены отдельно;
  * воркер вызывает уведомление по итогам запуска.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import Notification, SyncRun  # noqa: E402
from app.services import notification_service  # noqa: E402
from app.sync import runner, sources  # noqa: E402
from app.sync.types import ACTION_CREATED, ACTION_UPDATED, ApplyResult, Change  # noqa: E402

from conftest import make_user  # noqa: E402


class FakeClient:
    """Клиент источника без сети."""

    def list_items(self, list_name, row_limit=1000):
        return "<root><z:row ows_ID='1' ows_Title='Первая' /></root>"

    def list_meta(self, list_name):
        return "<root/>"

    def list_collection(self):
        return "<root/>"


def _applier(spec, rows):
    """Исполнитель: одна запись создана, одна обновлена."""
    result = ApplyResult(fetched=len(rows))
    result.add(Change(ACTION_CREATED, source_id="1", entity=spec.entity))
    result.add(Change(ACTION_UPDATED, source_id="2", entity=spec.entity))
    return result


@pytest.fixture()
def watchers(app):
    """Пользователь с полномочием «Интеграции» и обычный сотрудник.

    Контекст приложения остаётся открытым, чтобы тест работал с той же
    сессией базы.
    """
    with app.app_context():
        holder = make_user("sync_holder", capabilities=["integrations.manage"])
        plain = make_user("sync_plain")
        yield holder, plain


def _notes(user):
    return Notification.query.filter_by(user_id=user.id,
                                        type="sync.changed").all()


def test_notification_created_on_changes(watchers):
    """Запуск с изменениями: уведомление есть у получателя."""
    holder, plain = watchers
    run = SyncRun(source="duties", trigger="schedule", status="success",
                  created=3, updated=5, conflicts=0)
    db.session.add(run)
    db.session.commit()

    assert notification_service.notify_sync_result(run) >= 1

    notes = _notes(holder)
    assert len(notes) == 1
    assert notes[0].title == ("Синхронизация: "
                               "Реестр функциональных обязанностей")
    assert "Создано 3" in notes[0].body
    assert "обновлено 5" in notes[0].body
    assert notes[0].link == "/admin?tab=sync"


def test_notification_not_created_for_empty_run(watchers):
    """Пустой запуск не уведомляет никого."""
    holder, _plain = watchers
    run = SyncRun(source="duties", trigger="schedule", status="success")
    db.session.add(run)
    db.session.commit()

    assert notification_service.notify_sync_result(run) == 0
    assert _notes(holder) == []


def test_only_capability_holders_notified(watchers):
    """Уведомление получают только с полномочием integrations.manage."""
    holder, plain = watchers
    run = SyncRun(source="duties", trigger="schedule", status="success",
                  created=1)
    db.session.add(run)
    db.session.commit()

    notification_service.notify_sync_result(run)

    assert len(_notes(holder)) == 1
    assert _notes(plain) == []


def test_conflicts_mentioned_separately(watchers):
    """Конфликты выделены отдельной фразой."""
    holder, _plain = watchers
    run = SyncRun(source="duties", trigger="schedule", status="partial",
                  created=3, updated=5, conflicts=1)
    db.session.add(run)
    db.session.commit()

    notification_service.notify_sync_result(run)

    body = _notes(holder)[0].body
    assert "конфликтов 1" in body
    assert "Требуют решения: 1" in body


def test_runner_notifies_after_run(app, monkeypatch):
    """Воркер сам вызывает уведомление по итогам запуска."""
    monkeypatch.setattr(sources, "APPLIERS",
                        {spec.name: _applier for spec in sources.SOURCES})
    with app.app_context():
        holder = make_user("sync_runner_holder",
                           capabilities=["integrations.manage"])
        runner.run_source(FakeClient(), sources.source_by_name("duties"))

        assert len(_notes(holder)) == 1
        assert "Создано 1" in _notes(holder)[0].body


def test_runner_does_not_notify_on_empty_run(app, monkeypatch):
    """Запуск без изменений уведомление не создаёт."""
    def _empty(spec, rows):
        return ApplyResult(fetched=len(rows))

    monkeypatch.setattr(sources, "APPLIERS",
                        {spec.name: _empty for spec in sources.SOURCES})
    with app.app_context():
        holder = make_user("sync_runner_quiet",
                           capabilities=["integrations.manage"])
        run = runner.run_source(FakeClient(), sources.source_by_name("duties"))

        assert run.status == "success"
        assert _notes(holder) == []

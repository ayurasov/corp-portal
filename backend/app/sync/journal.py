"""Журнал синхронизации: запуски, изменения, конфликты.

Веб-приложение только читает журнал и ставит задания в очередь; пишет в него
воркер (``app/sync/runner.py``) и разрешение конфликтов из администрирования.
"""

from __future__ import annotations

import datetime as dt

from app.extensions import db
from app.models import SyncChange, SyncRun
from app.sync.conflicts import mark_synced, values_from_diff
from app.sync.sources import ENTITY_MODELS, FIELD_APPLIERS
from app.sync.types import (ACTION_CONFLICT, RESOLUTION_PORTAL,
                            RESOLUTION_SOURCE, STATUS_QUEUED, STATUS_RUNNING,
                            TRIGGER_MANUAL, TRIGGER_SCHEDULE)


def create_run(source: str, *, trigger: str = TRIGGER_SCHEDULE,
               requested_by: str | None = None) -> SyncRun:
    """Поставить запуск в очередь (или сразу создать запись о запуске)."""
    run = SyncRun(source=source, trigger=trigger, status=STATUS_QUEUED,
                  requested_by=requested_by)
    db.session.add(run)
    db.session.commit()
    return run


def queued_runs(limit: int | None = None) -> list[SyncRun]:
    """Запуски, ждущие воркера, в порядке постановки."""
    query = (SyncRun.query.filter_by(status=STATUS_QUEUED)
             .order_by(SyncRun.created_at, SyncRun.id))
    if limit is not None:
        query = query.limit(max(0, int(limit)))
    return query.all()


def mark_running(run: SyncRun) -> None:
    """Запуск взят в работу."""
    run.status = STATUS_RUNNING
    run.started_at = dt.datetime.utcnow()
    db.session.commit()


def add_changes(run: SyncRun, changes) -> None:
    """Записать изменения запуска в журнал (без коммита)."""
    for change in changes or []:
        db.session.add(SyncChange(
            run_id=run.id,
            source=change.source or run.source,
            source_id=str(change.source_id or "")[:64] or None,
            entity=change.entity,
            entity_id=change.entity_id,
            action=change.action,
            summary=(change.summary or "")[:255] or None,
            fields=change.fields,
        ))


def finish_run(run: SyncRun, status: str, *, message: str | None = None,
               details: dict | None = None, counters: dict | None = None) -> None:
    """Закрыть запуск: статус, счётчики и сообщение."""
    for name, value in (counters or {}).items():
        if hasattr(run, name):
            setattr(run, name, int(value or 0))
    run.status = status
    run.message = message
    if details is not None:
        run.details = details
    run.finished_at = dt.datetime.utcnow()
    db.session.commit()


def last_run(source: str | None = None, *, statuses=None) -> SyncRun | None:
    """Последний завершённый запуск (по источнику или вообще).

    ``statuses`` — ограничить статусами. Сверке нужен только тот запуск, из
    которого можно узнать размер выборки источника: у сбойного запуска счётчик
    «прочитано» нулевой, поэтому он ничего не говорит о самом списке.
    """
    query = SyncRun.query.filter(SyncRun.finished_at.isnot(None))
    if source:
        query = query.filter_by(source=source)
    if statuses:
        query = query.filter(SyncRun.status.in_(tuple(statuses)))
    return query.order_by(SyncRun.finished_at.desc(), SyncRun.id.desc()).first()


def unresolved_conflicts(source: str | None = None) -> list[SyncChange]:
    """Конфликты, которые ещё не разрешены."""
    query = (SyncChange.query
             .filter(SyncChange.action == ACTION_CONFLICT,
                     SyncChange.resolution.is_(None)))
    if source:
        query = query.filter_by(source=source)
    return query.order_by(SyncChange.created_at.desc(), SyncChange.id.desc()).all()


def resolve_conflict(change: SyncChange, choice: str, login: str) -> SyncChange:
    """Разрешить конфликт: взять значение источника или оставить портальное.

    «Взять из источника» — значения источника записываются в запись, и она
    помечается синхронизированной: следующий запуск расхождения не увидит.

    «Оставить портальное» — запись не трогаем и отметку синхронизации не
    ставим: она остаётся правленной в портале, а решение хранится в журнале.
    Иначе следующий запуск молча перезаписал бы портальное значение источником
    — решение человека потерялось бы без единой записи в журнале. Пока источник
    предлагает то же значение, поле из расхождения убрано
    (``conflicts.pending_conflict``); предложит новое — конфликт поднимется
    заново.
    """
    if change.action != ACTION_CONFLICT:
        raise ValueError("Это не конфликт")
    if choice not in (RESOLUTION_SOURCE, RESOLUTION_PORTAL):
        raise ValueError("Неизвестное решение: доступны source и portal")
    if change.resolution is not None:
        raise ValueError("Конфликт уже разрешён")

    record = None
    model = ENTITY_MODELS.get(change.entity)
    if model is not None and change.entity_id:
        record = db.session.get(model, change.entity_id)
    if record is None:
        raise LookupError("Запись портала не найдена")

    if choice == RESOLUTION_SOURCE:
        applier = FIELD_APPLIERS.get(change.entity)
        if applier is None:
            raise LookupError("Для этой сущности нет записи значений источника")
        applier(record, values_from_diff(change.fields))
        mark_synced(record)

    change.resolution = choice
    change.resolved_by = login
    change.resolved_at = dt.datetime.utcnow()
    db.session.commit()
    return change


# --- представления для API ---


def run_payload(run: SyncRun, *, with_changes: bool = False) -> dict:
    """Запуск в виде словаря для интерфейса."""
    payload = {
        "id": run.id,
        "source": run.source,
        "trigger": run.trigger,
        "status": run.status,
        "requestedBy": run.requested_by,
        "createdAt": run.created_at.isoformat() if run.created_at else None,
        "startedAt": run.started_at.isoformat() if run.started_at else None,
        "finishedAt": run.finished_at.isoformat() if run.finished_at else None,
        "fetched": run.fetched,
        "created": run.created,
        "updated": run.updated,
        "unchanged": run.unchanged,
        "conflicts": run.conflicts,
        "errors": run.errors,
        "message": run.message,
        "details": run.details,
    }
    if with_changes:
        payload["changes"] = [change_payload(change) for change in run.changes]
    return payload


def change_payload(change: SyncChange) -> dict:
    """Изменение в виде словаря для интерфейса."""
    return {
        "id": change.id,
        "runId": change.run_id,
        "source": change.source,
        "sourceId": change.source_id,
        "entity": change.entity,
        "entityId": change.entity_id,
        "action": change.action,
        "summary": change.summary,
        "fields": change.fields,
        "resolution": change.resolution,
        "resolvedBy": change.resolved_by,
        "resolvedAt": change.resolved_at.isoformat() if change.resolved_at else None,
        "createdAt": change.created_at.isoformat() if change.created_at else None,
    }


def request_manual_run(source: str, login: str) -> SyncRun:
    """Ручной запуск из администрирования: запись в очереди."""
    return create_run(source, trigger=TRIGGER_MANUAL, requested_by=login)

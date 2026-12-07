"""Исполняющая часть синхронизации (релиз 1.7.0).

Модуль отвечает за журнал: создаёт записи запусков, отмечает запуск взятым
в работу, записывает изменения, коммитит транзакцию и закрывает запуск со
счётчиками и статусом. Исполнители источников (``app/sync/appliers/*``)
журналом не занимаются и транзакцию не коммитят.

Веб-приложение к источнику не обращается: ручной запуск из администрирования
ставит задание в очередь (``app.sync.journal.queued_runs``), которое
разбирает воркер (``scripts/sync_worker.py``).

Два вида запусков:

* плановый — создаётся здесь, сразу работающим (``trigger=schedule``); в
  очереди он не появляется;
* ручной — запись в очереди, созданная из администрирования; воркер
  переводит её в ``running`` и закрывает итоговым статусом.

Сбой одного источника не отменяет остальные: каждый источник выполняется в
своём запуске, а ошибка закрывает только этот запуск. Параллельных запусков
одного источника не бывает: источник, который уже выполняется, пропускается.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

from app.extensions import db
from app.models import SyncRun
from app.services import notification_service
from app.sync import journal, reconcile
from app.sync import sources as source_registry
from app.sync.client import CredentialsError, SourceError
from app.sync.types import (SOURCE_ALL, SOURCE_RECONCILE, STATUS_FAILED,
                            STATUS_PARTIAL, STATUS_RUNNING, STATUS_SUCCESS,
                            TRIGGER_SCHEDULE, SourceSpec)
from app.sync.xml import rows_from_xml

LOGGER = logging.getLogger(__name__)

# Поля счётчиков запуска — они же поля модели SyncRun.
COUNTER_FIELDS = ("fetched", "created", "updated", "unchanged", "conflicts",
                  "errors")

# Сколько ждать до признания запуска зависшим. Чтение больших списков
# источника занимает минуты, поэтому час — заведомо больше самого долгого
# реального запуска.
STALE_RUN_MAX_AGE_SECONDS = 3600


@dataclass
class _JournalChange:
    """Изменение в виде, который ждёт журнал (в нём есть поле ``source``)."""

    action: str
    source: str = ""
    source_id: str = ""
    entity: str = ""
    entity_id: int | None = None
    summary: str = ""
    fields: dict | None = None


def _journal_changes(changes, source_name: str) -> list[_JournalChange]:
    """Подготовить изменения источника для журнала.

    Журнал (``app/sync/journal.py``) читает у изменения поле ``source``,
    которого в типе ``Change`` (``app/sync/types.py``) нет, — подставляем
    имя источника запуска.
    """
    prepared: list[_JournalChange] = []
    for change in changes or []:
        prepared.append(_JournalChange(
            action=change.action,
            source=getattr(change, "source", "") or source_name,
            source_id=change.source_id,
            entity=change.entity,
            entity_id=change.entity_id,
            summary=change.summary,
            fields=change.fields,
        ))
    return prepared


def _summary(counters: dict) -> str:
    """Короткая сводка по запуску — по-русски, для журнала."""
    return (f"Прочитано {counters['fetched']}: создано {counters['created']}, "
            f"обновлено {counters['updated']}, "
            f"без изменений {counters['unchanged']}, "
            f"конфликтов {counters['conflicts']}, "
            f"ошибок {counters['errors']}")


def _new_run(source: str, *, trigger: str = TRIGGER_SCHEDULE) -> SyncRun:
    """Создать запись запуска сразу работающим.

    Очередь (``queued``) — только для ручных заданий из администрирования.
    Плановый запуск создаётся сразу в статусе ``running``, чтобы в журнале
    не появлялось записей в очереди.
    """
    run = SyncRun(source=source, trigger=trigger, status=STATUS_RUNNING,
                  started_at=dt.datetime.utcnow())
    db.session.add(run)
    db.session.commit()
    return run


def _fail(run: SyncRun, message: str) -> SyncRun:
    """Закрыть запуск как неуспешный: откатить транзакцию и записать ошибку."""
    db.session.rollback()
    journal.finish_run(run, STATUS_FAILED, message=message)
    return run


def _notify(run: SyncRun) -> int:
    """Разослать уведомление о запуске (ошибка уведомления не ломает запуск)."""
    try:
        return notification_service.notify_sync_result(run)
    except Exception as exc:  # уведомление не должно рушить синхронизацию
        db.session.rollback()
        LOGGER.warning("Не удалось разослать уведомление о синхронизации: %s",
                       exc)
        return 0


def running_sources() -> set[str]:
    """Источники, которые сейчас выполняются: в журнале есть запуск running."""
    rows = SyncRun.query.filter_by(status=STATUS_RUNNING).all()
    return {row.source for row in rows if row.source}


def reap_stale_runs(max_age_seconds: int = STALE_RUN_MAX_AGE_SECONDS) -> list[SyncRun]:
    """Закрыть зависшие запуски: воркер упал или контейнер перезапущен.

    Запись ``running``, которая началась больше ``max_age_seconds`` назад (или
    вообще без времени начала), переводится в ``failed`` — иначе источник
    остался бы занятым навсегда и больше никогда не синхронизировался бы.

    Возвращает список закрытых записей.
    """
    limit = dt.datetime.utcnow() - dt.timedelta(seconds=max(0, int(max_age_seconds)))
    stale = [run for run in SyncRun.query.filter_by(status=STATUS_RUNNING).all()
             if run.started_at is None or run.started_at < limit]
    minutes = int(max(0, int(max_age_seconds)) // 60)
    for run in stale:
        journal.finish_run(run, STATUS_FAILED,
                           message=(f"Запуск прерван: воркер не завершил его "
                                    f"за {minutes} мин"))
    return stale


def last_scheduled_at() -> dt.datetime | None:
    """Когда последний раз шёл плановый прогон (по журналу)."""
    row = (SyncRun.query
           .filter(SyncRun.trigger == TRIGGER_SCHEDULE,
                   SyncRun.finished_at.isnot(None))
           .order_by(SyncRun.finished_at.desc(), SyncRun.id.desc())
           .first())
    return row.finished_at if row is not None else None


def create_failed_run(source: str, message: str, *,
                      trigger: str = TRIGGER_SCHEDULE) -> SyncRun:
    """Запись запуска со статусом failed — например, нет учётных данных."""
    run = _new_run(source, trigger=trigger)
    journal.finish_run(run, STATUS_FAILED, message=message)
    return run


def run_source(client, spec: SourceSpec, *, run: SyncRun | None = None,
               trigger: str = TRIGGER_SCHEDULE) -> SyncRun:
    """Прочитать один источник и применить его строки к порталу.

    ``run`` — запись запуска, которую нужно заполнить (например, задание из
    очереди). Если её нет, запуск создаётся здесь — сразу работающим.

    Возвращает запись запуска со статусом и счётчиками. Ошибка источника или
    исполнителя не поднимается наружу: запуск закрывается статусом ``failed``,
    а остальные источники выполняются дальше.
    """
    if run is None:
        run = _new_run(spec.name, trigger=trigger)
    elif run.status != STATUS_RUNNING:
        journal.mark_running(run)
    try:
        xml = client.list_items(spec.list_name, spec.row_limit)
        rows = rows_from_xml(xml)
        applier = source_registry.APPLIERS.get(spec.name)
        if applier is None:
            raise LookupError(f"Для источника «{spec.title}» нет исполнителя")
        result = applier(spec, rows)
        journal.add_changes(run, _journal_changes(result.changes, spec.name))
        db.session.commit()
    except CredentialsError as exc:
        return _fail(run, f"Синхронизация не выполнена: {exc}")
    except SourceError as exc:
        return _fail(run, f"Источник недоступен: {exc}")
    except Exception as exc:
        return _fail(run, f"Сбой синхронизации источника «{spec.title}»: {exc}")

    counters = {
        "fetched": result.fetched or len(rows),
        "created": result.created,
        "updated": result.updated,
        "unchanged": result.unchanged,
        "conflicts": result.conflicts,
        "errors": result.errors,
    }
    # Конфликт или ошибка по строке — запуск неполный, но сделанная работа
    # сохранена. Полный сбой (исключение) обработан выше.
    status = (STATUS_PARTIAL if (result.conflicts or result.errors)
              else STATUS_SUCCESS)
    journal.finish_run(run, status, message=_summary(counters),
                        counters=counters)
    _notify(run)
    return run


def run_all(client, *, trigger: str = TRIGGER_SCHEDULE) -> list[SyncRun]:
    """Выполнить все включённые источники.

    Каждый источник — отдельный запуск: сбой одного не отменяет остальные.
    """
    return [run_source(client, spec, trigger=trigger)
            for spec in source_registry.enabled_sources()]


def run_reconcile(client, *, run: SyncRun | None = None) -> SyncRun:
    """Сверка списков источника с порталом.

    Отчёт кладётся в ``details`` запуска — его читает ``GET /api/sync/reconcile``.
    """
    if run is None:
        run = _new_run(SOURCE_RECONCILE)
    elif run.status != STATUS_RUNNING:
        journal.mark_running(run)
    try:
        report = reconcile.build_report(client)
    except CredentialsError as exc:
        return _fail(run, f"Сверка не выполнена: {exc}")
    except SourceError as exc:
        return _fail(run, f"Источник недоступен: {exc}")
    except Exception as exc:
        return _fail(run, f"Сбой сверки: {exc}")

    items = report.get("lists") or []
    failed = [item for item in items if item.get("error")]
    status = STATUS_PARTIAL if failed else STATUS_SUCCESS
    message = (f"Сверено источников: {len(items)}, "
               f"с ошибкой: {len(failed)}, "
               f"всего списков на источнике: {report.get('sourceLists', 0)}")
    journal.finish_run(run, status, message=message, details=report)
    return run


def _close_group_run(run: SyncRun, parts: list[SyncRun], *,
                     skipped: int = 0) -> SyncRun:
    """Закрыть сводный запуск «все источники» по результатам его частей."""
    counters = {name: sum(int(getattr(part, name, 0) or 0) for part in parts)
                for name in COUNTER_FIELDS}
    statuses = {part.status for part in parts}
    if not parts:
        status = STATUS_SUCCESS
    elif statuses == {STATUS_SUCCESS}:
        status = STATUS_SUCCESS
    elif statuses == {STATUS_FAILED}:
        status = STATUS_FAILED
    else:
        status = STATUS_PARTIAL
    message = f"Выполнено источников: {len(parts)}"
    failed = sum(1 for part in parts if part.status == STATUS_FAILED)
    if failed:
        message += f", с ошибкой: {failed}"
    if skipped:
        message += f", пропущено (уже выполняются): {skipped}"
    journal.finish_run(run, status, message=message, counters=counters)
    # Уведомление по сводному запуску не отправляем: уведомления уже
    # отправлены по каждому источнику отдельно.
    return run


def process_queued(client, *, only=None) -> list[SyncRun]:
    """Разобрать очередь заданий на синхронизацию.

    Задание ``all`` выполняет все включённые источники, ``reconcile`` —
    сверку, остальные — указанный источник. Задание из очереди закрывается
    вместе с результатом.

    ``only`` — ограничить обработку указанными источниками (имена из
    ``app.sync.sources`` либо ``all``/``reconcile``). None — обрабатывать всё.

    Задание, источник которого сейчас выполняется, остаётся в очереди: его
    выполнят следующим опросом.
    """
    wanted = set(only) if only else None
    busy = running_sources()
    runs: list[SyncRun] = []
    for queued in journal.queued_runs():
        source = (queued.source or "").strip()
        if wanted is not None and source not in wanted:
            continue
        if source == SOURCE_ALL:
            specs = [spec for spec in source_registry.enabled_sources()
                     if spec.name not in busy]
            if not specs:
                continue
            skipped = len(source_registry.enabled_sources()) - len(specs)
            journal.mark_running(queued)
            parts = [run_source(client, spec, trigger=queued.trigger)
                     for spec in specs]
            runs.extend(parts)
            runs.append(_close_group_run(queued, parts, skipped=skipped))
        elif source == SOURCE_RECONCILE:
            if SOURCE_RECONCILE in busy:
                continue
            runs.append(run_reconcile(client, run=queued))
        else:
            spec = source_registry.source_by_name(source)
            if spec is None:
                runs.append(_fail(
                    queued,
                    f"Неизвестный источник синхронизации: «{source}»"))
                continue
            if spec.name in busy:
                continue
            runs.append(run_source(client, spec, run=queued))
    return runs


def _resolve_specs(items) -> list[SourceSpec]:
    """Описания источников по именам или по готовым объектам SourceSpec."""
    if not items:
        return list(source_registry.enabled_sources())
    specs: list[SourceSpec] = []
    for item in items:
        if isinstance(item, SourceSpec):
            specs.append(item)
            continue
        name = str(item or "").strip()
        spec = source_registry.source_by_name(name)
        if spec is None:
            LOGGER.warning("Неизвестный источник синхронизации: %s", name)
            continue
        specs.append(spec)
    return specs


def run_scheduled(client, *, trigger: str = TRIGGER_SCHEDULE,
                  sources=None) -> list[SyncRun]:
    """Плановый прогон: источники по расписанию.

    Запуск создаётся сразу работающим — в очереди он не появляется. Источник,
    который уже выполняется, пропускается: второго параллельного запуска
    того же источника не будет.
    """
    busy = running_sources()
    runs: list[SyncRun] = []
    for spec in _resolve_specs(sources):
        if spec.name in busy:
            LOGGER.info("Источник «%s» уже выполняется — плановый запуск "
                        "пропущен", spec.title)
            continue
        runs.append(run_source(client, spec, trigger=trigger))
    return runs


def run_once(client, *, trigger: str = TRIGGER_SCHEDULE,
             sources=None) -> list[SyncRun]:
    """Один проход воркера.

    Если в очереди есть задания (ручной запуск из администрирования) — они
    выполняются первыми. Иначе — источники по расписанию: переданные
    ``sources`` (имена или описания) либо все включённые.
    """
    if journal.queued_runs():
        return process_queued(client)
    return run_scheduled(client, trigger=trigger, sources=sources)

#!/usr/bin/env python3
"""Воркер живой синхронизации со старым порталом (релиз 1.7.0).

Веб-приложение к источнику не обращается: ручной запуск из администрирования
ставит задание в очередь, которое разбирает этот воркер. Источник (bps-dc,
SharePoint 2007) читается только на чтение — ``GetListItems``, ``GetList``,
``GetListCollection``.

    python scripts/sync_worker.py --once
    python scripts/sync_worker.py --watch
    python scripts/sync_worker.py --once --source duties
    python scripts/sync_worker.py --once --reconcile
    python scripts/sync_worker.py --once --dry-run

  --once       — один проход и выход;
  --watch      — рабочий цикл (см. ниже);
  --source     — ограничить источник (для отладки);
  --reconcile  — только сверка списков;
  --dry-run    — ничего не менять в БД, только показать, что будет прочитано;
  --limit N    — ограничить количество строк, прочитанных из источника.

Два таймера рабочего цикла (``--watch``):

* очередь ручных заданий опрашивается часто — раз в
  ``SYNC_QUEUE_POLL_SECONDS`` (по умолчанию 15 с): человек, нажавший
  «Запустить» в администрировании, ждёт секунды, а не полчаса;
* полный плановый прогон всех включённых источников — раз в
  ``SYNC_INTERVAL_SECONDS`` (по умолчанию 1800 с). Плановый прогон не
  создаёт запись в очереди: он сам создаёт ``SyncRun`` с
  ``trigger=schedule``. Ручной запуск из очереди таймер планового прогона
  не сбрасывает.

Между опросами воркер спит короткими порциями, чтобы быстро реагировать на
``SIGTERM``/``SIGINT`` и завершаться корректно.

Учётные данные источника в журнал и в вывод не попадают: в лог идут только
время, источник, счётчики и статус.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import logging
import os
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.sync import runner  # noqa: E402
from app.sync import sources as source_registry  # noqa: E402
from app.sync.client import (CredentialsError, SourceError,  # noqa: E402
                             client_from_environment)
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,  # noqa: E402
                            ACTION_SKIPPED, ACTION_UPDATED, SOURCE_ALL,
                            SOURCE_RECONCILE)
from app.sync.xml import lists_from_collection, rows_from_xml  # noqa: E402

LOGGER = logging.getLogger("sync_worker")

# Таймеры по умолчанию (секунды).
DEFAULT_INTERVAL_SECONDS = 1800
DEFAULT_QUEUE_POLL_SECONDS = 15
# Порция сна между проверками сигнала остановки.
SLEEP_CHUNK_SECONDS = 5
# Сколько записей показывать в пробном режиме (остальные — только счётчиком).
PREVIEW_LIMIT = 10

# Коды возврата.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CREDENTIALS = 2

_stop_requested = False


# --- сигналы и логирование ------------------------------------------------------


def _request_stop(signum, _frame) -> None:
    """Обработчик SIGTERM/SIGINT: просим воркер остановиться."""
    global _stop_requested
    _stop_requested = True
    LOGGER.info("Получен сигнал %s: останавливаюсь", signum)


def install_signal_handlers() -> None:
    """Научить процесс останавливаться по SIGTERM и SIGINT."""
    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(signum, _request_stop)
        except (ValueError, OSError):
            # обработчики сигналов ставятся только в главном потоке
            pass


def setup_logging() -> None:
    """Понятный русский лог построчно: время и сообщение."""
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s  %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")


def log_run(run) -> None:
    """Строка журнала по запуску: источник, счётчики, статус."""
    LOGGER.info("источник=%s  статус=%s  прочитано=%s  создано=%s  обновлено=%s  "
                "без изменений=%s  конфликтов=%s  ошибок=%s",
                run.source, run.status, run.fetched, run.created, run.updated,
                run.unchanged, run.conflicts, run.errors)
    if run.message:
        LOGGER.info("  %s", run.message)


# --- таймеры --------------------------------------------------------------------


def _env_seconds(name: str, default: int) -> int:
    """Число секунд из переменной окружения (или значение по умолчанию)."""
    raw = (os.environ.get(name) or "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def interval_seconds() -> int:
    """Пауза между плановыми прогонами (``SYNC_INTERVAL_SECONDS``)."""
    return _env_seconds("SYNC_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS)


def queue_poll_seconds() -> int:
    """Пауза между опросами очереди (``SYNC_QUEUE_POLL_SECONDS``)."""
    return _env_seconds("SYNC_QUEUE_POLL_SECONDS", DEFAULT_QUEUE_POLL_SECONDS)


def _sleep_until(seconds: float, sleep, now) -> None:
    """Спать короткими порциями, чтобы быстро заметить сигнал остановки."""
    deadline = now() + max(0.0, float(seconds))
    while not _stop_requested:
        remaining = deadline - now()
        if remaining <= 0:
            break
        sleep(min(SLEEP_CHUNK_SECONDS, remaining))


# --- проходы --------------------------------------------------------------------


def build_client():
    """Клиент источника с учётными данными из окружения или файла.

    Бросает ``CredentialsError``, если учётные данные не заданы, — вызывающий
    код запишет это в журнал понятным сообщением.
    """
    return client_from_environment()


def _specs(*, source: str | None = None, limit: int | None = None) -> list:
    """Источники для прогона: указанный или все включённые."""
    if source:
        spec = source_registry.source_by_name(source)
        if spec is None:
            raise ValueError(f"Неизвестный источник синхронизации: {source}")
        specs = [spec]
    else:
        specs = list(source_registry.enabled_sources())
    if limit:
        specs = [dataclasses.replace(spec, row_limit=max(1, int(limit)))
                 for spec in specs]
    return specs


def _queue_filter(*, source: str | None = None,
                  reconcile_only: bool = False) -> set[str] | None:
    """Какие задания из очереди обрабатывает воркер с такими аргументами."""
    if reconcile_only:
        return {SOURCE_RECONCILE}
    if source:
        return {source}
    return None


def poll_queue(client, *, only=None) -> list:
    """Разобрать очередь ручных заданий (частый опрос)."""
    runs = runner.process_queued(client, only=only)
    for run in runs:
        log_run(run)
    return runs


def run_schedule(client, *, source: str | None = None,
                 limit: int | None = None) -> list:
    """Плановый прогон: все включённые источники (или один — для отладки)."""
    runs = runner.run_scheduled(client, sources=_specs(source=source,
                                                        limit=limit))
    for run in runs:
        log_run(run)
    return runs


def run_reconcile(client) -> list:
    """Сверка списков источника с порталом."""
    run = runner.run_reconcile(client)
    log_run(run)
    return [run]


def _counter(result, name: str, changes: list) -> int:
    """Счётчик исполнителя; если он разошёлся с журналом изменений — берём большее."""
    return max(int(getattr(result, name, 0) or 0), len(changes))


def _preview_item(spec, result=None, *, error: str = "") -> dict:
    """Счётчики и примеры изменений по одному источнику."""
    changes = list(getattr(result, "changes", None) or [])
    created = [c for c in changes if c.action == ACTION_CREATED]
    updated = [c for c in changes if c.action == ACTION_UPDATED]
    conflicts = [c for c in changes if c.action == ACTION_CONFLICT]
    errors = [c for c in changes if c.action == ACTION_ERROR]
    skipped = [c for c in changes if c.action == ACTION_SKIPPED]
    item = {
        "source": spec.name,
        "title": spec.title,
        "fetched": int(getattr(result, "fetched", 0) or 0),
        "created": _counter(result, "created", created),
        "updated": _counter(result, "updated", updated),
        "unchanged": int(getattr(result, "unchanged", 0) or 0),
        "conflicts": _counter(result, "conflicts", conflicts),
        "errors": _counter(result, "errors", errors),
        "skipped": len(skipped),
        "createdItems": [c.summary for c in created[:PREVIEW_LIMIT]],
        "updatedItems": [c.summary for c in updated[:PREVIEW_LIMIT]],
        "conflictItems": [{"summary": c.summary, "fields": c.fields or {}}
                          for c in conflicts[:PREVIEW_LIMIT]],
    }
    if error:
        item["error"] = error
    return item


def _format_fields(fields) -> str:
    """Поля конфликта: «поле: «в портале» → «из источника»»."""
    parts = []
    for name, pair in (fields or {}).items():
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            parts.append(f"{name}: «{pair[0]}» → «{pair[1]}»")
        else:
            parts.append(f"{name}: «{pair}»")
    return (" — " + ", ".join(parts)) if parts else ""


def _log_preview(item) -> None:
    """Сводка по источнику: счётчики и примеры изменений."""
    LOGGER.info("источник=%s  прочитано=%s  создано=%s  обновлено=%s  "
                "без изменений=%s  конфликтов=%s  ошибок=%s  пропущено=%s  "
                "(в базе ничего не пишется)",
                item["title"], item["fetched"], item["created"], item["updated"],
                item["unchanged"], item["conflicts"], item["errors"],
                item["skipped"])
    if item.get("error"):
        LOGGER.warning("  ошибка: %s", item["error"])
    for summary in item["createdItems"]:
        LOGGER.info("    новая запись: %s", summary)
    for summary in item["updatedItems"]:
        LOGGER.info("    обновление: %s", summary)
    for conflict in item["conflictItems"]:
        LOGGER.info("    конфликт: %s%s", conflict["summary"] or "—",
                    _format_fields(conflict["fields"]))


def dry_run(client, *, source: str | None = None, limit: int | None = None,
            reconcile_only: bool = False) -> list[dict]:
    """Пробный проход: показать, что именно изменится.

    Исполнители применяются в той же сессии, поэтому видно и счётчики, и
    сами изменения (в том числе конфликты с полями). Их работа откатывается
    (savepoint), а в конце откатывается всё остальное: в базе не остаётся ни
    новых записей портала, ни записей журнала.

    Возвращает по каждому источнику словарь со счётчиками и примерами.
    """
    if reconcile_only:
        try:
            lists = lists_from_collection(client.list_collection())
        except (CredentialsError, SourceError) as exc:
            LOGGER.warning("перечень списков прочитать не удалось: %s", exc)
            lists = []
        LOGGER.info("сверка: на источнике списков — %d; отчёт сверки не "
                    "сохранялся (в базе ничего не пишется)", len(lists))
        db.session.rollback()
        return []

    preview: list[dict] = []
    for spec in _specs(source=source, limit=limit):
        try:
            rows = rows_from_xml(client.list_items(spec.list_name,
                                                    spec.row_limit))
        except (CredentialsError, SourceError) as exc:
            LOGGER.warning("источник=%s  прочитать не удалось: %s", spec.title,
                           exc)
            preview.append(_preview_item(spec, error=str(exc)))
            continue
        applier = source_registry.APPLIERS.get(spec.name)
        if applier is None:
            item = _preview_item(spec, error="для источника нет исполнителя")
            _log_preview(item)
            preview.append(item)
            continue
        # Своя точка сохранения: изменения исполнителя откатываются, даже
        # если он откатывал свои (в SQLite RELEASE SAVEPOINT верхнего уровня
        # закрывает транзакцию, а ROLLBACK TO — нет).
        nested = db.session.begin_nested()
        try:
            result = applier(spec, rows)
        except Exception as exc:
            LOGGER.warning("источник=%s  исполнитель сломался: %s", spec.title,
                           exc)
            item = _preview_item(spec, error=str(exc))
            _log_preview(item)
            preview.append(item)
            continue
        finally:
            nested.rollback()
        item = _preview_item(spec, result=result)
        _log_preview(item)
        preview.append(item)
    db.session.rollback()
    return preview


# --- рабочий цикл ---------------------------------------------------------------


def _scheduled_baseline(now) -> float:
    """Отсчёт планового таймера: с последнего планового прогона (по журналу)."""
    last = runner.last_scheduled_at()
    if last is None:
        return now()
    elapsed = (dt.datetime.utcnow() - last).total_seconds()
    return now() - max(0.0, elapsed)


def _log_credentials_failure(exc) -> None:
    """Понятное сообщение и запись failed в журнал (воркер не падает)."""
    message = f"Синхронизация не выполнена: {exc}"
    LOGGER.error(message)
    try:
        runner.create_failed_run(SOURCE_ALL, message)
    except Exception:
        db.session.rollback()
        LOGGER.warning("Не удалось записать ошибку в журнал синхронизации")


def _client_or_log(client_factory):
    """Клиент источника; если учётных данных нет — сообщение и ``None``."""
    try:
        return client_factory()
    except CredentialsError as exc:
        _log_credentials_failure(exc)
        return None


def watch_loop(*, client_factory=None, interval: int | None = None,
               poll_interval: int | None = None, source: str | None = None,
               reconcile_only: bool = False, limit: int | None = None,
               dry_run: bool = False, now=None, sleep=None,
               max_polls: int | None = None) -> None:
    """Рабочий цикл воркера.

    Очередь ручных заданий опрашивается часто (``poll_interval``), плановый
    прогон — по своему таймеру (``interval``) и только если с последнего
    планового прогона прошло достаточно времени. Ручной запуск из очереди
    таймер планового прогона не сбрасывает.
    """
    client_factory = client_factory or build_client
    interval = interval_seconds() if interval is None else int(interval)
    poll_interval = (queue_poll_seconds() if poll_interval is None
                     else int(poll_interval))
    now = now or time.monotonic
    sleep = sleep or time.sleep

    last_scheduled = _scheduled_baseline(now)
    only = _queue_filter(source=source, reconcile_only=reconcile_only)
    polls = 0
    while not _stop_requested:
        started = now()
        # зависшие запуски (воркер упал или контейнер перезапущен) —
        # освобождаем источники, иначе они больше не синхронизируются
        if not dry_run:
            for run in runner.reap_stale_runs():
                log_run(run)
        client = _client_or_log(client_factory)
        if client is not None:
            if dry_run:
                dry_run(client, source=source, limit=limit,
                        reconcile_only=reconcile_only)
            else:
                # 1. очередь ручных заданий — часто и независимо от плана
                poll_queue(client, only=only)
                # 2. плановый прогон — только когда прошёл нужный интервал
                if now() - last_scheduled >= interval:
                    if reconcile_only:
                        run_reconcile(client)
                    else:
                        run_schedule(client, source=source, limit=limit)
                    last_scheduled = now()
        _sleep_until(poll_interval - (now() - started), sleep, now)
        polls += 1
        if max_polls is not None and polls >= max_polls:
            break


# --- командная строка -----------------------------------------------------------


def parse_args(argv=None) -> argparse.Namespace:
    """Разбор аргументов командной строки."""
    parser = argparse.ArgumentParser(
        description="Воркер живой синхронизации со старым порталом.",
    )
    parser.add_argument("--once", action="store_true",
                        help="один проход и выход")
    parser.add_argument("--watch", action="store_true",
                        help="рабочий цикл: опрос очереди и плановый прогон")
    parser.add_argument("--source", default=None,
                        help="ограничить источник (для отладки)")
    parser.add_argument("--reconcile", action="store_true",
                        help="только сверка списков")
    parser.add_argument("--dry-run", action="store_true",
                        help="только показать, что будет прочитано — "
                             "в БД ничего не пишется")
    parser.add_argument("--limit", type=int, default=None,
                        help="ограничить количество строк, прочитанных "
                             "из источника")
    args = parser.parse_args(argv)
    if args.once and args.watch:
        parser.error("Нельзя одновременно --once и --watch")
    if not args.once and not args.watch:
        # без указаний режима — один проход
        args.once = True
    if args.source and args.reconcile:
        parser.error("Нельзя одновременно --source и --reconcile")
    if args.limit is not None and args.limit <= 0:
        parser.error("--limit должен быть больше нуля")
    if args.source and source_registry.source_by_name(args.source) is None:
        parser.error(f"Неизвестный источник синхронизации: {args.source}")
    return args


def _once(args) -> int:
    """Один проход: очередь ручных заданий, иначе плановый прогон."""
    try:
        client = build_client()
    except CredentialsError as exc:
        _log_credentials_failure(exc)
        return EXIT_CREDENTIALS
    try:
        if args.dry_run:
            dry_run(client, source=args.source, limit=args.limit,
                    reconcile_only=args.reconcile)
        elif args.reconcile:
            run_reconcile(client)
        elif args.source:
            run_schedule(client, source=args.source, limit=args.limit)
        else:
            runs = runner.run_once(client)
            for run in runs:
                log_run(run)
    except CredentialsError as exc:
        _log_credentials_failure(exc)
        return EXIT_CREDENTIALS
    except SourceError as exc:
        LOGGER.error("Источник недоступен: %s", exc)
        db.session.rollback()
        return EXIT_ERROR
    except Exception as exc:
        LOGGER.error("Сбой синхронизации: %s", exc)
        db.session.rollback()
        return EXIT_ERROR
    return EXIT_OK


def main(argv=None, app=None) -> int:
    """Точка входа: разбор аргументов, приложение и нужный режим работы."""
    args = parse_args(argv)
    setup_logging()
    flask_app = app if app is not None else create_app()
    with flask_app.app_context():
        if args.watch:
            # в рабочем цикле важна корректная остановка по SIGTERM/SIGINT
            install_signal_handlers()
            LOGGER.info("Воркер синхронизации запущен: план — раз в %d с, "
                        "опрос очереди — раз в %d с", interval_seconds(),
                        queue_poll_seconds())
            watch_loop(source=args.source, reconcile_only=args.reconcile,
                       limit=args.limit, dry_run=args.dry_run)
            LOGGER.info("Воркер синхронизации остановлен")
            return EXIT_OK
        return _once(args)


if __name__ == "__main__":
    sys.exit(main())

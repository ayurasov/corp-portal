"""Контракты живой синхронизации: источник, изменение, результат применения.

Модули-исполнители (``app/sync/appliers/*``) получают строки источника и
возвращают ``ApplyResult``. Воркер (``app/sync/runner.py``) записывает
результат в журнал и рассылает уведомления — исполнители журнал не трогают.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

# Действия в журнале изменений.
ACTION_CREATED = "created"
ACTION_UPDATED = "updated"
ACTION_CONFLICT = "conflict"
ACTION_ERROR = "error"
ACTION_SKIPPED = "skipped"

# Чем закончился конфликт.
RESOLUTION_SOURCE = "source"    # взять значение источника
RESOLUTION_PORTAL = "portal"    # оставить значение портала

# Статусы запуска.
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_SUCCESS = "success"
STATUS_PARTIAL = "partial"
STATUS_FAILED = "failed"

# Повод запуска.
TRIGGER_SCHEDULE = "schedule"
TRIGGER_MANUAL = "manual"

# Специальные имена источника в журнале.
SOURCE_ALL = "all"
SOURCE_RECONCILE = "reconcile"


@dataclass(frozen=True)
class SourceSpec:
    """Описание источника: список на старом портале и сущность в портале."""

    name: str                    # 'correspondence.incoming'
    title: str                   # «Корреспонденция (входящая)»
    entity: str                  # correspondence | duty | policy | announcement | employee
    list_name: str               # GUID списка на источнике
    row_limit: int = 1000
    direction: str | None = None  # incoming | outgoing — только у корреспонденции
    enabled: bool = True


@dataclass
class Change:
    """Одно изменение, попавшее в журнал."""

    action: str
    # Имя источника, из которого пришло изменение. Журнал (``journal.add_changes``)
    # читает это поле; если исполнитель его не задал, воркер подставляет имя
    # источника своего запуска.
    source: str = ""
    source_id: str = ""
    entity: str = ""
    entity_id: int | None = None
    summary: str = ""
    # {поле: [значение в портале, значение в источнике]} — для конфликта нужно,
    # чтобы применить вариант источника позже, не обращаясь к источнику снова.
    fields: dict | None = None


@dataclass
class ApplyResult:
    """Итог применения строк источника."""

    fetched: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    conflicts: int = 0
    errors: int = 0
    changes: list[Change] = field(default_factory=list)

    def add(self, change: Change) -> None:
        """Добавить изменение и увеличить соответствующий счётчик."""
        self.changes.append(change)
        if change.action == ACTION_CREATED:
            self.created += 1
        elif change.action == ACTION_UPDATED:
            self.updated += 1
        elif change.action == ACTION_CONFLICT:
            self.conflicts += 1
        elif change.action == ACTION_ERROR:
            self.errors += 1


# Исполнитель источника: строки источника → результат применения.
Applier = Callable[[SourceSpec, list[dict]], ApplyResult]

# Запись значений источника в запись портала (для разрешения конфликта).
FieldApplier = Callable[[object, dict], None]

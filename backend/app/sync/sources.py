"""Реестр источников синхронизации (релиз 1.7.0).

Здесь — описания списков старого портала и связь с исполнителями. Сами
исполнители лежат в ``app/sync/appliers`` и отвечают только за свою сущность.
"""

from __future__ import annotations

from app.models import (Announcement, CorrespondenceRecord, Duty, Employee,
                        PolicyDocument)
from app.sync.appliers import (announcements, correspondence, duties, employees,
                              policies)
from app.sync.types import SourceSpec

# Списки старого портала (GUID) и соответствующие сущности портала.
SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec(
        name="correspondence.incoming",
        title="Корреспонденция (входящая)",
        entity="correspondence",
        list_name="{3FE25E9D-5F29-4292-9F40-AE382716B5E6}",
        row_limit=1000,
        direction="incoming",
    ),
    SourceSpec(
        name="correspondence.outgoing",
        title="Корреспонденция (исходящая)",
        entity="correspondence",
        list_name="{87C635A6-8F5B-493E-AEFC-705704AAECD8}",
        row_limit=2000,
        direction="outgoing",
    ),
    SourceSpec(
        name="duties",
        title="Реестр функциональных обязанностей",
        entity="duty",
        list_name="{EB8E7410-EA90-4B75-B1FD-F5EAD1ED07AE}",
        row_limit=400,
    ),
    SourceSpec(
        name="policies",
        title="Свод положений внутренней политики",
        entity="policy",
        list_name="{0F7F8A80-844A-4959-B1C9-9CD378CAD7F3}",
        row_limit=300,
    ),
    SourceSpec(
        name="announcements",
        title="Извещения",
        entity="announcement",
        list_name="{5FD19E7B-1E0C-40A4-B123-9DF7E63F973B}",
        row_limit=100,
    ),
    SourceSpec(
        name="employees",
        title="Сотрудники",
        entity="employee",
        list_name="{6A0030DC-430D-4BCC-B700-426611D645D4}",
        row_limit=1000,
    ),
)

# Модели портала по имени сущности — нужны, чтобы применить решение по
# конфликту к конкретной записи.
ENTITY_MODELS = {
    "correspondence": CorrespondenceRecord,
    "duty": Duty,
    "policy": PolicyDocument,
    "announcement": Announcement,
    "employee": Employee,
}

# Исполнители: имя источника → функция применения строк.
APPLIERS = {
    "correspondence.incoming": correspondence.apply,
    "correspondence.outgoing": correspondence.apply,
    "duties": duties.apply,
    "policies": policies.apply,
    "announcements": announcements.apply,
    "employees": employees.apply,
}

# Запись значений источника в запись портала (разрешение конфликта).
FIELD_APPLIERS = {
    "correspondence": correspondence.apply_fields,
    "duty": duties.apply_fields,
    "policy": policies.apply_fields,
    "announcement": announcements.apply_fields,
    "employee": employees.apply_fields,
}


def source_by_name(name: str) -> SourceSpec | None:
    """Описание источника по имени или ``None``."""
    return next((spec for spec in SOURCES if spec.name == name), None)


def enabled_sources() -> tuple[SourceSpec, ...]:
    """Источники, которые включены к синхронизации."""
    return tuple(spec for spec in SOURCES if spec.enabled)


def sources_payload() -> list[dict]:
    """Описания источников для интерфейса администрирования."""
    return [{
        "name": spec.name,
        "title": spec.title,
        "entity": spec.entity,
        "direction": spec.direction,
        "rowLimit": spec.row_limit,
        "enabled": spec.enabled,
    } for spec in SOURCES]

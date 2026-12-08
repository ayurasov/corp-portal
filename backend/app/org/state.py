"""Версия структуры компании (релиз 1.8.0).

Структура меняется по частям: переехал отдел, назначен руководитель,
появился новый сотрудник. Чтобы снимок структуры не пересобирался на
каждый запрос, его версия хранится в базе: пока версия та же — снимок
действителен.

``bump_structure_version()`` работает внутри транзакции вызывающего кода:
своей фиксации она не делает — решение о фиксации принимает вызывающий.
"""

from __future__ import annotations

import datetime as dt

from app.extensions import db
from app.models import OrgStructureState

# Идентификатор единственной строки состояния.
STATE_ID = 1


def get_structure_version() -> int:
    """Текущая версия структуры (одна выборка)."""
    row = db.session.get(OrgStructureState, STATE_ID)
    if row is None or row.version is None:
        return 1
    return int(row.version)


def _state_table_exists() -> bool:
    """Есть ли таблица состояния структуры.

    Сервис синхронизации стартует с ``AUTO_MIGRATE=false`` и может начать
    работу раньше, чем веб-приложение применит миграцию 0026. Без этой
    проверки обращение к отсутствующей таблице сорвало бы транзакцию
    исполнителя целиком.
    """
    try:
        return db.inspect(db.engine).has_table(OrgStructureState.__tablename__)
    except Exception:
        return False


def bump_structure_version() -> int | None:
    """Увеличить версию структуры и сбросить отпечаток.

    Возвращает новую версию, либо ``None``, если таблицы состояния ещё нет
    (см. :func:`_state_table_exists`). Своей фиксации не делает — вызывающий
    код фиксирует транзакцию сам.
    """
    if not _state_table_exists():
        return None
    row = db.session.get(OrgStructureState, STATE_ID)
    if row is None:
        row = OrgStructureState(id=STATE_ID, version=1)
        db.session.add(row)
    row.version = int(row.version or 0) + 1
    row.fingerprint = None
    row.updated_at = dt.datetime.utcnow()
    db.session.flush()
    return row.version

"""Запись и чтение истории изменений сущностей (было → стало).

Журнал аудита отвечает на вопрос «кто что делал», а эта история — «что именно
изменилось в записи». Разбор правки структуры или настроек без diff неудобен:
по факту действия не видно, какое поле поменяли и на что.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from flask import session

from app.extensions import db
from app.models import EntityHistoryEntry


def _actor() -> tuple[int | None, str]:
    """Кто меняет: текущая сессия, если она есть."""
    uid = session.get("user_id")
    login = session.get("login") or ""
    if uid and not login:
        from app.models import User

        user = db.session.get(User, uid)
        login = user.login if user else ""
    return uid, login


def record(entity_type: str, entity_id: Any, action: str,
           changes: dict[str, dict[str, Any]] | None = None) -> EntityHistoryEntry:
    """Записать изменение сущности.

    changes — словарь вида ``{"поле": {"from": было, "to": стало}}``. Пустые
    изменения не пишутся: вызов без изменений вернёт запись с пустым diff,
    что только засоряет историю.
    """
    actor_id, actor_login = _actor()
    entry = EntityHistoryEntry(
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        actor_id=actor_id,
        actor_login=actor_login,
        changes=changes or {},
        at=dt.datetime.utcnow(),
    )
    db.session.add(entry)
    return entry


def diff(before: dict[str, Any], after: dict[str, Any],
         fields: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Собрать diff двух состояний: только поля, которые действительно изменились.

    Сравнение — по приведённым к строке значениям, чтобы ``None`` и ``""``
    не считались разными состояниями одного и того же пустого поля.
    """
    keys = fields if fields is not None else sorted(set(before) | set(after))
    result: dict[str, dict[str, Any]] = {}
    for key in keys:
        old = before.get(key)
        new = after.get(key)
        if str(old if old is not None else "") != str(new if new is not None else ""):
            result[key] = {"from": old, "to": new}
    return result


def payload(entry: EntityHistoryEntry) -> dict:
    """Запись истории в виде для интерфейса."""
    return {
        "id": entry.id,
        "at": entry.at.isoformat(),
        "entityType": entry.entity_type,
        "entityId": entry.entity_id,
        "action": entry.action,
        "actorId": entry.actor_id,
        "actorLogin": entry.actor_login or "",
        "changes": entry.changes or {},
    }

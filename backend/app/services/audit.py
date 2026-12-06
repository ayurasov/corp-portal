"""Журнал аудита изменений (по мотивам entity_history todo-planner)."""

from flask import session

from app.extensions import db
from app.models import AuditEvent


def log(action: str, entity: str, entity_id=None, details: dict | None = None) -> None:
    """Записывает и фиксирует событие от имени текущей сессии. Не бросает исключений."""
    try:
        db.session.add(AuditEvent(
            actor_login=session.get("login", "") or "",
            action=action[:64],
            entity=entity[:48],
            entity_id=str(entity_id)[:48] if entity_id is not None else None,
            details=details,
        ))
        db.session.commit()
    except Exception:  # noqa: BLE001 — аудит не должен ломать основной запрос
        db.session.rollback()


def actor_login() -> str:
    return session.get("login", "") or ""

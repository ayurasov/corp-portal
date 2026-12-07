"""API журнала синхронизации (релиз 1.7.0).

Доступ — по полномочию «Интеграции». Веб-приложение к источнику не обращается:
ручной запуск ставит задание в очередь, которую разбирает воркер.
"""

from __future__ import annotations

from flask import jsonify, request, session

from app.extensions import db
from app.models import SyncChange, SyncRun, User
from app.services import audit
from app.services.permission_service import require_capability
from app.sync import journal, sources, sync_bp
from app.sync.types import (ACTION_CONFLICT, RESOLUTION_PORTAL,
                            RESOLUTION_SOURCE, SOURCE_ALL, SOURCE_RECONCILE)

ERROR_INVALID = "invalid_request"
ERROR_NOT_FOUND = "not_found"

# Сколько записей журнала отдаём за один раз.
MAX_PER_PAGE = 100


def _current_login() -> str | None:
    uid = session.get("user_id")
    user = db.session.get(User, uid) if uid else None
    return user.login if user else None


def _invalid(message: str):
    return jsonify(error=ERROR_INVALID, message=message), 400


def _per_page() -> int:
    try:
        value = int(request.args.get("perPage") or 20)
    except (TypeError, ValueError):
        value = 20
    return max(1, min(MAX_PER_PAGE, value))


def _page() -> int:
    try:
        return max(1, int(request.args.get("page") or 1))
    except (TypeError, ValueError):
        return 1


@sync_bp.route("/sources", methods=["GET"])
@require_capability("integrations.manage")
def list_sources():
    """Источники синхронизации и последний запуск по каждому."""
    items = []
    for spec in sources.SOURCES:
        payload = next(item for item in sources.sources_payload()
                       if item["name"] == spec.name)
        last = journal.last_run(spec.name)
        payload["lastRun"] = journal.run_payload(last) if last else None
        items.append(payload)
    queued = SyncRun.query.filter_by(status="queued").count()
    return jsonify(items=items, queued=queued)


@sync_bp.route("/runs", methods=["GET"])
@require_capability("integrations.manage")
def list_runs():
    """Журнал запусков: по источнику и статусу, постранично."""
    query = SyncRun.query
    source = (request.args.get("source") or "").strip()
    status = (request.args.get("status") or "").strip()
    if source:
        query = query.filter_by(source=source)
    if status:
        query = query.filter_by(status=status)
    total = query.count()
    per_page = _per_page()
    page = _page()
    runs = (query.order_by(SyncRun.created_at.desc(), SyncRun.id.desc())
            .offset((page - 1) * per_page).limit(per_page).all())
    return jsonify(items=[journal.run_payload(run) for run in runs],
                   total=total, page=page, perPage=per_page,
                   pages=max(1, (total + per_page - 1) // per_page))


@sync_bp.route("/runs", methods=["POST"])
@require_capability("integrations.manage")
def request_run():
    """Ручной запуск: поставить задание в очередь воркера."""
    data = request.get_json(silent=True) or {}
    source = (data.get("source") or "").strip()
    allowed = {spec.name for spec in sources.enabled_sources()} | {SOURCE_ALL,
                                                                   SOURCE_RECONCILE}
    if source not in allowed:
        return _invalid("Неизвестный источник синхронизации")
    run = journal.request_manual_run(source, _current_login())
    audit.log("sync.requested", "sync_run", run.id, details={"source": source})
    return jsonify(journal.run_payload(run)), 201


@sync_bp.route("/runs/<int:run_id>", methods=["GET"])
@require_capability("integrations.manage")
def get_run(run_id):
    """Один запуск со списком изменений."""
    run = db.session.get(SyncRun, run_id)
    if run is None:
        return jsonify(error=ERROR_NOT_FOUND, message="Запуск не найден"), 404
    return jsonify(journal.run_payload(run, with_changes=True))


@sync_bp.route("/conflicts", methods=["GET"])
@require_capability("integrations.manage")
def list_conflicts():
    """Конфликты: неразрешённые или все."""
    resolved = (request.args.get("resolved") or "0").strip().lower()
    query = SyncChange.query.filter_by(action=ACTION_CONFLICT)
    if resolved not in ("1", "true", "all"):
        query = query.filter(SyncChange.resolution.is_(None))
    source = (request.args.get("source") or "").strip()
    if source:
        query = query.filter_by(source=source)
    total = query.count()
    per_page = _per_page()
    page = _page()
    items = (query.order_by(SyncChange.created_at.desc(), SyncChange.id.desc())
             .offset((page - 1) * per_page).limit(per_page).all())
    return jsonify(items=[journal.change_payload(change) for change in items],
                   total=total, page=page, perPage=per_page,
                   pages=max(1, (total + per_page - 1) // per_page))


@sync_bp.route("/conflicts/<int:change_id>/resolve", methods=["POST"])
@require_capability("integrations.manage")
def resolve_conflict(change_id):
    """Разрешить конфликт: взять значение источника или оставить портальное."""
    change = db.session.get(SyncChange, change_id)
    if change is None:
        return jsonify(error=ERROR_NOT_FOUND, message="Конфликт не найден"), 404
    data = request.get_json(silent=True) or {}
    choice = (data.get("choice") or "").strip().lower()
    if choice not in (RESOLUTION_SOURCE, RESOLUTION_PORTAL):
        return _invalid("Решение должно быть source или portal")
    try:
        journal.resolve_conflict(change, choice, _current_login())
    except ValueError as exc:
        return _invalid(str(exc))
    except LookupError as exc:
        return jsonify(error=ERROR_NOT_FOUND, message=str(exc)), 404
    audit.log("sync.conflict_resolved", "sync_change", change.id,
              details={"choice": choice, "source": change.source})
    return jsonify(journal.change_payload(change))


@sync_bp.route("/reconcile", methods=["GET"])
@require_capability("integrations.manage")
def reconcile_report():
    """Последний отчёт сверки списков источника."""
    run = journal.last_run(SOURCE_RECONCILE)
    if run is None:
        return jsonify(items=[], generatedAt=None,
                       message="Сверка ещё не выполнялась")
    return jsonify(items=(run.details or {}).get("lists", []),
                   generatedAt=run.finished_at.isoformat() if run.finished_at else None,
                   runId=run.id)

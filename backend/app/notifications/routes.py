"""Уведомления пользователя: лента, прочтение, настройки."""

from flask import jsonify, request, session

from app.auth.security import current_user_id, login_required
from app.extensions import db
from app.models import Notification
from app.notifications import notifications_bp
from app.services import notification_service


def _payload(n: Notification) -> dict:
    return {
        "id": n.id,
        "type": n.type,
        "title": n.title,
        "body": n.body,
        "read": n.read,
        "createdAt": n.created_at.isoformat(),
    }


@notifications_bp.route("", methods=["GET"])
@login_required
def list_notifications():
    notification_service.generate_birthday_digest(session["user_id"])
    limit = min(int(request.args.get("limit", 30) or 30), 100)
    unread_only = request.args.get("unread") == "1"
    query = Notification.query.filter_by(user_id=current_user_id())
    if unread_only:
        query = query.filter_by(read=False)
    items = query.order_by(Notification.created_at.desc(),
                           Notification.id.desc()).limit(limit).all()
    unread = Notification.query.filter_by(user_id=current_user_id(), read=False).count()
    return jsonify(items=[_payload(n) for n in items], unread=unread)


@notifications_bp.route("/<int:notification_id>", methods=["PATCH"])
@login_required
def mark_read(notification_id):
    n = db.session.get(Notification, notification_id)
    if n is None or n.user_id != current_user_id():
        return jsonify(error="not_found", message="Уведомление не найдено"), 404
    n.read = True
    db.session.commit()
    return "", 204


@notifications_bp.route("/mark-all-read", methods=["POST"])
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user_id(), read=False).update(
        {"read": True}, synchronize_session=False
    )
    db.session.commit()
    return "", 204


@notifications_bp.route("/settings", methods=["GET"])
@login_required
def get_settings():
    catalogue = [
        {"type": k, "label": v["label"], "default": v["default"]}
        for k, v in notification_service.CATALOGUE.items()
    ]
    return jsonify(catalogue=catalogue,
                   settings=notification_service.get_settings(current_user_id()))


@notifications_bp.route("/settings", methods=["PUT"])
@login_required
def update_settings():
    data = request.get_json(silent=True) or {}
    settings = notification_service.save_settings(current_user_id(), data)
    return jsonify(settings=settings)

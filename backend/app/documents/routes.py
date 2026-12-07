"""API документов: библиотека, стриминг с Range, загрузка (админ)."""

from urllib.parse import quote

from flask import jsonify, make_response, request, session

from app.auth.security import admin_required, login_required
from app.documents import documents_bp
from app.extensions import db
from app.models import DocumentFile, User
from app.services import audit, document_service, notification_service


def _current_login():
    uid = session.get("user_id")
    user = db.session.get(User, uid) if uid else None
    return user.login if user else None


def _current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None


def _payload(d: DocumentFile) -> dict:
    return {
        "id": d.id,
        "title": d.title,
        "fileName": d.file_name,
        "category": d.category or None,
        "mimeType": d.mime_type,
        "size": d.size,
        "policyId": d.policy_id,
        "uploadedBy": d.uploaded_by,
        "createdAt": d.created_at.isoformat() if d.created_at else None,
        "inline": document_service.is_inline(d),
        "contentUrl": f"/api/documents/{d.id}/content",
    }


@documents_bp.route("", methods=["GET"])
@login_required
def list_documents():
    query = DocumentFile.query
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    policy_id = request.args.get("policyId")
    if q:
        query = query.filter(DocumentFile.title.ilike(f"%{q}%"))
    if category:
        query = query.filter_by(category=category)
    if policy_id:
        query = query.filter_by(policy_id=int(policy_id))
    user = _current_user()
    items = [d for d in query.order_by(DocumentFile.title).all()
             if document_service.can_see_document(user, d)]
    return jsonify(items=[_payload(d) for d in items])


@documents_bp.route("/export", methods=["GET"])
@login_required
def export_documents():
    from app.portal.routes import _csv_response

    user = _current_user()
    rows = [
        [d.title, d.category or "", d.file_name, d.size, d.uploaded_by or "",
         d.created_at.strftime("%d.%m.%Y") if d.created_at else ""]
        for d in DocumentFile.query.order_by(DocumentFile.category, DocumentFile.title).all()
        if document_service.can_see_document(user, d)
    ]
    return _csv_response(rows, ["Название", "Категория", "Файл", "Размер, байт",
                                "Загрузил", "Дата"], "documents.csv")


@documents_bp.route("/categories", methods=["GET"])
@login_required
def categories():
    user = _current_user()
    rows = db.session.query(DocumentFile.category).distinct().all()
    visible_cats = {
        d.category for d in DocumentFile.query.all()
        if d.category and document_service.can_see_document(user, d)
    }
    return jsonify(items=sorted(c for c in visible_cats if c))


@documents_bp.route("/<int:doc_id>/preview", methods=["GET"])
@login_required
def preview(doc_id):
    """Быстрый просмотр: pdf отдаётся как есть, офисные форматы конвертируются
    в PDF (LibreOffice headless) и кэшируются по sha256 блоба."""
    from app.services import preview_service

    d = db.session.get(DocumentFile, doc_id)
    if d is None or not document_service.can_see_document(_current_user(), d):
        return jsonify(error="not_found", message="Документ не найден"), 404
    try:
        path = preview_service.preview_pdf_path(d)
    except preview_service.PreviewUnavailable as exc:
        return jsonify(error="preview_unavailable", message=str(exc)), 422
    if path is None:
        # оригинал уже pdf — отдаём inline
        return content(doc_id)

    from flask import send_file
    resp = send_file(path, mimetype="application/pdf")
    resp.headers["Content-Disposition"] = f"inline; filename*=UTF-8''{quote('просмотр-' + d.file_name + '.pdf')}"
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


@documents_bp.route("/<int:doc_id>/content", methods=["GET"])
@login_required
def content(doc_id):
    d = db.session.get(DocumentFile, doc_id)
    if d is None or not document_service.can_see_document(_current_user(), d):
        return jsonify(error="not_found", message="Документ не найден"), 404

    etag = f'"{d.blob.sha256[:32]}"'
    if request.headers.get("If-None-Match") == etag:
        return "", 304

    size = d.size
    range_header = request.headers.get("Range", "")
    status = 200
    start, end = 0, size - 1
    headers = {
        "ETag": etag,
        "Accept-Ranges": "bytes",
        "Content-Disposition": f'{"inline" if document_service.is_inline(d) else "attachment"}; '
                               f"filename*=UTF-8''{quote(d.file_name)}",
        "Cache-Control": "private, max-age=86400",
    }
    if range_header.startswith("bytes="):
        try:
            lo_s, _, hi_s = range_header[6:].partition("-")
            start = int(lo_s) if lo_s else 0
            end = int(hi_s) if hi_s else size - 1
            end = min(end, size - 1)
            if start > end or start >= size:
                raise ValueError
            status = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        except ValueError:
            return make_response(jsonify(error="range_error", message="Некорректный Range"), 416)

    resp = make_response(
        b"".join(document_service.iter_chunks(d.blob_id, start, end)),
        status,
    )
    for k, v in headers.items():
        resp.headers[k] = v
    resp.headers["Content-Type"] = d.mime_type
    resp.headers["Content-Length"] = str(end - start + 1)
    return resp


@documents_bp.route("", methods=["POST"])
@admin_required
def upload():
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify(error="invalid_request", message="Файл не передан"), 400
    title = (request.form.get("title") or "").strip() or file.filename
    category = (request.form.get("category") or "").strip()
    policy_id = request.form.get("policyId")
    try:
        d = document_service.save_document(
            title=title,
            file_name=file.filename,
            content=file.read(),
            category=category,
            policy_id=int(policy_id) if policy_id else None,
            uploaded_by=_current_login(),
        )
        db.session.commit()
        audit.log("documents.uploaded", "document", d.id, details={"file": d.file_name})
        notification_service.notify_all("document.published", f"Новый документ: {d.title}",
                                        f"Категория: {d.category or '—'}")
        return jsonify(_payload(d)), 201
    except document_service.DocumentStorageError as e:
        db.session.rollback()
        return jsonify(error="invalid_file", message=str(e)), 400


@documents_bp.route("/<int:doc_id>", methods=["DELETE"])
@admin_required
def delete(doc_id):
    d = db.session.get(DocumentFile, doc_id)
    if d is None:
        return jsonify(error="not_found", message="Документ не найден"), 404
    audit.log("documents.deleted", "document", d.id, details={"file": d.file_name})
    db.session.delete(d)
    db.session.commit()
    return "", 204

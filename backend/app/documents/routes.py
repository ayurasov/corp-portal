"""API документов: библиотека, стриминг с Range, загрузка (documents.manage)."""

from urllib.parse import quote

from flask import jsonify, make_response, request, session
from sqlalchemy import or_

from app.auth.security import login_required
from app.documents import documents_bp
from app.extensions import db
from app.models import DocumentFile, DocumentText, PolicyDocument, User
from app.services import audit, document_service, notification_service
from app.services.document_text_index import content_snippet
from app.services.permission_service import require_capability
from app.text_utils import normalize_like, normalize_text

# Область поиска по библиотеке:
#   title   — по названию (по умолчанию, поведение прежнее);
#   content — только по тексту содержимого файла;
#   all     — название, имя файла, категория, описание и содержимое.
SEARCH_SCOPES = ("title", "content", "all")


def _current_login():
    uid = session.get("user_id")
    user = db.session.get(User, uid) if uid else None
    return user.login if user else None


def _current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None


def _payload(d: DocumentFile, matched_in: list[str] | None = None,
             snippet: str | None = None) -> dict:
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
        "description": d.description or "",
        "archivedAt": d.archived_at.isoformat() if d.archived_at else None,
        "archived": d.archived_at is not None,
        # Где найден документ и фрагмент совпадения (поиск по содержимому).
        "matchedIn": matched_in or [],
        "snippet": snippet,
    }


def _archived_requested() -> bool:
    """Запрошен ли архивный режим списка (?archived=1)."""
    return (request.args.get("archived") or "").strip().lower() in ("1", "true")


def _search_scope() -> str:
    """Область поиска из параметра scope (title | content | all)."""
    scope = (request.args.get("scope") or "").strip().lower()
    return scope if scope in SEARCH_SCOPES else "title"


def _matches(value: str | None, needle: str) -> bool:
    """Есть ли запрос в значении поля (без учёта регистра)."""
    return bool(needle) and needle in (value or "").lower()


@documents_bp.route("", methods=["GET"])
@login_required
def list_documents():
    from app.table_query import apply_page, parse_page, parse_per_page, parse_sort

    query = DocumentFile.query
    q = (request.args.get("q") or "").strip()
    scope = _search_scope()
    category = (request.args.get("category") or "").strip()
    policy_id = request.args.get("policyId")
    # Нормализованный запрос — так же, как нормализован текст в индексе.
    needle = normalize_text(q).lower()
    like_needle = normalize_like(q).lower()
    if q:
        if scope == "content":
            # только совпадения в тексте содержимого
            query = query.filter(DocumentFile.text.has(
                DocumentText.text_norm.like(f"%{like_needle}%", escape="\\")))
        elif scope == "all":
            query = query.filter(or_(
                DocumentFile.title.ilike(f"%{q}%"),
                DocumentFile.file_name.ilike(f"%{q}%"),
                DocumentFile.category.ilike(f"%{q}%"),
                DocumentFile.description.ilike(f"%{q}%"),
                DocumentFile.text.has(
                    DocumentText.text_norm.like(f"%{like_needle}%", escape="\\")),
            ))
        else:
            query = query.filter(DocumentFile.title.ilike(f"%{q}%"))
    if category:
        query = query.filter_by(category=category)
    if policy_id:
        query = query.filter_by(policy_id=int(policy_id))
    user = _current_user()
    # видимость — условием запроса: иначе не посчитать общее число
    query = query.filter(document_service.visible_documents_filter(user))
    # по умолчанию — действующие документы; с ?archived=1 — архивные
    query = query.filter(document_service.archived_filter(_archived_requested()))
    order, _sort_key, _sort_dir = parse_sort(
        request.args,
        {"title": DocumentFile.title, "size": DocumentFile.size,
         "createdAt": DocumentFile.created_at, "category": DocumentFile.category},
        default_key="title")
    query = query.order_by(*order, DocumentFile.id.asc())
    page = parse_page(request.args.get("page"))
    per_page = parse_per_page(request.args.get("perPage"))
    items, meta = apply_page(query, page=page, per_page=per_page)
    # тексты содержимого для страницы — одним запросом
    texts = {}
    if items and scope in ("content", "all"):
        rows = (DocumentText.query
                .filter(DocumentText.file_id.in_([d.id for d in items]))
                .all())
        texts = {row.file_id: row for row in rows}
    payload = []
    for d in items:
        matched = []
        if needle:
            if scope == "content":
                fields = ()
            elif scope == "all":
                fields = ("title", "fileName", "category", "description")
            else:
                fields = ("title",)
            values = {"title": d.title, "fileName": d.file_name,
                      "category": d.category, "description": d.description}
            matched.extend(name for name in fields if _matches(values[name], needle))
        snippet = None
        record = texts.get(d.id)
        if record is not None and _matches(record.text_norm, needle):
            matched.append("content")
            snippet = content_snippet(record.text_norm, needle)
        payload.append(_payload(d, matched, snippet))
    return jsonify(items=payload, **meta)


@documents_bp.route("/text-index", methods=["GET"])
@require_capability("documents.manage")
def text_index_status():
    """Состояние индекса текста содержимого документов."""
    from app.services import document_text_index

    return jsonify(document_text_index.index_status())


@documents_bp.route("/export", methods=["GET"])
@login_required
def export_documents():
    from app.portal.routes import _csv_response

    user = _current_user()
    rows = [
        [d.title, d.category or "", d.file_name, d.size, d.uploaded_by or "",
         d.description or "",
         d.created_at.strftime("%d.%m.%Y") if d.created_at else ""]
        for d in DocumentFile.query
        .filter(document_service.archived_filter(False))
        .order_by(DocumentFile.category, DocumentFile.title).all()
        if document_service.can_see_document(user, d)
    ]
    return _csv_response(rows, ["Название", "Категория", "Файл", "Размер, байт",
                                "Загрузил", "Описание", "Дата"], "documents.csv")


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
@require_capability("documents.manage")
def upload():
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify(error="invalid_request", message="Файл не передан"), 400
    title = (request.form.get("title") or "").strip() or file.filename
    category = (request.form.get("category") or "").strip()
    description = (request.form.get("description") or "").strip()
    policy_id = request.form.get("policyId")
    try:
        d = document_service.save_document(
            title=title,
            file_name=file.filename,
            content=file.read(),
            category=category,
            description=description,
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


@documents_bp.route("/<int:doc_id>", methods=["PATCH"])
@require_capability("documents.manage")
def update(doc_id):
    """Правка карточки документа: название, категория, описание, привязка
    к положению.

    Сам файл не заменяется — для этого документ загружают заново:
    подменять содержимое у уже разосланного документа опаснее, чем
    завести новую версию.
    """
    d = db.session.get(DocumentFile, doc_id)
    if d is None:
        return jsonify(error="not_found", message="Документ не найден"), 404
    data = request.get_json(silent=True) or {}
    changed = []
    if "title" in data:
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify(error="invalid_request", message="Укажите название"), 400
        if title[:255] != d.title:
            changed.append("title")
        d.title = title[:255]
    if "category" in data:
        category = (data.get("category") or "").strip()[:120]
        if category != (d.category or ""):
            changed.append("category")
        d.category = category or None
    if "description" in data:
        description = (data.get("description") or "").strip()[:document_service.MAX_DESCRIPTION]
        if description != (d.description or ""):
            changed.append("description")
        d.description = description
    if "policyId" in data:
        policy_id = data.get("policyId")
        try:
            policy_id = int(policy_id) if policy_id not in (None, "") else None
        except (TypeError, ValueError):
            return jsonify(error="invalid_request", message="Некорректный номер положения"), 400
        if policy_id is not None and db.session.get(PolicyDocument, policy_id) is None:
            return jsonify(error="invalid_request", message="Положение не найдено"), 400
        if policy_id != d.policy_id:
            changed.append("policyId")
        d.policy_id = policy_id
    db.session.commit()
    audit.log("documents.updated", "document", d.id,
              details={"fields": ",".join(changed) or "-"})
    return jsonify(_payload(d))


@documents_bp.route("/<int:doc_id>/archive", methods=["POST"])
@require_capability("documents.manage")
def archive(doc_id):
    """Убрать документ в архив: он скрыт из списка, но не удалён."""
    d = db.session.get(DocumentFile, doc_id)
    if d is None:
        return jsonify(error="not_found", message="Документ не найден"), 404
    if d.archived_at is None:
        document_service.archive_document(d)
        db.session.commit()
        audit.log("documents.archived", "document", d.id, details={"file": d.file_name})
    return jsonify(_payload(d))


@documents_bp.route("/<int:doc_id>/restore", methods=["POST"])
@require_capability("documents.manage")
def restore(doc_id):
    """Вернуть документ из архива в общий список."""
    d = db.session.get(DocumentFile, doc_id)
    if d is None:
        return jsonify(error="not_found", message="Документ не найден"), 404
    if d.archived_at is not None:
        document_service.restore_document(d)
        db.session.commit()
        audit.log("documents.restored", "document", d.id, details={"file": d.file_name})
    return jsonify(_payload(d))


@documents_bp.route("/<int:doc_id>", methods=["DELETE"])
@require_capability("documents.manage")
def delete(doc_id):
    d = db.session.get(DocumentFile, doc_id)
    if d is None:
        return jsonify(error="not_found", message="Документ не найден"), 404
    audit.log("documents.deleted", "document", d.id, details={"file": d.file_name})
    db.session.delete(d)
    db.session.commit()
    return "", 204

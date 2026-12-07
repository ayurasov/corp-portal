"""Сервис файлового хранилища документов (паттерн attachment_service из todo-planner).

Контент — неизменяемые blob'ы с чанками по 1 МБ и дедупликацией по sha256;
несколько документов могут ссылаться на один blob. Сервис не коммитит
транзакцию — владельцем является роут.
"""

import datetime as dt
import hashlib

from sqlalchemy import false, true

from app.extensions import db
from app.models import DocumentBlob, DocumentBlobChunk, DocumentFile

CHUNK_SIZE = 1024 * 1024
MAX_BYTES = 100 * 1024 * 1024
# Описание документа — короткая аннотация файла, длиннее не имеет смысла.
MAX_DESCRIPTION = 2000

# расширение → (mime, inline-превью в браузере)
ALLOWED_TYPES = {
    "pdf": ("application/pdf", True),
    "png": ("image/png", True),
    "jpg": ("image/jpeg", True),
    "jpeg": ("image/jpeg", True),
    "gif": ("image/gif", True),
    "txt": ("text/plain; charset=utf-8", True),
    "doc": ("application/msword", False),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", False),
    "xls": ("application/vnd.ms-excel", False),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", False),
    "ppt": ("application/vnd.ms-powerpoint", False),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", False),
    "zip": ("application/zip", False),
    "rtf": ("application/rtf", False),
    "odt": ("application/vnd.oasis.opendocument.text", False),
}


class DocumentStorageError(ValueError):
    pass


def _ext(file_name: str) -> str:
    return file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""


def get_or_create_blob(content: bytes) -> DocumentBlob:
    """Дедупликация: blob с тем же sha256 переиспользуется."""
    digest = hashlib.sha256(content).hexdigest()
    blob = DocumentBlob.query.filter_by(sha256=digest).first()
    if blob is not None:
        return blob
    blob = DocumentBlob(sha256=digest, size=len(content))
    db.session.add(blob)
    db.session.flush()
    for idx in range(0, len(content), CHUNK_SIZE):
        db.session.add(DocumentBlobChunk(blob_id=blob.id, idx=idx // CHUNK_SIZE,
                                         data=content[idx:idx + CHUNK_SIZE]))
    db.session.flush()
    return blob


def save_document(*, title: str, file_name: str, content: bytes, category: str = "",
                  policy_id=None, uploaded_by: str = None,
                  description: str = "") -> DocumentFile:
    if not content:
        raise DocumentStorageError("Файл пуст")
    if len(content) > MAX_BYTES:
        raise DocumentStorageError("Файл больше допустимого размера")
    ext = _ext(file_name)
    if ext not in ALLOWED_TYPES:
        raise DocumentStorageError(f"Тип файлов .{ext} не поддерживается")
    mime, _inline = ALLOWED_TYPES[ext]
    blob = get_or_create_blob(content)
    doc = DocumentFile(
        title=title or file_name,
        file_name=file_name,
        category=category or "",
        mime_type=mime,
        size=blob.size,
        policy_id=policy_id,
        blob_id=blob.id,
        uploaded_by=uploaded_by,
        description=(description or "")[:MAX_DESCRIPTION],
    )
    db.session.add(doc)
    db.session.flush()
    # Индекс текста содержимого: по нему работает поиск по содержимому.
    # Ошибка индексации не должна ломать загрузку документа.
    try:
        from app.services.document_text_index import index_document

        index_document(doc)
    except Exception:  # noqa: BLE001 — индекс не обязателен для загрузки
        pass
    return doc


def read_blob(doc: DocumentFile) -> bytes:
    return b"".join(chunk.data for chunk in
                    DocumentBlobChunk.query.filter_by(blob_id=doc.blob_id).order_by(DocumentBlobChunk.idx))


def iter_chunks(blob_id: int, start: int = 0, end: int | None = None):
    """Построчная выдача чанков для стриминга (поддержка Range)."""
    offset = 0
    for chunk in DocumentBlobChunk.query.filter_by(blob_id=blob_id).order_by(DocumentBlobChunk.idx):
        chunk_start = offset
        chunk_end = offset + len(chunk.data) - 1
        offset += len(chunk.data)
        if end is not None and chunk_start > end:
            break
        if chunk_end < start:
            continue
        lo = max(start, chunk_start) - chunk_start
        hi = (min(end, chunk_end) - chunk_start + 1) if end is not None else len(chunk.data)
        yield chunk.data[lo:hi]


def is_inline(doc: DocumentFile) -> bool:
    entry = ALLOWED_TYPES.get(_ext(doc.file_name))
    return bool(entry and entry[1])


def archived_filter(archived_only: bool):
    """Условие отбора по архиву.

    По умолчанию показываются действующие документы; с признаком архива —
    только архивные. Фильтры и поиск работают в обоих режимах.
    """
    if archived_only:
        return DocumentFile.archived_at.isnot(None)
    return DocumentFile.archived_at.is_(None)


def archive_document(doc: DocumentFile) -> DocumentFile:
    """Убрать документ в архив: он скрыт из списка, но не удалён."""
    if doc.archived_at is None:
        doc.archived_at = dt.datetime.utcnow()
    return doc


def restore_document(doc: DocumentFile) -> DocumentFile:
    """Вернуть документ из архива в общий список."""
    doc.archived_at = None
    return doc


def user_focus_department(user) -> str | None:
    """Подразделение пользователя через привязку к сотруднику."""
    if user is None or user.employee_id is None:
        return None
    from app.models import Department, Employee

    emp = db.session.get(Employee, user.employee_id)
    if emp is None or emp.department_id is None:
        return None
    dept = db.session.get(Department, emp.department_id)
    return dept.name if dept else None


def can_see_document(user, doc: DocumentFile) -> bool:
    """Видимость файла: управляющие документами видят всё; файлы без привязки
    к положению — все; привязанные — по фокус-группам положения
    («Вся компания» или подразделение пользователя)."""
    from app.services.permission_service import has_capability

    if user is None:
        return False
    if has_capability(user.id, "documents.manage"):
        return True
    if doc.policy_id is None:
        return True
    policy = doc.policy
    if policy is None:
        return True
    groups = [g.strip() for g in (policy.focus_groups or "").split(";") if g.strip()]
    if not groups or any(g.lower() in {"вся компания", "все"} for g in groups):
        return True
    dept = user_focus_department(user)
    return bool(dept and dept in groups)


def visible_documents_filter(user):
    """SQL-условие видимости файлов — то же правило, что can_see_document.

    Нужно для постраничной выдачи: общее число и сортировка считаются
    по базе, поэтому отсечение по правам должно быть выражено запросом,
    а не проверкой каждой записи в Python.

    Список допустимых положений вычисляется на Python: сравнение имён
    отделов и фокус-групп регистрозависимо и зависит от языка collation,
    поэтому переносить его в SQL нельзя — SQLite, например, не
    приводит регистр кириллицы в lower(). Положений немного (сотни),
    а файлов — тысячи, поэтому выгодно отсечь по списку идентификаторов.
    """
    from sqlalchemy import or_

    from app.models import DocumentFile, PolicyDocument
    from app.services.permission_service import has_capability

    if user is None:
        return false()
    if has_capability(user.id, "documents.manage"):
        return true()

    dept = user_focus_department(user)
    allowed = []
    known = set()
    for pid, groups_raw in (PolicyDocument.query
                            .with_entities(PolicyDocument.id, PolicyDocument.focus_groups)
                            .all()):
        known.add(pid)
        groups = [g.strip() for g in (groups_raw or "").split(";") if g.strip()]
        if not groups or any(g.lower() in {"вся компания", "все"} for g in groups):
            allowed.append(pid)
        elif dept and dept in groups:
            allowed.append(pid)

    # файл без привязки к положению виден всем; файл с несуществующим
    # положением — тоже (как в can_see_document)
    orphans = [pid for (pid,) in (DocumentFile.query
                                  .with_entities(DocumentFile.policy_id)
                                  .filter(DocumentFile.policy_id.isnot(None))
                                  .distinct().all())
               if pid not in known]
    allowed.extend(orphans)

    return or_(DocumentFile.policy_id.is_(None),
               DocumentFile.policy_id.in_(allowed))

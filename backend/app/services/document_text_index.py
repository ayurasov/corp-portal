"""Индекс текста содержимого документов: извлечение, нормализация и хранение.

Текст кладётся в таблицу document_texts уже нормализованным и в нижнем
регистре: `lower()` в SQLite не приводит кириллицу, поэтому регистр
приводится на стороне Python, а запрос ищется обычным LIKE — одинаково
в SQLite и Postgres.

Сервис не коммитит транзакцию — владельцем является вызывающий код.
"""

import datetime as dt

from sqlalchemy import func, select

from app.extensions import db
from app.models import DocumentFile, DocumentText
from app.services.text_extract import MAX_CHARS, extract_text
from app.text_utils import normalize_text

# Длина фрагмента, который показывается рядом с найденным документом.
SNIPPET_CHARS = 180

# Статусы записи индекса.
STATUS_OK = "ok"
STATUS_EMPTY = "empty"
STATUS_UNSUPPORTED = "unsupported"
STATUS_ERROR = "error"

# Все статусы — в фиксированном порядке: так сводка всегда одинаковая.
STATUSES = (STATUS_OK, STATUS_EMPTY, STATUS_UNSUPPORTED, STATUS_ERROR)


def normalize_for_index(text: str) -> str:
    """Нормализация текста для индекса: канонический вид и нижний регистр."""
    return normalize_text(text).lower()


def content_snippet(text_norm: str, needle: str) -> str | None:
    """Фрагмент нормализованного текста вокруг первого совпадения.

    Нужен для подсказки в выдаче поиска: видно, где именно в документе
    встретилось слово. Текст нормализованный, поэтому читается хуже, чем
    оригинал, — но совпадает с тем, что ищет база.
    """
    if not text_norm or not needle:
        return None
    position = text_norm.find(needle)
    if position < 0:
        return None
    start = max(0, position - SNIPPET_CHARS // 3)
    end = min(len(text_norm), start + SNIPPET_CHARS)
    chunk = text_norm[start:end]
    if start > 0:
        chunk = "…" + chunk
    if end < len(text_norm):
        chunk = chunk + "…"
    return chunk.strip()


def analyze_document(doc: DocumentFile) -> tuple[str, str, str, str | None]:
    """Разбор содержимого документа без записи в базу.

    Возвращает (статус, нормализованный текст, extractor, текст ошибки).
    """
    try:
        content = _read_content(doc)
        text, extractor = extract_text(doc.file_name, content)
    except Exception as exc:  # noqa: BLE001 — содержимое файла не должно ломать портал
        return STATUS_ERROR, "", "", str(exc)[:255]
    text_norm = normalize_for_index(text)[:MAX_CHARS]
    if extractor == "none":
        return STATUS_UNSUPPORTED, "", extractor, None
    if not text_norm:
        return STATUS_EMPTY, "", extractor, None
    return STATUS_OK, text_norm, extractor, None


def index_document(doc: DocumentFile, *, force: bool = False) -> DocumentText | None:
    """Извлекает текст содержимого документа и обновляет запись индекса.

    force=False — уже проиндексированный документ не перечитывается,
    возвращается прежняя запись; force=True — текст извлекается заново.
    Ошибка извлечения не поднимается наружу: она пишется в статус «error»,
    чтобы загрузка документа не ломалась из-за содержимого файла.
    """
    record = doc.text
    if record is not None and not force:
        return record
    status, text_norm, extractor, error = analyze_document(doc)
    return _store(doc, record, status=status, text_norm=text_norm,
                  extractor=extractor, error=error)


def plan_missing(force: bool = False, limit: int | None = None) -> list[DocumentFile]:
    """Документы, которым нужен индекс: без записи в document_texts.

    С force=True — все документы (переиндексация).
    """
    query = DocumentFile.query
    if not force:
        indexed = select(DocumentText.file_id)
        query = query.filter(~DocumentFile.id.in_(indexed))
    query = query.order_by(DocumentFile.id)
    if limit is not None:
        query = query.limit(max(0, int(limit)))
    return query.all()


def index_missing(force: bool = False, limit: int | None = None) -> dict:
    """Доиндексирует документы без записи в индексе (или все — с force).

    Возвращает сводку {total, indexed, ok, empty, unsupported, error,
    skipped}. Транзакцию не коммитит — владелец вызывающий код.
    """
    docs = plan_missing(force=force, limit=limit)
    summary = {"total": len(docs), "indexed": 0, "ok": 0, "empty": 0,
               "unsupported": 0, "error": 0, "skipped": 0}
    for doc in docs:
        record = index_document(doc, force=True)
        if record is None:
            summary["skipped"] += 1
            continue
        summary["indexed"] += 1
        status = record.status
        summary[status] = summary.get(status, 0) + 1
    return summary


def index_status() -> dict:
    """Сводка по индексу: сколько документов и сколько проиндексировано."""
    total = DocumentFile.query.count()
    rows = (db.session.query(DocumentText.status, func.count(DocumentText.id))
            .group_by(DocumentText.status).all())
    by_status = {status: 0 for status in STATUSES}
    for status, count in rows:
        by_status[status] = count
    indexed = sum(by_status.values())
    last = db.session.query(func.max(DocumentText.indexed_at)).scalar()
    return {
        "total": total,
        "indexed": indexed,
        "byStatus": by_status,
        "lastIndexedAt": last.isoformat() if last else None,
    }


def _read_content(doc: DocumentFile) -> bytes:
    """Содержимое файла из чанков блоба."""
    from app.services.document_service import read_blob

    return read_blob(doc)


def _store(doc: DocumentFile, record: DocumentText | None, *, status: str,
           text_norm: str, extractor: str, error: str | None) -> DocumentText:
    """Записывает результат разбора в индекс (без коммита транзакции)."""
    if doc.id is None:
        db.session.flush()
    if record is None:
        record = DocumentText(file_id=doc.id)
        db.session.add(record)
        doc.text = record
    record.text_norm = text_norm
    record.char_count = len(text_norm)
    record.extractor = extractor
    record.status = status
    record.error = error
    record.indexed_at = dt.datetime.utcnow()
    db.session.flush()
    return record

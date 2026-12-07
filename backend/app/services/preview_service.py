"""Быстрый просмотр офисных документов: конвертация в PDF по требованию.

LibreOffice headless (в образе бэкенда) превращает doc/docx/xls/xlsx/ppt/…
в PDF при первом запросе; результат кэшируется по sha256 блоба
(instance/preview_cache). Оригинал не меняется, pdf всегда соответствует
загруженному содержимому (ключ — хэш, при замене файла кэш автоматически
не совпадает).
"""

import os
import subprocess
import tempfile
import unicodedata

from flask import current_app

from app.extensions import db
from app.models import DocumentFile

# Форматы, которые LibreOffice открывает и конвертирует в PDF
OFFICE_EXTENSIONS = {
    "doc", "docx", "rtf", "odt", "xls", "xlsx", "ods", "csv",
    "ppt", "pptx", "odp", "txt",
}
CONVERT_TIMEOUT_SECONDS = 90


class PreviewUnavailable(RuntimeError):
    """Конвертация не удалась или формат не поддерживается."""


def cache_dir() -> str:
    path = current_app.config.get("PREVIEW_CACHE_DIR") or os.path.join(
        current_app.instance_path, "preview_cache")
    os.makedirs(path, exist_ok=True)
    return path


def preview_supported(doc: DocumentFile) -> bool:
    if doc.mime_type == "application/pdf":
        return True
    ext = _ext(doc.file_name)
    return ext in OFFICE_EXTENSIONS


def preview_pdf_path(doc: DocumentFile) -> str | None:
    """Путь к PDF-версии документа (оригинал-pdf отдаётся напрямую — None).
    Конвертирует при первом обращении; кэш — по sha256 блоба."""
    if doc.mime_type == "application/pdf":
        return None

    ext = _ext(doc.file_name)
    if ext not in OFFICE_EXTENSIONS:
        raise PreviewUnavailable(f"Формат .{ext} не поддерживается для просмотра")

    target = os.path.join(cache_dir(), f"{doc.blob.sha256}.pdf")
    if os.path.isfile(target) and os.path.getsize(target) > 0:
        return target
    # недоконвертированный остаток прошлой попытки
    if os.path.exists(target):
        os.remove(target)

    # собираем содержимое из чанков блоба
    from app.services.document_service import iter_chunks
    content = b"".join(iter_chunks(doc.blob_id))
    if not content:
        raise PreviewUnavailable("Файл пуст")

    with tempfile.TemporaryDirectory(dir=cache_dir()) as tmp:
        # LibreOffice выбирает фильтр по расширению — сохраняем оригинальное
        src = os.path.join(tmp, _safe_name(doc.file_name, ext))
        with open(src, "wb") as fh:
            fh.write(content)
        try:
            subprocess.run(
                ["soffice", "--headless", "--nologo", "--nolockcheck",
                 "--convert-to", "pdf", "--outdir", tmp, src],
                check=True, capture_output=True, timeout=CONVERT_TIMEOUT_SECONDS)
        except FileNotFoundError as exc:
            raise PreviewUnavailable("Конвертация недоступна на сервере") from exc
        except subprocess.TimeoutExpired as exc:
            raise PreviewUnavailable("Документ не удалось преобразовать за отведённое время") from exc
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode(errors="ignore")[:200]
            raise PreviewUnavailable(f"Не удалось преобразовать документ: {detail}") from exc
        produced = os.path.join(tmp, f"{os.path.splitext(os.path.basename(src))[0]}.pdf")
        if not os.path.isfile(produced):
            raise PreviewUnavailable("Не удалось преобразовать документ")
        os.replace(produced, target)

    _rotate_cache(keep=200)
    return target


def _ext(file_name: str) -> str:
    return os.path.splitext(file_name or "")[1].lstrip(".").lower()


def _safe_name(file_name: str, ext: str) -> str:
    """Имя без спецсимволов; кириллицу оставляем (LibreOffice умеет),
    опасные для командной строки символы убираем."""
    name = unicodedata.normalize("NFC", os.path.basename(file_name or "doc"))
    keep = [ch for ch in name if ch.isalnum() or ch in " ._-()№"]
    base = "".join(keep).strip(" .") or "doc"
    return f"{base}.{ext}"


def _rotate_cache(keep: int) -> None:
    """Кэш не растёт бесконечно: старейшие файлы удаляются."""
    path = cache_dir()
    files = [(os.path.getmtime(os.path.join(path, f)), f)
             for f in os.listdir(path) if f.endswith(".pdf")]
    if len(files) <= keep:
        return
    for _, name in sorted(files)[:len(files) - keep]:
        try:
            os.remove(os.path.join(path, name))
        except OSError:
            pass

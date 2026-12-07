#!/usr/bin/env python3
"""Дозаполнение индекса текста содержимого документов (release 1.6.1).

Текст файла извлекается один раз при загрузке; этот скрипт нужен для
документов, загруженных до появления поиска по содержимому (или после
сбоя извлечения). Форматы: txt, docx, pptx, odt, xlsx, rtf, pdf и
legacy-форматы .doc/.xls/.ppt (через LibreOffice).

    python scripts/index_document_text.py [--dry-run] [--force] [--limit N]

  --dry-run — только показать, что будет проиндексировано, в БД не пишем;
  --force   — переиндексировать все документы, а не только те, у которых
             нет записи в индексе;
  --limit N — ограничить количество обработанных документов.

Подключение к БД — как в других скриптах: фабрика приложения берёт
конфигурацию из переменных окружения (DATABASE_URL), поэтому скрипт
одинаково работает в контейнере бэкенда и локально.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.services import document_text_index  # noqa: E402


def build_app():
    """Приложение для доступа к БД (конфигурация — из переменных окружения)."""
    return create_app()


def _format_summary(summary: dict) -> str:
    return (f"всего {summary['total']}, проиндексировано {summary['indexed']}, "
            f"ok {summary['ok']}, empty {summary['empty']}, "
            f"unsupported {summary['unsupported']}, error {summary['error']}, "
            f"пропущено {summary['skipped']}")


def run_index(app, force=False, limit=None, dry_run=False, stream=None) -> dict:
    """Доиндексирует документы; в пробном режиме ничего не пишет.

    Возвращает сводку {total, indexed, ok, empty, unsupported, error,
    skipped}. Требует активного контекста приложения.
    """
    stream = stream or sys.stdout
    print("Режим: " + ("пробный (--dry-run), в БД ничего не пишется"
                     if dry_run else "запись в БД"), file=stream)
    summary = {"total": 0, "indexed": 0, "ok": 0, "empty": 0,
               "unsupported": 0, "error": 0, "skipped": 0}
    docs = document_text_index.plan_missing(force=force, limit=limit)
    summary["total"] = len(docs)
    for doc in docs:
        if dry_run:
            status, _text, _extractor, error = document_text_index.analyze_document(doc)
        else:
            record = document_text_index.index_document(doc, force=True)
            if record is None:
                summary["skipped"] += 1
                continue
            status = record.status
            error = record.error
        summary["indexed"] += 1
        summary[status] = summary.get(status, 0) + 1
        if status == "error":
            print(f"    ошибка: {doc.file_name}: {error}", file=stream)
    if not dry_run:
        db.session.commit()
    print(f"Итого: {_format_summary(summary)}", file=stream)
    return summary


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Дозаполнение индекса текста содержимого документов.",
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="только показать изменения — в БД ничего не пишется")
    parser.add_argument("--force", action="store_true",
                        help="переиндексировать все документы, а не только новые")
    parser.add_argument("--limit", type=int, default=None,
                        help="ограничить количество обработанных документов")
    return parser.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    app = build_app()
    with app.app_context():
        run_index(app, force=args.force, limit=args.limit, dry_run=args.dry_run)


if __name__ == "__main__":
    main()

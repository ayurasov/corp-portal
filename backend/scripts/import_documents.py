#!/usr/bin/env python3
"""Импорт документов из выгрузки библиотеки старого портала (локально, без сети).

Источник — каталог instance/doclib2/ (файлы, скачанные read-only через WebDAV).
Категория = путь папки. Заголовок = имя файла без расширения. При возможности
документ привязывается к записи реестра положений по совпадению названия.

    python scripts/import_documents.py --dir instance/doclib2 [--wipe]
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import DocumentFile, PolicyDocument  # noqa: E402
from app.services import document_service  # noqa: E402


def norm(s: str) -> str:
    return re.sub(r"[^a-zа-яё0-9]+", "", (s or "").lower().replace("ё", "е"))


def match_policy(file_title: str, policies) -> int | None:
    """Попытка связать файл с положением: вхождение нормализованного названия."""
    n = norm(file_title)
    if len(n) < 8:
        return None
    best, best_len = None, 0
    for p in policies:
        np = norm(p.title)
        if len(np) >= 8 and (np in n or n in np):
            if len(np) > best_len:
                best, best_len = p.id, len(np)
    return best


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default="instance/doclib2")
    parser.add_argument("--wipe", action="store_true", help="удалить импортированные документы")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        if args.wipe:
            removed = DocumentFile.query.delete(synchronize_session=False)
            db.session.commit()
            print(f"удалено документов: {removed}")

        policies = PolicyDocument.query.all()
        files = sorted(p for p in Path(args.dir).rglob("*") if p.is_file())
        created = skipped = linked = errors = 0
        for path in files:
            rel = path.relative_to(args.dir)
            category = str(rel.parent) if str(rel.parent) != "." else ""
            title = rel.stem
            existing = DocumentFile.query.filter_by(file_name=rel.name, category=category).first()
            if existing:
                skipped += 1
                continue
            try:
                content = path.read_bytes()
                policy_id = match_policy(title, policies)
                document_service.save_document(
                    title=title,
                    file_name=rel.name,
                    content=content,
                    category=category,
                    policy_id=policy_id,
                    uploaded_by="import:doclib2",
                )
                created += 1
                if policy_id:
                    linked += 1
            except document_service.DocumentStorageError as e:
                errors += 1
                print(f"  пропуск {rel}: {e}")
        db.session.commit()
        total = DocumentFile.query.count()
        print(f"итог: создано {created}, пропущено {skipped}, ошибок {errors}; "
              f"связано с положениями {linked}; всего документов {total}")


if __name__ == "__main__":
    main()

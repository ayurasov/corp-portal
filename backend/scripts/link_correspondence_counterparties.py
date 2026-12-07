#!/usr/bin/env python3
"""Привязка записей корреспонденции к справочнику контрагентов.

Корреспондент в журнале — свободный текст, а справочник контрагентов (List12)
содержит 4137 названий. Сопоставление выполняется по нормализованному названию:
регистр, «ё», кавычки и лишние пробелы не важны. Привязываются только точные
совпадения; остальные записи остаются со свободным текстом и могут быть
привязаны вручную в карточке письма.

Запуск (локально или в контейнере):
    python scripts/link_correspondence_counterparties.py [--dry-run]

Ключ идемпотентности здесь не нужен: повторный запуск ничего не меняет —
записи с уже заполненным counterparty_id не трогаются.
"""

import argparse
import os
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import CorrespondenceRecord, Counterparty  # noqa: E402


def norm(value: str) -> str:
    """Нормализация названия для сравнения: регистр, «ё», знаки и пробелы."""
    text = unicodedata.normalize("NFC", (value or "").lower()).replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="ничего не записывать в БД, только показать отчёт")
    args = parser.parse_args()

    app = create_app({"SESSION_TYPE": "filesystem",
                      "SESSION_FILE_DIR": "/tmp/link_sessions",
                      "SQLALCHEMY_DATABASE_URI": os.environ["DATABASE_URL"]})
    with app.app_context():
        # Справочник контрагентов по нормализованному названию.
        by_name: dict[str, list[Counterparty]] = defaultdict(list)
        for c in Counterparty.query.order_by(Counterparty.id).all():
            by_name[norm(c.name)].append(c)

        linked = ambiguous = skipped = already = 0
        for r in CorrespondenceRecord.query.order_by(CorrespondenceRecord.id).all():
            if r.counterparty_id:
                already += 1
                continue
            candidates = by_name.get(norm(r.correspondent)) or []
            if not candidates:
                skipped += 1
                continue
            if len(candidates) > 1:
                # Несколько контрагентов с одинаковым названием — берём первый
                # по id, но считаем такой случай отдельно.
                ambiguous += 1
            r.counterparty_id = candidates[0].id
            linked += 1

        if args.dry_run:
            db.session.rollback()
        else:
            db.session.commit()

        total = CorrespondenceRecord.query.count()
        print(f"записей журнала: {total}")
        print(f"привязано к контрагентам: {linked}"
              f"{f' (из них неоднозначных: {ambiguous})' if ambiguous else ''}")
        print(f"уже привязано ранее: {already}")
        print(f"без совпадения в справочнике: {skipped}")
        if args.dry_run:
            print("режим --dry-run: изменения не сохранены")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

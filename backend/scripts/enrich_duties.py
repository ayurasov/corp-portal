"""Обязанности из List13: описания для существующих + недостающие записи.

182 записи против 12 импортированных: статус «НЕ ДЕЙСТВУЕТ» отсеивался при
первом импорте, а поле «Описание» не переносилось. Здесь — полный перенос.
Запуск: docker exec -w /srv/app corp-portal-backend-1 \
  sh -c 'PYTHONPATH=/srv/app python scripts/enrich_duties.py'
"""

import json
import os
import sys
import unicodedata

from app import create_app
from app.extensions import db
from app.models import Duty

SRC = "/mnt/research/parsed_list13_duties.json"


def nfc(s):
    return unicodedata.normalize("NFC", str(s or "")).strip()


def main() -> None:
    rows = json.load(open(SRC, encoding="utf-8"))
    app = create_app({"PHOTOS_DIR": "/srv/app/instance/photos",
                      "SESSION_TYPE": "filesystem",
                      "SESSION_FILE_DIR": "/tmp/enrich_sessions",
                      "SQLALCHEMY_DATABASE_URI": os.environ["DATABASE_URL"]})
    with app.app_context():
        by_title = {nfc(d.title): d for d in Duty.query.all()}
        created = updated = 0
        for row in rows:
            title = nfc(row.get("LinkTitle"))
            if not title:
                continue
            desc = nfc(row.get("_x041e__x043f__x0438__x0441__x04"))  # Опис…
            status_raw = nfc(row.get("_x0421__x0442__x0430__x0442__x04"))  # Стат…
            action = "ДЕЙСТВУЕТ" if "ДЕЙСТВУЕТ" in status_raw.split("|")[0].upper() else "НЕ ДЕЙСТВУЕТ"
            approval = status_raw.split("|")[-1].strip() or None
            existing = by_title.get(title)
            if existing is None:
                db.session.add(Duty(
                    title=title[:250],
                    department_name=nfc(row.get("_x041e__x0422__x0414__x0415__x04")) or None,
                    responsible_position=nfc(row.get("_x041e__x0442__x0432__x0435__x04")) or None,
                    status=action,
                    version=nfc(row.get("_x0412__x0435__x0440__x0441__x04")) or None,
                    description=desc,
                ))
                created += 1
            else:
                changed = False
                if desc and not existing.description:
                    existing.description = desc
                    changed = True
                if approval and "УТВЕРЖД" in approval.upper() and existing.status != action:
                    existing.status = action
                    changed = True
                updated += 1 if changed else 0
        db.session.commit()
        total = Duty.query.count()
        print(f"создано {created}, обновлено {updated}, всего обязанностей {total}")
        sys.exit(0)


if __name__ == "__main__":
    main()

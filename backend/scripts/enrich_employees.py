#!/usr/bin/env python3
"""Обогащение справочника сотрудников из выгрузок старого портала (локально, без сети).

Источники (см. corp-portal-research):
- instance/enrich_workmodes.json — «Режим работы сотрудников» (List66): должность,
  формат, время, город по ФИО;
- instance/enrich_positions.json — «Список должностей» (List37): каталог в Position;
- instance/enrich_phones.json — «Внутренние номера» (List3): добавочные.

Использование:
    python scripts/enrich_employees.py --dir instance
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Employee, Position  # noqa: E402


def norm(name: str) -> str:
    """Нормализация ФИО для сопоставления: регистр, ё→е, пробелы."""
    s = (name or "").lower().replace("ё", "е")
    return re.sub(r"\s+", " ", s).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default="instance", help="каталог с enrich_*.json")
    args = parser.parse_args()

    base = Path(args.dir)
    workmodes = json.loads((base / "enrich_workmodes.json").read_text(encoding="utf-8"))
    positions = json.loads((base / "enrich_positions.json").read_text(encoding="utf-8"))
    phones = json.loads((base / "enrich_phones.json").read_text(encoding="utf-8"))

    app = create_app()
    with app.app_context():
        # 1. Каталог должностей (List37)
        existing = {p.name: p for p in Position.query.all()}
        added_pos = 0
        for title in positions:
            if title not in existing:
                p = Position(name=title)
                db.session.add(p)
                existing[title] = p
        db.session.flush()
        print(f"должности: {len(positions)} в источнике, +{len(positions) - (len(existing) - added_pos - len(positions) or 0)}")

        # 2. Режимы работы + должности по ФИО (List66)
        wm_by_fio = {norm(w["fio"]): w for w in workmodes if w["fio"]}
        updated_wm = matched_pos = matched_city = 0
        for emp in Employee.query.all():
            w = wm_by_fio.get(norm(emp.full_name))
            if not w:
                continue
            mode = ", ".join(x for x in (w["format"], w["time"]) if x) or None
            if mode:
                emp.work_mode = mode
                updated_wm += 1
            if w["city"]:
                emp.location = w["city"]
                matched_city += 1
            pos = existing.get(w["position"]) if w["position"] else None
            if pos is not None:
                emp.position_id = pos.id
                matched_pos += 1

        # 3. Добавочные номера (List3)
        phone_by = {}
        for p in phones:
            if p["fio"]:
                phone_by[("fio", norm(p["fio"]))] = p
            if p["email"]:
                phone_by[("email", p["email"])] = p
        updated_ext = 0
        for emp in Employee.query.all():
            if emp.phone_ext:
                continue
            rec = phone_by.get(("fio", norm(emp.full_name))) or (
                phone_by.get(("email", (emp.email or "").lower())) if emp.email else None
            )
            if rec and rec["ext"]:
                emp.phone_ext = rec["ext"]
                updated_ext += 1

        db.session.commit()
        total = Employee.query.count()
        with_pos = Employee.query.filter(Employee.position_id.isnot(None)).count()
        print(f"сотрудники: {total}; должность: {with_pos}; режим: {updated_wm}; "
              f"город: {matched_city}; добавочные: {updated_ext}")


if __name__ == "__main__":
    main()

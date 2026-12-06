#!/usr/bin/env python3
"""Импорт журналов корреспонденции из SOAP-выгрузок старого портала (локально).

Источники — raw/items_list56_incoming.xml и raw/items_list60_outgoing.xml
(GetListItems, свежие записи по убыванию ID). Поля соответствуют спискам
List56/List60. Идемпотентно: повторный запуск обновляет существующие записи
по (direction, reg_number).

    python scripts/import_correspondence.py --incoming instance/list56.xml --outgoing instance/list60.xml
"""

import argparse
import datetime as dt
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import CorrespondenceRecord  # noqa: E402


def rows_from_xml(path: str) -> list[dict]:
    xml = Path(path).read_text(encoding="utf-8", errors="replace")
    out = []
    for raw in re.findall(r"<z:row ([^>]+)/>", xml):
        rec = {}
        for m in re.finditer(r"(ows_[A-Za-z_0-9]+)='([^']*)'", raw):
            rec[m.group(1)] = html.unescape(m.group(2))
        out.append(rec)
    return out


def val(rec, *prefixes):
    """Значение первого поля, начинающегося с одного из префиксов."""
    for key, value in rec.items():
        if any(key[4:].startswith(p) for p in prefixes):
            v = value.split(";#")[-1] if ";#" in value else value
            v = v.strip()
            if v and v != "0.000000000000":
                return v
    return None


def to_date(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.strip()).date()
    except ValueError:
        return None


def clean_str(value, limit):
    """Нормализация пробелов/переводов строк + усечение до лимита колонки."""
    if not value:
        return None
    v = re.sub(r"\s+", " ", str(value)).strip()
    return v[:limit] if limit else v


FIELDS = {
    "incoming": dict(
        reg_number=("_x0420__x0435__x0433",),  # Рег. №
        reg_date=("_x0414__x0430__x0442__x0430__x001",),
        doc_date=("_x0414__x0430__x0442__x0430__x000",),
        doc_number=("_x0418__x0441__x0445__x043e",),   # Исх. № письма
        counterparty_person=("_x041d__x0430__x0438__x043c",),
        subject=("_x0421__x043e__x0434__x0435",),
        delivery_method=("_x0421__x043f__x043e__x0441",),
        responsible=("_x041e__x0442__x0432__x0435",),
        executor=("_x0418__x0441__x043f__x043e",),
        phone=("_x041d__x043e__x043c__x0435__x040",),  # Номер телефона
    ),
    "outgoing": dict(
        reg_number=("_x0420__x0435__x0433",),
        reg_date=("_x0414__x0430__x0442__x0430__x00",),
        doc_date=("_x0414__x0430__x0442__x0430__x000",),
        counterparty_person=("_x041f__x043e__x043b__x0443",),
        subject=("_x0422__x0435__x043c__x0430",),
        delivery_method=("_x0421__x043f__x043e__x0441",),
        executor=("_x0418__x0441__x043f__x043e",),
    ),
}

# жёсткие ограничения длин — старый портал хранит в полях произвольный текст
LENGTHS = {
    "reg_number": 32, "doc_number": 64, "delivery_method": 48,
    "responsible": 160, "executor": 160, "phone": 48,
    "counterparty_person": 250, "correspondent": 250,
}


def import_direction(app, path: str, direction: str) -> None:
    with app.app_context():
        existing = {(r.direction, r.reg_number): r
                    for r in CorrespondenceRecord.query.filter_by(direction=direction).all()}
        created = updated = 0
        spec = FIELDS[direction]
        for rec in rows_from_xml(path):
            correspondent = (rec.get("ows_Title") or rec.get("ows_LinkTitle") or "").strip()
            if not correspondent:
                continue
            fields = {}
            for name, prefixes in spec.items():
                if name in ("reg_date", "doc_date"):
                    fields[name] = to_date(val(rec, *prefixes))
                else:
                    fields[name] = val(rec, *prefixes)
            reg_number = (fields.get("reg_number") or "").split(".")[0]
            reg_date = fields.get("reg_date") or to_date(rec.get("ows_Created"))
            if not reg_number or reg_date is None:
                continue
            row = existing.get((direction, reg_number))
            values = dict(
                reg_number=reg_number[:LENGTHS["reg_number"]],
                reg_date=reg_date,
                correspondent=clean_str(correspondent, LENGTHS["correspondent"]),
                counterparty_person=clean_str(fields.get("counterparty_person"),
                                              LENGTHS["counterparty_person"]),
                subject=clean_str(fields.get("subject"), 500),
                doc_number=clean_str(fields.get("doc_number"), LENGTHS["doc_number"]),
                doc_date=fields.get("doc_date"),
                delivery_method=clean_str(fields.get("delivery_method"),
                                          LENGTHS["delivery_method"]),
                responsible=clean_str(fields.get("responsible"), LENGTHS["responsible"]),
                executor=clean_str(fields.get("executor"), LENGTHS["executor"]),
                phone=clean_str(fields.get("phone"), LENGTHS["phone"]),
            )
            if row is None:
                row = CorrespondenceRecord(direction=direction, created_by="import", **values)
                db.session.add(row)
                created += 1
            else:
                for k, v in values.items():
                    setattr(row, k, v)
                updated += 1
        db.session.commit()
        print(f"{direction}: создано {created}, обновлено {updated}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incoming", required=True)
    parser.add_argument("--outgoing", required=True)
    args = parser.parse_args()
    app = create_app()
    import_direction(app, args.incoming, "incoming")
    import_direction(app, args.outgoing, "outgoing")


if __name__ == "__main__":
    main()

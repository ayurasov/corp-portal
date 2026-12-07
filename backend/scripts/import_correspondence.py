#!/usr/bin/env python3
"""Импорт журналов корреспонденции из SOAP-выгрузок старого портала (локально).

Источники — выгрузки GetListItems списков List56 (входящая) и List60
(исходящая). Запускается локально, файлы берутся с диска — обращений
к старому порталу скрипт не делает.

Ключ идемпотентности — идентификатор элемента на источнике (SharePoint
item ID, source_id). Рег. номер на источнике не уникален: под одним
номером зарегистрированы разные письма, поэтому по (направление,
рег. номер) письма схлопывались.

Первичное сопоставление с уже залитыми записями (у которых source_id
ещё нет) идёт в три прохода: точный ключ → рег. номер с тем же
корреспондентом → рег. номер с ближайшей датой.

    python scripts/import_correspondence.py \
        --incoming instance/list56.xml --outgoing instance/list60.xml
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
from app.text_utils import normalize_text  # noqa: E402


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
    """Нормализация текста (NFC, без диакритик) + усечение до лимита колонки."""
    if value is None:
        return None
    text = normalize_text(value)
    return (text[:limit] if limit else text) or None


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


def _source_rows(path: str, direction: str) -> list[dict]:
    """Разбирает выгрузку в список записей источника."""
    spec = FIELDS[direction]
    out = []
    for rec in rows_from_xml(path):
        source_id = (rec.get("ows_ID") or "").strip()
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
        if not reg_number:
            # письмо без регистрационного номера — помечаем, чтобы не потерять
            reg_number = "б/н"
        if reg_date is None:
            continue
        out.append({
            "source_id": source_id,
            "reg_number": reg_number[:LENGTHS["reg_number"]],
            "reg_date": reg_date,
            "correspondent": clean_str(correspondent, LENGTHS["correspondent"]),
            "counterparty_person": clean_str(fields.get("counterparty_person"),
                                              LENGTHS["counterparty_person"]),
            "subject": clean_str(fields.get("subject"), 500),
            "doc_number": clean_str(fields.get("doc_number"), LENGTHS["doc_number"]),
            "doc_date": fields.get("doc_date"),
            "delivery_method": clean_str(fields.get("delivery_method"),
                                          LENGTHS["delivery_method"]),
            "responsible": clean_str(fields.get("responsible"), LENGTHS["responsible"]),
            "executor": clean_str(fields.get("executor"), LENGTHS["executor"]),
            "phone": clean_str(fields.get("phone"), LENGTHS["phone"]),
        })
    return out


def _match_existing(source_rows: list[dict], existing: list) -> dict:
    """Сопоставляет записи источника с уже залитыми: source_id → запись.

    Возвращает словарь source_id → запись портала.
    """
    matched = {}
    # 1. уже известные источники
    by_source = {r.source_id: r for r in existing if r.source_id}
    free = [r for r in existing if not r.source_id]

    for row in source_rows:
        if row["source_id"] in by_source:
            matched[row["source_id"]] = by_source[row["source_id"]]

    # 2. первичное сопоставление записей без source_id
    used = set()
    for row in source_rows:
        if row["source_id"] in matched:
            continue
        exact = [r for r in free
                 if id(r) not in used
                 and r.reg_number == row["reg_number"]
                 and r.reg_date == row["reg_date"]
                 and normalize_text(r.correspondent or "") == normalize_text(row["correspondent"] or "")]
        if not exact:
            continue
        target = exact[0]
        matched[row["source_id"]] = target
        used.add(id(target))

    # 3. тот же рег. номер — сначала тот же корреспондент, затем ближайшая дата
    for row in source_rows:
        if row["source_id"] in matched:
            continue
        candidates = [r for r in free
                      if id(r) not in used and r.reg_number == row["reg_number"]]
        if not candidates:
            continue
        same = [r for r in candidates
                if normalize_text(r.correspondent or "") == normalize_text(row["correspondent"] or "")]
        pool = same or candidates
        target = min(pool, key=lambda r: abs((r.reg_date - row["reg_date"]).days))
        matched[row["source_id"]] = target
        used.add(id(target))

    return matched


def import_direction(app, path: str, direction: str) -> None:
    with app.app_context():
        source_rows = _source_rows(path, direction)
        existing = CorrespondenceRecord.query.filter_by(direction=direction).all()
        matched = _match_existing(source_rows, existing)

        created = updated = 0
        without_number = 0
        for row in source_rows:
            target = matched.get(row["source_id"])
            values = dict(row)
            values.pop("source_id")
            if row["reg_number"] == "б/н":
                without_number += 1
            if target is None:
                target = CorrespondenceRecord(direction=direction, created_by="import", **values)
                target.source_id = row["source_id"]
                db.session.add(target)
                created += 1
            else:
                target.source_id = row["source_id"]
                for key, value in values.items():
                    setattr(target, key, value)
                updated += 1
        db.session.commit()
        print(f"{direction}: создано {created}, обновлено {updated}, "
              f"без рег.номера {without_number}, всего в базе "
              f"{CorrespondenceRecord.query.filter_by(direction=direction).count()}")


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

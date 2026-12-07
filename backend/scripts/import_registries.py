#!/usr/bin/env python3
"""Импорт корпоративных реестров компании из выгрузок старого портала (bps-dc).

Источники — уже разобранные JSON-выгрузки пяти списков старого SharePoint:
контрагенты (List12), совместимое ПО (List2), серверная инфраструктура
(List42), упоминания в СМИ (List7) и демо-стенды (List67). Скрипт читает
файлы с диска — обращений к старому порталу он не делает.

Ключ идемпотентности у всех реестров один: source_id — идентификатор
элемента на источнике (SharePoint item ID). Повторный запуск не создаёт
дублей: запись обновляется только если поле источника изменилось, в отчёте
по каждому реестру видно, сколько записей создано, обновлено, осталось без
изменений и пропущено.

    python scripts/import_registries.py --dir /path/to/raw [--dry-run] \
        [--only counterparties|software|infrastructure|media|stands]

Подключение к БД — как в scripts/import_correspondence.py: фабрика
приложения берёт конфигурацию из переменных окружения (DATABASE_URL),
поэтому скрипт одинаково работает в контейнере и локально.
"""

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    Counterparty,
    DemoStand,
    MediaMention,
    ServerNode,
    SoftwareItem,
)
from app.text_utils import normalize_text  # noqa: E402

# Ноль SharePoint в текстовом поле — это «не заполнено», а не число.
_ZERO_RE = re.compile(r"^0\.0+$")


def _is_empty(text: str) -> bool:
    """Пустое значение источника: пустая строка, «-» или нулевой маркер."""
    return text in ("", "-") or bool(_ZERO_RE.match(text))


def clean_text(value, limit=None):
    """Нормализация текста (NFC, без диакритик) + обрезка до лимита колонки.

    Пустые значения источника («», «-», «0.000000000000») → None.
    """
    if value is None:
        return None
    text = normalize_text(str(value))
    if _is_empty(text):
        return None
    if limit:
        text = text[:limit]
    return text or None


def clean_number(value):
    """Число с источника («6.00000000000000») → float; пустое/мусор → None."""
    if value is None:
        return None
    text = normalize_text(str(value))
    if _is_empty(text):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def clean_datetime(value):
    """«2024-10-29 11:55:02» → datetime; невалидное значение → None."""
    if value is None:
        return None
    text = normalize_text(str(value))
    if _is_empty(text):
        return None
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def clean_date(value):
    """«2027-05-04 00:00:00» → date; невалидное значение → None."""
    parsed = clean_datetime(value)
    return parsed.date() if parsed else None


# --- Разбор записей источника по реестрам ---------------------------------
# Каждая функция возвращает словарь полей модели или None, если запись
# пропускается (нет обязательного поля).


def parse_counterparty(rec):
    """Контрагент: название, контактное лицо, телефон, почта."""
    name = clean_text(rec.get("Title"), 500)
    if not name:
        return None
    contact = clean_text(rec.get("Company"), 250) or clean_text(rec.get("FirstName"), 250)
    return {
        "name": name,
        "contact_person": contact,
        "phone": clean_text(rec.get("WorkPhone"), 64),
        "email": clean_text(rec.get("Email"), 160),
    }


def parse_software(rec):
    """Совместимое ПО: категория, статус, технология, ссылки, примечания."""
    name = clean_text(rec.get("Назв"), 250)
    if not name:
        return None
    return {
        "name": name,
        "category": clean_text(rec.get("Клас"), 160),
        "status": clean_text(rec.get("Стат"), 80),
        "technology": clean_text(rec.get("Техн"), 250),
        "links": clean_text(rec.get("Ссыл")),
        "notes": clean_text(rec.get("Доп.")),
        "variant": clean_text(rec.get("Вари"), 250),
        "version": clean_text(rec.get("Верс"), 64),
        "title": clean_text(rec.get("Title"), 250),
        "source_created_at": clean_datetime(rec.get("Created Date")),
    }


def parse_infrastructure(rec):
    """Сервер: адреса, платформа, конфигурация, объёмы памяти и дисков."""
    return {
        "internal_ip": clean_text(rec.get("Title"), 64),
        "external_ip": clean_text(rec.get("Внеш"), 64),
        "platform": clean_text(rec.get("Плат"), 160),
        "config": clean_text(rec.get("Конф")),
        "cpu": clean_number(rec.get("CPU")),
        "ram": clean_number(rec.get("RAM")),
        "ssd": clean_number(rec.get("SSD")),
        "hdd": clean_number(rec.get("HDD")),
        "raid_config": clean_text(rec.get("RAID Кон"), 160),
        "purpose": clean_text(rec.get("Назн"), 250),
        "vms": clean_text(rec.get("VMs")),
        "project": clean_text(rec.get("Прое"), 250),
        "comment": clean_text(rec.get("Комм")),
        "check_note": clean_text(rec.get("Пров"), 250),
        "source_created_at": clean_datetime(rec.get("Created Date")),
    }


def parse_media(rec):
    """Упоминание в СМИ: ссылка, издание и заголовок лежат в одном поле.

    Поле «URL» источника: «ссылка, Издание - Заголовок». Ссылка — до
    первой запятой, остаток разбирается по первому « - ».
    """
    raw = clean_text(rec.get("URL"))
    if not raw:
        return None
    url, _, rest = raw.partition(",")
    url = clean_text(url, 500)
    if not url:
        return None
    source = None
    title = None
    rest = rest.strip()
    if rest:
        if " - " in rest:
            source, _, title = rest.partition(" - ")
            source = clean_text(source, 250)
            title = clean_text(title, 500)
        else:
            title = clean_text(rest, 500)
    return {
        "url": url,
        "title": title,
        "source": source,
        "published_at": clean_date(rec.get("Дата")),
        "comment": clean_text(rec.get("Comments")),
    }


def parse_stand(rec):
    """Демо-стенд: продукт, адрес стенда, статус, контакт, дата брони."""
    product = clean_text(rec.get("Title"), 250)
    if not product:
        return None
    url = clean_text(rec.get("Стен"), 500) or clean_text(rec.get("URL дем_"), 500)
    return {
        "product": product,
        "url": url,
        "status": clean_text(rec.get("Стат"), 80),
        "contact": clean_text(rec.get("Конт"), 250),
        "reserved_until": clean_date(rec.get("Дата")),
        "source_created_at": clean_datetime(rec.get("Created Date")),
    }


REGISTRIES = {
    "counterparties": {
        "title": "Контрагенты",
        "file": "parsed_list12_contractors.json",
        "model": Counterparty,
        "parse": parse_counterparty,
        "reason": "нет названия контрагента",
    },
    "software": {
        "title": "Совместимое ПО",
        "file": "parsed_list2_software.json",
        "model": SoftwareItem,
        "parse": parse_software,
        "reason": "нет названия программы",
    },
    "infrastructure": {
        "title": "Серверная инфраструктура",
        "file": "parsed_list42_infrastructure.json",
        "model": ServerNode,
        "parse": parse_infrastructure,
        "reason": "нет обязательного поля",
    },
    "media": {
        "title": "Упоминания в СМИ",
        "file": "parsed_list7_media.json",
        "model": MediaMention,
        "parse": parse_media,
        "reason": "нет URL",
    },
    "stands": {
        "title": "Демо-стенды",
        "file": "parsed_list67_stands.json",
        "model": DemoStand,
        "parse": parse_stand,
        "reason": "нет названия продукта",
    },
}


def prepare_records(raw_rows, parse, reason):
    """Готовит записи реестра: (source_id, поля) и список пропущенных."""
    records = []
    skipped = []
    seen = set()
    for raw in raw_rows:
        source_id = str(raw.get("ID") or "").strip()
        if not source_id:
            skipped.append("запись без ID")
            continue
        if source_id in seen:
            skipped.append(f"ID {source_id}: повтор в выгрузке")
            continue
        seen.add(source_id)
        values = parse(raw)
        if values is None:
            skipped.append(f"ID {source_id}: {reason}")
            continue
        records.append((source_id, values))
    return records, skipped


def import_registry(model, records, dry_run=False):
    """Синхронизирует записи реестра с уже залитыми по source_id.

    Запись обновляется только если поле источника отличается от значения
    в базе, иначе считается неизменной.
    """
    stats = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    existing = {
        row.source_id: row
        for row in model.query.filter(model.source_id.isnot(None)).all()
    }
    for source_id, values in records:
        target = existing.get(source_id)
        if target is None:
            stats["created"] += 1
            if not dry_run:
                db.session.add(model(source_id=source_id, **values))
            continue
        changed = {k: v for k, v in values.items() if getattr(target, k) != v}
        if not changed:
            stats["unchanged"] += 1
            continue
        stats["updated"] += 1
        if not dry_run:
            for key, value in changed.items():
                setattr(target, key, value)
    if not dry_run:
        db.session.commit()
    return stats


def _format_stats(stats):
    return (f"создано {stats['created']}, обновлено {stats['updated']}, "
            f"без изменений {stats['unchanged']}, пропущено {stats['skipped']} "
            f"(created={stats['created']}, updated={stats['updated']}, "
            f"unchanged={stats['unchanged']}, skipped={stats['skipped']})")


def _print_report(report, stream):
    """Печатает отчёт по реестрам и итог."""
    for name, stats in report.items():
        print(f"{REGISTRIES[name]['title']} ({name}): {_format_stats(stats)}",
              file=stream)
    total = {"created": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    for stats in report.values():
        for key in total:
            total[key] += stats[key]
    print(f"Итого: {_format_stats(total)}", file=stream)


def run_import(app, directory, dry_run=False, only=None, stream=None):
    """Импортирует реестры из каталога с разобранными выгрузками.

    Возвращает {имя реестра: счётчики}. Требует активного контекста
    приложения (app.app_context()).
    """
    stream = stream or sys.stdout
    base = Path(directory)
    report = {}
    print("Режим: " + ("пробный (--dry-run), в БД ничего не пишется"
                     if dry_run else "запись в БД"), file=stream)
    names = [only] if only else list(REGISTRIES)
    for name in names:
        spec = REGISTRIES[name]
        path = base / spec["file"]
        if not path.is_file():
            print(f"[!] файл не найден: {path} — реестр {name} пропущен",
                  file=stream)
            continue
        raw_rows = json.loads(path.read_text(encoding="utf-8"))
        records, skipped = prepare_records(raw_rows, spec["parse"], spec["reason"])
        stats = import_registry(spec["model"], records, dry_run)
        stats["skipped"] += len(skipped)
        report[name] = stats
        for note in skipped[:5]:
            print(f"    пропущено: {note}", file=stream)
        if len(skipped) > 5:
            print(f"    … и ещё {len(skipped) - 5}", file=stream)
    _print_report(report, stream)
    return report


def build_app():
    """Приложение для доступа к БД (конфигурация — из переменных окружения)."""
    return create_app()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Импорт корпоративных реестров компании из выгрузок старого портала.",
    )
    parser.add_argument("--dir", required=True,
                        help="каталог с разобранными JSON-выгрузками реестров")
    parser.add_argument("--dry-run", action="store_true",
                        help="только показать изменения — в БД ничего не пишется")
    parser.add_argument("--only", choices=sorted(REGISTRIES),
                        help="импортировать только один реестр")
    return parser.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    app = build_app()
    with app.app_context():
        run_import(app, args.dir, dry_run=args.dry_run, only=args.only)


if __name__ == "__main__":
    main()

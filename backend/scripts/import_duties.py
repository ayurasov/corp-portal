#!/usr/bin/env python3
"""Импорт реестра функциональных обязанностей (List13) со старого портала.

Источник — локальная SOAP-выгрузка GetListItems (файл берётся с диска,
обращений к старому порталу скрипт не делает).

Ключ идемпотентности — идентификатор элемента SharePoint (source_id):
названия обязанностей на источнике обрезаны, а у разных отделов они
совпадают, поэтому сопоставление только по названию небезопасно.

Поля источника (столбцы SharePoint закодированы в именах):
  «ОТДЕЛ»            → department_name
  «Ответственный»    → responsible_position
  «Статус»           → status
  «Описание»         → description
  «Версия»           → version
  LinkTitle           → title (функция)

Ранее заполненные вручную значения не затираются: заполняются только
пустые поля.

    python scripts/import_duties.py --source instance/list13_full.xml
"""

import argparse
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Duty  # noqa: E402
from app.text_utils import normalize_text  # noqa: E402

F_ID = "ows_ID"
F_TITLE = "ows_LinkTitle"
F_DEPT = "ows__x041e__x0422__x0414__x0415__x04"       # ОТДЕЛ
F_RESP = "ows__x041e__x0442__x0432__x0435__x04"        # Ответственный
F_STATUS = "ows__x0421__x0442__x0430__x0442__x04"      # Статус
F_DESC = "ows__x041e__x043f__x0438__x0441__x04"        # Описание
F_VERSION = "ows__x0412__x0435__x0440__x0441__x04"     # Версия

STATUSES = ("НЕ ДЕЙСТВУЕТ", "ДЕЙСТВУЕТ", "УТВЕРЖДЕН", "НА УТВЕРЖДЕНИИ",
            "ГОТОВИТСЯ", "ТРЕБУЕТ ОБНОВЛЕНИЯ")

# Отделы источника: «ОТДЕЛ» — ссылка SharePoint, приходит как «ID;#Название».
# Если элемент отдела удалён из справочника, название приходит пустым, и
# остаётся только идентификатор. Такие отделы восстанавливаем по содержанию
# обязанностей: 5 — ИТ (все записи за подписью «Руководитель ИТ-отдела»),
# 6 — финансы (главный бухгалтер, бухгалтер), 9 — юридическая служба
# (юристы) и служба маркетинга (менеджеры по ключевым клиентам).
DEPARTMENT_IDS = {
    "3": "Экспертно-аналитический отдел",
    "4": "Аппарат ГД",
    "5": "ИТ служба",
    "6": "Финансовая служба",
    "7": "Административно хозяйственный отдел",
    "8": "Проектный и продуктовый офис",
    "9": "Юридическая служба",
    "13": "Служба персонала",
    "14": "Юридическая служба",
    "15": "Техническая служба",
    "16": "Финансовая служба",
    "17": "Служба маркетинга",
    "18": "Отдел по стратегии и инвестициям",
    "21": "ИТ служба",
    "22": "Операционное направление",
    "23": "Партнерское направление",
    "24": "Клиентское направление",
}

# Отдел 9 на источнике объединил юридическую службу и службу маркетинга:
# маркетинговые записи узнаются по ответственному.
MARKETING_RESPONSIBLE = ("Ведущий менеджер", "Менеджер по маркетингу")

# Отдельные записи источника оставлены без отдела — отдел восстанавливаем
# по содержанию обязанности.
DEPARTMENT_BY_TITLE = {
    "Финансовый контроль": "Финансовая служба",
    "Развитие продаж через технологическое партнерство": "Отдел продаж",
}

_TAG = re.compile(r"<[^>]+>")


def rows_from_xml(path: str) -> list[dict]:
    xml = Path(path).read_text(encoding="utf-8", errors="replace")
    out = []
    for raw in re.findall(r"<z:row ([^>]+)/>", xml):
        rec = {}
        for m in re.finditer(r"(ows_[A-Za-z_0-9]+)='([^']*)'", raw):
            rec[m.group(1)] = html.unescape(m.group(2))
        out.append(rec)
    return out


def field(rec: dict, name: str) -> str:
    """Значение простого поля SharePoint.

    Числовые поля приходят как «173.000000000000» — приводим к «173».
    """
    value = (rec.get(name) or "").strip()
    if re.fullmatch(r"-?\d+\.0+", value):
        value = value.split(".")[0]
    return normalize_text(value)


def lookup_parts(value: str) -> tuple[str, list[str]]:
    """Разбор ссылочного поля SharePoint: (идентификатор, значения).

    Формат источника:
      «110;#Специалист по кадрам»   — ссылка на элемент: ID и название;
      «;#А;#Б;#»                     — мультизначение: список названий;
      «51;#»                        — ссылка на удалённый элемент: ID без
                                      названия.
    """
    raw = (value or "").strip()
    if ";#" not in raw:
        return "", [normalize_text(raw)] if raw else []
    parts = [p.strip() for p in raw.split(";#")]
    if parts and re.fullmatch(r"\d+", parts[0] or ""):
        # ссылка на элемент: первая часть — ID, вторая — название
        name = normalize_text(parts[1]) if len(parts) > 1 else ""
        return parts[0], ([name] if name else [])
    # мультизначение: названия без идентификаторов
    names = [normalize_text(p) for p in parts if normalize_text(p)]
    return "", names


def description_to_text(value: str) -> str:
    """Описание обязанности: HTML → текст, переносы строк сохраняются."""
    if not value:
        return ""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<(br|/p|/div|/li)\s*/?>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def norm_status(value: str) -> str:
    """Статус обязанности приводим к одному из значений реестра."""
    if not value:
        return "ДЕЙСТВУЕТ"
    upper = value.upper()
    for status in STATUSES:
        if status in upper:
            return status
    return value[:48]


def norm_department(value: str) -> str:
    """Отдел приводим к читаемому виду.

    В записях, заведённых вручную, отдел иногда остался неразобранной
    ссылкой SharePoint («6;#») — такой отдел бесполезен в реестре.
    """
    value = (value or "").strip()
    if value.startswith(";#") or value.endswith(";#"):
        return ""
    return value[:160]


def department_of(value: str, responsible: str) -> str:
    """Название отдела из ссылочного поля «ОТДЕЛ».

    Значение приходит как «13;#Служба персонала». Если элемент отдела
    удалён из справочника источника, название пустое — тогда отдел
    определяется по идентификатору, а для объединённого отдела 9 — по
    ответственному.
    """
    dept_id, names = lookup_parts(value)
    if names:
        return names[0][:160]
    if dept_id == "9" and any(m in (responsible or "") for m in MARKETING_RESPONSIBLE):
        return "Служба маркетинга"
    return DEPARTMENT_IDS.get(dept_id, "")[:160]


def norm_title(value: str) -> str:
    """Ключ для сопоставления записей по названию."""
    text = (value or "").lower().replace("ё", "е")
    text = re.sub(r"[«»\"'()\[\],.;:!?,]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        rows = rows_from_xml(args.source)
        by_source = {d.source_id: d for d in Duty.query.filter(
            Duty.source_id.isnot(None)).all()}
        # записи, заведённые до появления source_id: сопоставляем по названию
        manual = Duty.query.filter(Duty.source_id.is_(None)).all()
        by_title: dict[str, list] = {}
        for duty in manual:
            by_title.setdefault(norm_title(duty.title), []).append(duty)

        created = updated = matched = 0
        for rec in rows:
            source_id = (rec.get(F_ID) or "").strip()
            title = normalize_text(rec.get(F_TITLE) or rec.get("ows_Title"))
            if not source_id or not title:
                continue
            responsible_id, responsible_names = lookup_parts(rec.get(F_RESP) or "")
            responsible = responsible_names[0] if responsible_names else ""
            department = department_of(rec.get(F_DEPT) or "", responsible)
            if not department:
                department = DEPARTMENT_BY_TITLE.get(title, "")
            values = dict(
                title=title[:250],
                department_name=department[:160] or None,
                responsible_position=responsible[:160] or None,
                status=norm_status(field(rec, F_STATUS)),
                version=field(rec, F_VERSION)[:16] or None,
                description=description_to_text(rec.get(F_DESC) or ""),
            )

            duty = by_source.get(source_id)
            if duty is None:
                candidates = by_title.get(norm_title(title), [])
                for candidate in candidates:
                    if candidate.source_id is None:
                        duty = candidate
                        break
                if duty is not None:
                    matched += 1
            if duty is None:
                duty = Duty(**values)
                duty.source_id = source_id
                db.session.add(duty)
                created += 1
            else:
                duty.source_id = source_id
                for key, value in values.items():
                    # ручные значения не затираем: заполняем только пустые
                    if key in ("responsible_position", "department_name"):
                        current = (getattr(duty, key) or "").strip()
                        # неразобранная ссылка SharePoint («6;#», «11;#Иванов») —
                        # не значение: её заменяем прочитанным из источника
                        if current and ";#" not in current:
                            continue
                    setattr(duty, key, value)
                updated += 1
        db.session.commit()
        print(f"обязанностей: создано {created}, обновлено {updated} "
              f"(сопоставлено со старыми {matched}), "
              f"всего в базе {Duty.query.count()}")


if __name__ == "__main__":
    main()

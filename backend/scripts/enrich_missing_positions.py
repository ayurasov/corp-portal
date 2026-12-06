"""Дообогащение сотрудников: должности, режимы работы, города со старого портала.

Источники (выгрузки read-only с bps-dc, ~/corp-portal-research):
  - parsed_doclib3_full.json — библиотека «Сотрудники»: поле «Должность»
    заполнено у всех 115 — первоисточник для должностей;
  - parsed_list66_workmode.json — «Режим работы сотрудников»: формат, время,
    город; имена с опечатками ловятся нечётким сравнением (difflib).

Нормализация имён: NFC (SharePoint отдаёт комбинируемые знаки ударения U+030C),
ё→е, отбрасывание «Оглы»/«кызы», фамилия+имя как сильное совпадение.

Запуск:
  docker cp parsed_*.json corp-portal-backend-1:/mnt/research/
  docker exec -w /srv/app corp-portal-backend-1 \
    sh -c 'PYTHONPATH=/srv/app python scripts/enrich_missing_positions.py'
"""

import difflib
import json
import os
import re
import sys
import unicodedata

from app import create_app
from app.extensions import db
from app.models import Employee, Position

SRC_DOCLIB3 = "/mnt/research/parsed_doclib3_full.json"
SRC_LIST66 = "/mnt/research/parsed_list66_workmode.json"

F_FIO = "NameOrTitle"
F_POS = "_x0414__x043e__x043b__x0436__x043d__x043e__x0441__x0442__x044c_"  # Должность
FIELDS = {
    "city": "_x0413__x043e__x0440__x043e__x0434__x043e__x0430",  # placeholder, см. ниже
}


def norm(name: str) -> str:
    # SharePoint отдаёт имена с комбинируемыми знаками ударения (U+030C):
    # NFC склеивает их с базовой буквой, затем выметаем оставшиеся диакритики
    s = unicodedata.normalize("NFC", (name or "").lower()).replace("ё", "е")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-zа-я\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def tokens(name: str):
    stop = {"оглы", "кызы"}
    return [t for t in norm(name).split() if t not in stop]


def match(row_name: str, full_name: str) -> float:
    a, b = tokens(row_name), tokens(full_name)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    # фамилия+имя совпали — достаточно (отчество может отличаться опечаткой)
    if a[:2] == b[:2]:
        return 0.95
    return difflib.SequenceMatcher(None, " ".join(sorted(a)), " ".join(sorted(b))).ratio()


# поля List66 (Должность/Город/Формат/Время — url-кодировка имён колонок SharePoint)
FIELDS = {
    "position": "_x0414__x043e__x043b__x0436__x04",      # Долж…
    "city": "_x0413__x043e__x0440__x043e__x04",          # Горо…
    "format": "_x0424__x043e__x0440__x0442__x04",        # Формат работы
    "time": "_x0412__x0440__x0435__x043c__x04",          # Врем…
}


def main() -> None:
    list66 = json.load(open(SRC_LIST66, encoding="utf-8"))
    fields = dict(FIELDS)

    doclib = json.load(open(SRC_DOCLIB3, encoding="utf-8"))
    doclib_positions = {}
    for item in doclib:
        fio = unicodedata.normalize("NFC", str(item.get(F_FIO) or "")).replace(".jpg", "").strip()
        pos = unicodedata.normalize("NFC", str(item.get(F_POS) or "")).strip()
        if fio and pos:
            doclib_positions[norm(fio)] = pos

    app = create_app({"PHOTOS_DIR": "/srv/app/instance/photos",
                      "SESSION_TYPE": "filesystem",
                      "SESSION_FILE_DIR": "/tmp/enrich_sessions",
                      "SQLALCHEMY_DATABASE_URI": os.environ["DATABASE_URL"]})
    with app.app_context():
        employees = Employee.query.filter_by(is_active=True).all()
        positions = {norm(p.name): p for p in Position.query.all()}

        def position_by_name(name: str) -> Position:
            key = norm(name)
            position = positions.get(key)
            if position is None:
                position = Position(name=name.strip())
                db.session.add(position)
                db.session.flush()
                positions[key] = position
            return position

        matched = updated = 0
        for emp in employees:
            # 1) Должность из DocLib3 — первоисточник, заполнен у всех
            if not emp.position_id:
                pos_name = doclib_positions.get(norm(emp.full_name))
                if pos_name:
                    emp.position_id = position_by_name(pos_name).id
                    updated += 1
                    print(f"  ✓ {emp.full_name}: {pos_name} (DocLib3)")

            # 2) Режим работы и город из List66 (нечёткое сравнение имён)
            if emp.work_mode and emp.location:
                continue
            best, best_score = None, 0.0
            for row in list66:
                score = match(row.get("LinkTitle") or "", emp.full_name)
                if score > best_score:
                    best, best_score = row, score
            if best is None or best_score < 0.8:
                if not emp.work_mode or not emp.location:
                    print(f"  ? {emp.full_name}: нет записи в List66 ({best_score:.2f})")
                continue
            matched += 1

            fmt = unicodedata.normalize("NFC", str(best.get(fields.get("format")) or "")).strip()
            tim = unicodedata.normalize("NFC", str(best.get(fields.get("time")) or "")).strip()
            if fmt and not emp.work_mode:
                emp.work_mode = f"{fmt}, {tim}" if tim else fmt

            city = unicodedata.normalize("NFC", str(best.get(fields.get("city")) or "")).strip()
            if city and not emp.location:
                emp.location = city

            updated += 1

        db.session.commit()
        left = (Employee.query.filter_by(is_active=True)
                .filter(Employee.position_id.is_(None)).count())
        print(f"Итог: List66 сматчено {matched}, обновлений {updated}; без должности осталось {left}")
        sys.exit(0)


if __name__ == "__main__":
    main()

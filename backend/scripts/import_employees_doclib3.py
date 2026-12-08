#!/usr/bin/env python3
"""Импорт справочника сотрудников из библиотеки DocLib3 старого портала.

Источник — локальная SOAP-выгрузка GetListItems (список {6A0030DC-...},
«Сотрудники»): файл берётся с диска, обращений к старому порталу скрипт
не делает.

Формат выгрузки — строки SharePoint с закодированными именами столбцов:
  «ОТДЕЛ»              → department_name
  «Должность»          → position_name (ссылка на справочник List37)
  MetaInfo             → ФИО, e-mail, телефон, telegram, дата рождения,
                          подразделение, идентификатор должности

Ключ идемпотентности — идентификатор элемента SharePoint (source_id):
ФИО на источнике записаны по-разному («Оглы», «ё»/«е», пробел в конце),
по названию такие записи не сопоставить однозначно.

Первоисточник должности — поле «Должность» карточки DocLib3: оно ссылается
на справочник List37 и совпадает с ним по всем 116 записям. Список List66
(«Режим работы») содержит вторую копию этого поля, расходящуюся с первоисточником
у 15 сотрудников, — при импорте она не используется.

Поле «Руководитель» карточки (ссылка на другого сотрудника) заполнено у 115
из 116 карточек — по нему восстанавливается иерархия отделов:
«Аппарат президента → Аппарат ГД → ИД → службы → Техническая служба →
Проектный и продуктовый офис». Связи сотрудник → руководитель записываются
в поле employees.manager_id.

Должность при импорте заполняется всегда (первоисточник), остальные поля —
только если они пусты: значения, введённые вручную, не затираются.

    python scripts/import_employees_doclib3.py --source instance/doclib3_employees.json
"""

import argparse
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Department, Employee, Position  # noqa: E402
from app.text_utils import normalize_text  # noqa: E402

F_ID = "ID"
F_DEPT = "_x041f__x043e__x0434__x0440__x0430__x0437__x0434__x0435__x043b__x0435__x043d__x0438__x0435_"
F_POS = "_x0414__x043e__x043b__x0436__x043d__x043e__x0441__x0442__x044c_"
F_FILE = "NameOrTitle"


def meta_fields(raw: str) -> dict:
    """Разбор MetaInfo карточки SharePoint: «Ключ:ТИП|значение»."""
    out: dict = {}
    for part in (raw or "").split("\r\n"):
        if "|" not in part:
            continue
        key, value = part.split("|", 1)
        out[key.split(":")[0].strip()] = value.strip()
    return out


def norm_name(value: str) -> str:
    """Ключ сопоставления ФИО: регистр, «ё»→«е», без «Оглы»/«кызы»."""
    text = unicodedata.normalize("NFC", (value or "").lower()).replace("ё", "е")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-zа-я\s]", " ", text)
    tokens = [t for t in text.split() if t not in ("оглы", "кызы")]
    return re.sub(r"\s+", " ", " ".join(tokens)).strip()


def parse_date(value: str):
    """Дата рождения из MetaInfo: «2004-06-13T00:00:00Z» → date."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def manager_source_id(meta: dict) -> str:
    """Идентификатор руководителя из MetaInfo: «Руководитель:IW|696» → «696».

    Значение — item ID элемента SharePoint (ссылка на карточку DocLib3),
    поэтому сопоставляется с employees.source_id.
    """
    value = (meta.get("Руководитель") or "").strip()
    # формат ссылки может быть «696» либо «696;#Афанасьева…»
    value = value.split(";#")[0].strip()
    return value if value.isdigit() else ""


def department_hierarchy(employees: list[Employee]) -> dict[Department, Department]:
    """Восстанавливает иерархию отделов по связям «сотрудник → руководитель».

    Отдел вкладывается в отдел своего руководителя: сотрудник отдела «ИД»
    подчиняется сотруднику отдела «Аппарат ГД» — значит «ИД» вложен в
    «Аппарат ГД». Так восстанавливается цепочка
    «Аппарат президента → Аппарат ГД → ИД → службы → Техническая служба →
    Проектный и продуктовый офис».

    Голосование по большинству: у отдела несколько сотрудников, у которых
    руководитель из разных отделов, — побеждает отдел, встречающийся чаще.
    Возвращает отображение «отдел → родительский отдел» без циклов.
    """
    by_dept: dict[Department, list[Employee]] = {}
    for emp in employees:
        if emp.department_id and emp.manager_id and emp.manager:
            by_dept.setdefault(emp.department, []).append(emp)

    votes: dict[Department, dict[Department, int]] = {}
    for dept, members in by_dept.items():
        counter: dict[Department, int] = {}
        for emp in members:
            parent = emp.manager.department
            if parent is None or parent.id == dept.id:
                continue
            counter[parent] = counter.get(parent, 0) + 1
        if counter:
            votes[dept] = counter

    # родитель отдела — отдел, за который проголосовало большинство
    chosen: dict[Department, Department] = {
        dept: max(counter.items(), key=lambda kv: (kv[1], kv[0].name))[0]
        for dept, counter in votes.items()
    }

    # отсекаем циклы: если родитель оказался в цепочке самого отдела,
    # связь отбрасывается (отдел останется на верхнем уровне)
    result: dict[Department, Department] = {}
    for dept in chosen:
        seen = {dept.id}
        node = chosen[dept]
        while node is not None and node.id in seen:
            node = chosen.get(node)
        if node is not None and node.id == dept.id:
            continue
        result[dept] = chosen[dept]

    # второй проход по цепочкам: если цепочка замыкается в кольцо,
    # звенья кольца отбрасываются
    for dept in list(result):
        chain: list[Department] = []
        node: Department | None = dept
        guard: set[int] = set()
        while node is not None and node.id not in guard:
            guard.add(node.id)
            chain.append(node)
            node = result.get(node)
        if node is not None:
            # node — начало кольца: убираем все звенья цикла
            for item in chain:
                result.pop(item, None)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True,
                        help="путь к выгрузке DocLib3 (parsed_doclib3_employees.json)")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        photos_dir = Path(app.config["PHOTOS_DIR"])
        rows = json.loads(Path(args.source).read_text(encoding="utf-8"))
        print(f"источник: {args.source} — {len(rows)} карточек")

        # справочники: названия отделов могут повторяться в разных ветках
        # структуры (релиз 1.8.0), поэтому по названию хранится список
        dept_by_name: dict[str, list] = {}
        for d in Department.query.all():
            dept_by_name.setdefault((d.name or "").lower(), []).append(d)
        pos_by_name = {p.name: p for p in Position.query.all()}
        employees = Employee.query.all()
        by_source = {e.source_id: e for e in employees if e.source_id}
        by_name: dict[str, list] = {}
        for emp in employees:
            by_name.setdefault(norm_name(emp.full_name), []).append(emp)

        created = updated = skipped = 0
        created_depts = created_positions = 0
        ambiguous_depts = 0
        missing_photo = []
        # связи «сотрудник → руководитель» в терминах source_id: заполняются
        # вторым проходом, когда все карточки уже в базе
        manager_links: list[tuple[Employee, str]] = []

        for row in rows:
            source_id = str(row.get(F_ID) or "").strip()
            meta = meta_fields(row.get("MetaInfo") or "")
            fio = normalize_text(meta.get("vti_title") or "")
            if not source_id or not fio:
                skipped += 1
                continue

            department = normalize_text(row.get(F_DEPT) or meta.get("Подразделение") or "")
            position = normalize_text(row.get(F_POS) or "")
            email = normalize_text(meta.get("Электронная почта") or "")
            phone = normalize_text(meta.get("Контакты") or "")
            telegram = normalize_text(meta.get("Telegram") or "")
            birthday = parse_date(meta.get("Дата рождения") or "")
            file_name = (row.get(F_FILE) or "").strip()
            manager_src = manager_source_id(meta)

            emp = by_source.get(source_id)
            if emp is None:
                # карточка ещё не импортирована — ищем по ФИО
                candidates = by_name.get(norm_name(fio), [])
                for candidate in candidates:
                    if candidate.source_id is None:
                        emp = candidate
                        break
                if emp is None and len(candidates) == 1:
                    emp = candidates[0]

            photo = file_name or None
            if photo and not (photos_dir / photo).is_file():
                missing_photo.append(photo)
                photo = None

            if emp is None:
                emp = Employee(full_name=fio[:160], source_id=source_id)
                db.session.add(emp)
                created += 1
            else:
                emp.source_id = source_id
                updated += 1

            if department:
                found = dept_by_name.get(department.lower()) or []
                if len(found) == 1:
                    emp.department_id = found[0].id
                elif len(found) > 1:
                    # одноимённые отделы в разных ветках: по названию выбрать
                    # один нельзя — отдел не трогаем и считаем пропуск
                    ambiguous_depts += 1
                else:
                    dept = Department(name=department[:160])
                    db.session.add(dept)
                    db.session.flush()
                    dept_by_name.setdefault(department.lower(), []).append(dept)
                    created_depts += 1
                    emp.department_id = dept.id

            if position:
                pos = pos_by_name.get(position)
                if pos is None:
                    pos = Position(name=position[:160])
                    db.session.add(pos)
                    db.session.flush()
                    pos_by_name[position] = pos
                    created_positions += 1
                # должность — первоисточник (DocLib3 → справочник List37),
                # поэтому заполняется всегда, в отличие от прочих полей
                emp.position_id = pos.id

            # остальные поля — только если пусты: ручные значения не затираем
            for attr, value in (("email", email), ("phone", phone),
                                ("telegram", telegram), ("birth_date", birthday),
                                ("photo_file", photo)):
                if value and not getattr(emp, attr, None):
                    setattr(emp, attr, value)

            if manager_src:
                manager_links.append((emp, manager_src))

        db.session.flush()

        # второй проход: связи «сотрудник → руководитель» (по source_id).
        # Руководитель может быть импортирован позже по списку, поэтому связи
        # проставляются после того, как все карточки попали в базу.
        by_source = {e.source_id: e for e in Employee.query.all() if e.source_id}
        linked = skipped_links = 0
        for emp, mgr_src in manager_links:
            manager = by_source.get(mgr_src)
            if manager is None or manager.id == emp.id:
                skipped_links += 1
                continue
            emp.manager_id = manager.id
            linked += 1

        db.session.commit()

        # восстановление иерархии отделов по связям «сотрудник → руководитель»:
        # руководитель отдела определяет, в какой отдел вложен его отдел.
        dept_links = department_hierarchy(Employee.query.all())
        for dept, parent in dept_links.items():
            if dept.parent_id is None:
                dept.parent_id = parent.id
        db.session.commit()

        total = Employee.query.count()
        with_pos = Employee.query.filter(Employee.position_id.isnot(None)).count()
        with_dept = Employee.query.filter(Employee.department_id.isnot(None)).count()
        with_mgr = Employee.query.filter(Employee.manager_id.isnot(None)).count()
        roots = Department.query.filter(Department.parent_id.is_(None)).count()
        print(f"итог: создано {created}, обновлено {updated}, пропущено {skipped}; "
              f"всего сотрудников {total}")
        print(f"должность заполнена у {with_pos}, отдел у {with_dept}, "
              f"руководитель у {with_mgr} (пропущено связей: {skipped_links})")
        print(f"добавлено справочников: отделов +{created_depts}, должностей +{created_positions}")
        if ambiguous_depts:
            print(f"внимание: {ambiguous_depts} карточек с неоднозначным названием отдела — "
                  "отдел не изменён")
        print(f"иерархия отделов: связей {len(dept_links)}, отделов верхнего уровня {roots}")
        if missing_photo:
            print(f"внимание: {len(missing_photo)} карточек без файла фото: {missing_photo[:5]}")


if __name__ == "__main__":
    main()

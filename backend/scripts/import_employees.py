#!/usr/bin/env python3
"""Импорт справочника сотрудников из выгрузки старого портала (bps-dc, DocLib3).

Источник — parsed_employees_full.json (SOAP GetListItems + MetaInfo карточек,
см. corp-portal-research). Импорт полностью локальный: сеть не трогается.

Использование (в контейнере backend или venv):
    python scripts/import_employees.py --source instance/import_employees.json [--wipe-demo]

Фото должны лежать в PHOTOS_DIR (instance/photos) с исходными именами файлов.
"""

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Department, Employee, User  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="путь к parsed_employees_full.json")
    parser.add_argument("--wipe-demo", action="store_true",
                        help="удалить демо-сотрудников (email @demo.local) перед импортом")
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        photos_dir = Path(app.config["PHOTOS_DIR"])
        records = json.loads(Path(args.source).read_text(encoding="utf-8"))
        print(f"источник: {args.source} — {len(records)} карточек")

        if args.wipe_demo:
            demo_ids = [
                row.id
                for row in Employee.query.filter(Employee.email.like("%@demo.local")).all()
            ]
            User.query.filter(User.employee_id.in_(demo_ids)).update(
                {User.employee_id: None}, synchronize_session=False
            )
            removed = Employee.query.filter(Employee.id.in_(demo_ids)).delete(
                synchronize_session=False
            )
            db.session.commit()
            print(f"демо-сотрудники удалены: {removed}")

        # departments: реальные подразделения из карточек + существующие
        # названия могут повторяться в разных ветках структуры (релиз 1.8.0),
        # поэтому по названию хранится список, а не один отдел
        dept_names = sorted({r["department"] for r in records if r.get("department")})
        dept_by_name: dict[str, list] = {}
        for d in Department.query.all():
            dept_by_name.setdefault((d.name or "").lower(), []).append(d)
        for name in dept_names:
            if name.lower() not in dept_by_name:
                d = Department(name=name)
                db.session.add(d)
                dept_by_name.setdefault(name.lower(), []).append(d)
        db.session.flush()

        existing = {e.full_name: e for e in Employee.query.all()}
        created = updated = 0
        ambiguous_depts = 0
        missing_photo = []

        for r in records:
            fio = r["fio"].strip()
            found = dept_by_name.get(r.get("department", "").strip().lower()) or []
            dept = found[0] if len(found) == 1 else None
            if len(found) > 1:
                # одноимённые отделы в разных ветках: по названию выбрать один
                # нельзя — отдел не трогаем и считаем пропуск
                ambiguous_depts += 1
            bd = r.get("birthday") or None
            photo = r.get("file") or None
            if photo and not (photos_dir / photo).is_file():
                missing_photo.append(photo)
                photo = None

            fields = dict(
                full_name=fio,
                department_id=dept.id if dept else None,
                email=(r.get("email") or "").strip() or None,
                phone=(r.get("phone") or "").strip() or None,
                phone_ext=(r.get("ext") or "").strip() or None,
                telegram=(r.get("telegram") or "").strip() or None,
                birth_date=dt.date.fromisoformat(bd) if bd else None,
                photo_file=photo,
            )

            emp = existing.get(fio)
            if emp is None:
                emp = Employee(**fields)
                db.session.add(emp)
                created += 1
            else:
                for k, v in fields.items():
                    if v is not None:
                        setattr(emp, k, v)
                updated += 1

        db.session.commit()
        total = Employee.query.count()
        print(f"итог: создано {created}, обновлено {updated}, всего сотрудников {total}")
        print(f"отделов: {len(dept_names)} (реальные подразделения портала)")
        if ambiguous_depts:
            print(f"внимание: {ambiguous_depts} карточек с неоднозначным названием отдела — "
                  "отдел не изменён")
        if missing_photo:
            print(f"внимание: {len(missing_photo)} карточек без файла фото: {missing_photo[:5]}")


if __name__ == "__main__":
    main()

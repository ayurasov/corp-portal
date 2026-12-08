"""0028 уникальность названия отдела среди соседей

Revision ID: c3d7f18a6b42
Revises: e6b4c90a1d73
Create Date: 2026-12-08 05:40:00.000000

Релиз 1.8.0, порция 2в. Глобальная уникальность названия отдела снимается:
одинаковые названия допустимы в разных ветках структуры. Взамен добавляется
уникальный индекс по выражениям ``COALESCE(parent_id, 0)`` + ``lower(name)``:

* ``COALESCE(parent_id, 0)`` — у двух корневых отделов ``parent_id`` равен
  NULL, а NULL в обычном ``UNIQUE (parent_id, name)`` считается различным,
  поэтому два корневых отдела-тёзки такой индекс не поймал бы;
* ``lower(name)`` — уникальность не зависит от регистра.

Перед снятием ограничения миграция проверяет, что одноимённых соседей в
базе нет: иначе индекс не создастся, и понятнее упасть заранее.
"""

from alembic import op
import sqlalchemy as sa

revision = 'c3d7f18a6b42'
down_revision = 'e6b4c90a1d73'
branch_labels = None
depends_on = None

CONSTRAINT = 'departments_name_key'
INDEX = 'uq_departments_sibling_name'


def upgrade() -> None:
    bind = op.get_bind()

    duplicates = bind.execute(sa.text(
        "SELECT lower(name) AS name, COALESCE(parent_id, 0) AS parent, count(*) "
        "FROM departments GROUP BY 1, 2 HAVING count(*) > 1 "
        "ORDER BY 1, 2")).fetchall()
    if duplicates:
        listed = ", ".join(f"«{row[0]}» (родитель {row[1]})" for row in duplicates)
        raise RuntimeError(
            "Нельзя снять глобальную уникальность названия отдела: в базе есть "
            f"одноимённые соседи — {listed}. Переименуйте их и повторите "
            "миграцию.")

    # ограничение могло быть создано под другим именем (например, база
    # собрана из модели) — снимаем, только если оно есть
    inspector = sa.inspect(bind)
    uniques = {item.get("name") for item in
               inspector.get_unique_constraints("departments")}
    if CONSTRAINT in uniques:
        op.drop_constraint(CONSTRAINT, 'departments', type_='unique')

    op.execute(
        f"CREATE UNIQUE INDEX {INDEX} "
        "ON departments (COALESCE(parent_id, 0), lower(name))")


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {INDEX}")
    # глобальная уникальность вернётся, только если одноимённых отделов нет
    op.create_unique_constraint(CONSTRAINT, 'departments', ['name'])

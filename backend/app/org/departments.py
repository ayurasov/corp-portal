"""Справочник отделов: поиск по названию (релиз 1.8.0, порция 2).

Название отдела перестаёт быть глобально уникальным: одноимённые отделы
стоят в разных ветках структуры. Поэтому контур (фильтры каталога, карточка
сотрудника, выгрузки) работает по идентификатору, а название остаётся
обратной совместимостью: ищется без учёта регистра и может совпасть сразу
с несколькими отделами — тогда в выборку попадают все они.
"""

from app.models import Department
from app.text_utils import normalize_text

# Причины, по которым отдел по названию не разрешился.
NOT_FOUND = "not_found"
AMBIGUOUS = "ambiguous"


def ids_by_names(names) -> list[int]:
    """Идентификаторы отделов по названиям — без учёта регистра.

    Сравнение идёт на стороне Python: SQLite приводит в нижний регистр
    только латиницу, а названия отделов — кириллицей. Названия приводятся
    к каноническому виду (``normalize_text``), поэтому «Отдел кадров» и
    «Отдел кадров» — одно и то же название.
    """
    wanted = {normalize_text(name).lower() for name in names or []}
    wanted.discard("")
    if not wanted:
        return []
    return [d.id for d in Department.query.all()
            if normalize_text(d.name or "").lower() in wanted]


def resolve_by_name(name: str) -> tuple[int | None, str | None]:
    """Отдел по названию: ``(идентификатор, причина)``.

    Причина — ``None``, если отдел найден; ``not_found``, если отдела с
    таким названием нет; ``ambiguous``, если отделов несколько (по названию
    выбрать один нельзя). Название сравнивается без учёта регистра.
    """
    wanted = normalize_text(name).lower()
    if not wanted:
        return None, NOT_FOUND
    matched = [d.id for d in Department.query.all()
               if normalize_text(d.name or "").lower() == wanted]
    if len(matched) == 1:
        return matched[0], None
    if not matched:
        return None, NOT_FOUND
    return None, AMBIGUOUS

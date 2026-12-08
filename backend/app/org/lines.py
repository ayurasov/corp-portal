"""Правила функциональных линий подчинения и замещений (релиз 1.8.0, порция 2б).

Как и ``app.org.rules``, все функции чистые: они не ходят в базу, а
принимают готовые словари и значения. Поэтому одни и те же правила
применяются в маршрутах, в подсчёте круга подчинённых и в тестах.

* ``is_period_active`` — действует ли период;
* ``has_line_cycle`` — замкнёт ли линия подчинения цикл в объединённом
  графе (непосредственное + функциональное подчинение);
* ``periods_overlap`` — пересекаются ли два периода.
"""

from __future__ import annotations

# Предельная длина комментария к линии подчинения и к замещению.
COMMENT_MAX = 500


def is_period_active(starts_at, ends_at, now) -> bool:
    """Действует ли период на момент ``now``.

    Период полуоткрытый: действует с ``starts_at`` (включительно) до
    ``ends_at`` (не включительно). Пустая граница — бесконечность в эту
    сторону: ``starts_at=None`` — « действует с самого начала»,
    ``ends_at=None`` — « действует бессрочно».
    """
    if starts_at is not None and starts_at > now:
        return False
    if ends_at is not None and now >= ends_at:
        return False
    return True


def periods_overlap(start_a, end_a, start_b, end_b) -> bool:
    """Пересекаются ли два периода.

    Периоды полуоткрытые ([начало, конец)); отсутствующий конец — бесконечность.
    Периоды, соприкасающиеся концами ([1,3) и [3,5)), не пересекаются.
    """
    if start_a is not None and end_b is not None and start_a >= end_b:
        return False
    if start_b is not None and end_a is not None and start_b >= end_a:
        return False
    return True


def _functional_managers(mapping, employee_id) -> list[int]:
    """Функциональные руководители сотрудника из словаря.

    Значением может быть список (или множество) идентификаторов либо один
    идентификатор — поддерживаются оба варианта.
    """
    if not mapping:
        return []
    value = mapping.get(employee_id)
    if value is None:
        return []
    if isinstance(value, int):
        return [value]
    return [item for item in value if item is not None]


def has_line_cycle(employee_id, manager_id, direct_manager_by_employee,
                   functional_managers_by_employee) -> bool:
    """Замкнёт ли линия «сотрудник подчиняется руководителю» цикл.

    Цикл ищется в **объединённом** графе: подчинение считается и по
    непосредственному руководителю (``Employee.manager_id``), и по
    функциональным линиям. Идём вверх от ``manager_id`` по обоим видам
    рёбер; если встречаем ``employee_id`` — подчинение замкнулось.

    Параметры:

    * ``employee_id`` — сотрудник, которому добавляют функционального
      руководителя;
    * ``manager_id`` — добавляемый руководитель;
    * ``direct_manager_by_employee`` — ``{сотрудник: руководитель}`` по
      непосредственному подчинению;
    * ``functional_managers_by_employee`` — ``{сотрудник: руководитель или
      список руководителей}`` по функциональным линиям.

    Функция чистая: базу не читает.
    """
    if employee_id is None or manager_id is None:
        return False
    if manager_id == employee_id:
        return True

    direct = direct_manager_by_employee or {}
    visited: set[int] = set()
    frontier = [manager_id]
    while frontier:
        current = frontier.pop()
        if current in visited:
            continue
        visited.add(current)
        if current == employee_id:
            return True
        parents: list[int] = []
        direct_manager = direct.get(current)
        if direct_manager is not None:
            parents.append(direct_manager)
        parents.extend(_functional_managers(functional_managers_by_employee, current))
        for parent in parents:
            if parent == employee_id:
                return True
            if parent not in visited:
                frontier.append(parent)
    return False

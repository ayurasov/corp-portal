"""Правила структуры компании (релиз 1.8.0).

Все функции чистые: они не ходят в базу, а принимают готовые словари и
объекты. Поэтому одни и те же правила применяются и при сборке снимка
структуры, и при проверке правок в маршрутах, и в тестах.

Значения передаются как словари вида ``{идентификатор: объект}`` либо как
объекты модели; чтение значений идёт через :func:`_value`, поэтому оба
варианта равнозначны.
"""

from __future__ import annotations

# Предельная длина типа отдела (``departments.kind``). Словаря типов в
# продукте пока нет (он появится в v1.9.0) — значение любая строка.
DEPARTMENT_KIND_MAX = 32

# Предельная длина названия отдела (``departments.name``).
DEPARTMENT_NAME_MAX = 160

# Предельная глубина дерева отделов, если её не задали настройкой.
DEFAULT_MAX_DEPTH = 10
# Границы настройки ``org_max_depth``.
MIN_MAX_DEPTH = 2
MAX_MAX_DEPTH = 30


def _value(source, key, default=None):
    """Значение поля у объекта или в словаре."""
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _id_of(source):
    """Идентификатор у объекта, в словаре или у самого числа."""
    if source is None:
        return None
    if isinstance(source, int):
        return source
    return _value(source, "id", source)


# --- непосредственный руководитель -------------------------------------

def resolve_manager(employee, leads_by_department, departments_by_id,
                    employees_by_id=None) -> int | None:
    """Кто непосредственный руководитель сотрудника.

    Правило (в порядке проверки):

    1. явный ``manager_id`` сотрудника — если такой сотрудник активен;
    2. основной руководитель своего отдела;
    3. ближайший предок отдела, у которого есть основной руководитель;
    4. ``None`` — если по пути встретился отдел с ``reports_to_none``
       (первое лицо компании не подчиняется никому).

    Параметры:

    * ``employee`` — сотрудник (объект или словарь) с полями ``id``,
      ``manager_id``, ``department_id``;
    * ``leads_by_department`` — ``{отдел: руководитель}``, где руководитель —
      основной (``is_primary``) сотрудник отдела; можно передать и сам
      идентификатор;
    * ``departments_by_id`` — ``{отдел: отдел}`` с полями ``parent_id``
      и ``reports_to_none``;
    * ``employees_by_id`` — ``{сотрудник: сотрудник}``; по нему видно, активен
      ли явный руководитель. Если словарь не передан, считается, что
      явный руководитель активен.

    Возвращает идентификатор руководителя или ``None``.
    """
    employee_id = _id_of(employee)
    manager_id = _value(employee, "manager_id")

    # 1. явный руководитель
    if manager_id and manager_id != employee_id:
        if employees_by_id is None:
            return manager_id
        manager = employees_by_id.get(manager_id)
        if manager is not None:
            return manager_id
        # руководитель неактивен (или не найден) — идём дальше по правилам

    # 2-3. руководитель отдела и подъём к предкам
    department_id = _value(employee, "department_id")
    visited: set[int] = set()
    while department_id:
        if department_id in visited:
            return None      # защита от зацикленного дерева
        visited.add(department_id)
        lead = _id_of(leads_by_department.get(department_id))
        if lead is not None and lead != employee_id:
            return lead
        department = departments_by_id.get(department_id)
        if department is None:
            return None
        if _value(department, "reports_to_none"):
            # отдел обрывает цепочку: выше руководителя нет
            return None
        department_id = _value(department, "parent_id")
    return None


# --- циклы ---------------------------------------------------------------

def has_department_cycle(department_id, new_parent_id, departments_by_id) -> bool:
    """Появится ли цикл, если отделу ``department_id`` назначить родителя
    ``new_parent_id``.

    Цикл — это когда отдел становится своим собственным предком (в том
    числе когда родитель — он сам).
    """
    if new_parent_id is None:
        return False
    if department_id is not None and new_parent_id == department_id:
        return True
    visited: set[int] = set()
    current = new_parent_id
    while current is not None and current not in visited:
        visited.add(current)
        if current == department_id:
            return True
        department = departments_by_id.get(current)
        if department is None:
            return False
        current = _value(department, "parent_id")
    # дошли до повтора: цикл был в исходном дереве, новый его не создаёт
    return False


def has_reporting_cycle(employee_id, new_manager_id, manager_by_employee) -> bool:
    """Появится ли цикл, если сотруднику ``employee_id`` назначить
    руководителя ``new_manager_id``.

    ``manager_by_employee`` — ``{сотрудник: руководитель}`` по текущему
    состоянию подчинения.
    """
    if new_manager_id is None:
        return False
    if employee_id is not None and new_manager_id == employee_id:
        return True
    visited: set[int] = set()
    current = new_manager_id
    while current is not None and current not in visited:
        visited.add(current)
        if current == employee_id:
            return True
        current = manager_by_employee.get(current)
    return False


# --- путь от корня -------------------------------------------------------

# Разделитель уровней пути: «Служба персонала / Отдел кадров».
PATH_SEPARATOR = " / "


def department_path(department_id, departments_by_id) -> str:
    """Полный путь от корня: названия уровней через ``" / "``.

    Путь строится по цепочке ``parent_id`` — от отдела к корню, поэтому
    названия разворачиваются в конце. Битая цепочка (цикл) не должна
    зацикливать сборку: повторённый отдел обрывает путь.
    """
    names: list[str] = []
    visited: set = set()
    current = department_id
    while current is not None and current not in visited:
        visited.add(current)
        department = departments_by_id.get(current)
        if department is None:
            break
        name = _value(department, "name") or ""
        if name:
            names.append(str(name))
        current = _value(department, "parent_id")
    names.reverse()
    return PATH_SEPARATOR.join(names)


# --- глубина -------------------------------------------------------------

def subtree_depth(department_id, parent_by_id) -> int:
    """Глубина поддерева отдела. Глубина корня — 1."""
    depth = 1
    current = department_id
    visited: set[int] = set()
    while current is not None and current not in visited:
        visited.add(current)
        parent = parent_by_id.get(current)
        if parent is None:
            break
        depth += 1
        current = parent
    return depth


def tree_max_depth(parent_by_id) -> int:
    """Максимальная глубина дерева отделов. Глубина корня — 1."""
    depths: dict[int, int] = {}

    def depth_of(node_id: int, visited: set[int]) -> int:
        if node_id in depths:
            return depths[node_id]
        if node_id in visited:
            return 1      # цикл: считаем узел корнем
        visited = visited | {node_id}
        parent = parent_by_id.get(node_id)
        value = 1 if parent is None else depth_of(parent, visited) + 1
        depths[node_id] = value
        return value

    return max((depth_of(node_id, set()) for node_id in parent_by_id), default=0)


def max_depth_after_move(department_id, new_parent_id, parent_by_id) -> int | None:
    """Максимальная глубина дерева после переноса отдела ``department_id``
    под родителя ``new_parent_id``.

    ``None`` — перенос создаёт цикл (такой перенос отклоняется).
    """
    hypothetical = dict(parent_by_id)
    hypothetical[department_id] = new_parent_id
    # проверка цикла на гипотетической структуре
    current = new_parent_id
    visited: set[int] = set()
    while current is not None and current not in visited:
        visited.add(current)
        if current == department_id:
            return None
        current = hypothetical.get(current)
    if current is not None and current in visited:
        return None
    return tree_max_depth(hypothetical)


def max_depth_after_insert(parent_id, parent_by_id) -> int:
    """Максимальная глубина дерева после добавления отдела под
    родителем ``parent_id`` (новый отдел пустой)."""
    depth = tree_max_depth(parent_by_id)
    if parent_id is None:
        return max(depth, 1)
    return max(depth, subtree_depth(parent_id, parent_by_id) + 1)

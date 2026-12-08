"""Импорт структуры компании из CSV: план и применение (релиз 1.8.0, порция 3).

Импорт сделан в два шага:

1. ``plan_import`` — план изменений **без записи в базу**: какие отделы
   появятся по пути из файла, какие сотрудники создаются или меняются,
   где ошибки в строках и где после импорта получился бы цикл подчинения;
2. ``apply_import`` — тот же план, применённый **одной транзакцией**: при
   ошибках ничего не меняется.

Правила разбора и сопоставления описаны здесь же, а правила структуры
(непосредственный руководитель, циклы, глубина) берутся из ``app.org.rules`` —
чтобы план и портал считали одинаково.

Сопоставление сотрудника идёт по приоритету: табельный номер
(``Employee.source_id``) → email → логин учётной записи. Первый найденный
сотрудник и есть сотрудник строки; если не найден — сотрудника можно создать
(``create_missing``), но учётная запись при этом не создаётся.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from types import SimpleNamespace

from app.extensions import db
from app.models import Department, DepartmentLead, Employee, Position, User
from app.org import rules
from app.org.state import bump_structure_version
from app.services import audit
from app.text_utils import normalize_text

# Пределы одного файла.
MAX_ROWS = 5000
MAX_BYTES = 5_000_000

# Разделитель уровней пути подразделения: «/», «>» или «\».
PATH_SPLIT = re.compile(r"\s*(?:/|>|\\)\s*")

# Значения, которым в столбце «руководит» соответствует «да».
TRUE_VALUES = {"1", "true", "yes", "y", "да", "д", "истина", "+"}

# Заголовки столбцов: принимаем английские и русские варианты.
COLUMN_ALIASES = {
    "external_id": ("external_id", "id", "табельный номер", "табельный", "objectguid"),
    "email": ("email", "e-mail", "mail", "почта", "эл. почта", "электронная почта"),
    "login": ("login", "логин", "samaccountname", "учётная запись", "учетная запись"),
    "name": ("name", "фио", "имя", "сотрудник", "displayname"),
    "department": ("department", "department_path", "подразделение", "отдел",
                   "путь подразделения"),
    "position": ("position", "title", "должность"),
    "manager_email": ("manager_email", "manager", "руководитель", "email руководителя",
                      "почта руководителя"),
    "is_head": ("is_head", "head", "руководит", "руководитель подразделения"),
}

# Служебные ключи: у новых отделов, сотрудников и должностей ещё нет
# идентификаторов в базе — пока им выдаются отрицательные номера, чтобы
# ключи разных сущностей не путались между собой.
_DEPARTMENT_KEY_BASE = -1
_EMPLOYEE_KEY_BASE = -1_000_001
_POSITION_KEY_BASE = -2_000_001


class ImportFormatError(ValueError):
    """Файл не подходит по формату — маршрут отвечает 400."""


def _norm(value: str | None) -> str:
    """Канонический вид текста для сравнения: без регистра и лишних пробелов."""
    return normalize_text(value or "").lower()


def _actor_login() -> str:
    """Логин текущего пользователя (для отметки «кто назначил»)."""
    try:
        return audit.actor_login()
    except Exception:  # noqa: BLE001 — вне запроса логина нет
        return ""


# --- разбор файла --------------------------------------------------------

def _header_map(header) -> dict[str, int]:
    """Заголовки столбцов → логические поля: ``{поле: номер столбца}``."""
    mapping: dict[str, int] = {}
    for index, title in enumerate(header or []):
        key = (title or "").strip().lower().lstrip("﻿")
        for column, aliases in COLUMN_ALIASES.items():
            if key in aliases and column not in mapping:
                mapping[column] = index
    return mapping


def parse_csv(text: str) -> list[dict]:
    """Разбор CSV в список строк.

    Разделитель — один на весь файл: по первым 4096 символам выбирается «;»
    (если их не меньше, чем запятых) или «,». Пустые строки пропускаются,
    ``line`` — физический номер строки файла (данные начинаются со второй
    строки).

    Возвращает список словарей с логическими полями: ``line``, ``external_id``,
    ``email``, ``login``, ``name``, ``department`` (уровни пути), ``position``,
    ``manager_email``, ``is_head``.
    """
    text = (text or "").lstrip("﻿")
    if not text.strip():
        raise ImportFormatError("Файл пустой")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ImportFormatError("Текст файла до 5 МБ")

    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = next(reader, None) or []
    mapping = _header_map(header)
    if not any(column in mapping for column in ("external_id", "email", "login")):
        raise ImportFormatError("Нужен столбец с идентификатором сотрудника: "
                                "табельный номер, email или логин")
    if "department" not in mapping:
        raise ImportFormatError("Нужен столбец подразделения")

    rows: list[dict] = []
    for line, values in enumerate(reader, start=2):
        if not any((value or "").strip() for value in values):
            continue
        if len(rows) >= MAX_ROWS:
            raise ImportFormatError(f"Не больше {MAX_ROWS} строк за один импорт")

        def cell(column: str) -> str:
            index = mapping.get(column)
            raw = values[index] if index is not None and index < len(values) else ""
            return (raw or "").strip()

        department_cell = cell("department")
        rows.append({
            "line": line,
            "external_id": cell("external_id"),
            "email": cell("email").lower(),
            "login": cell("login"),
            "name": cell("name"),
            "department": [part for part in PATH_SPLIT.split(department_cell) if part],
            "department_text": department_cell,
            "position": cell("position") or None,
            "manager_email": cell("manager_email").lower(),
            "is_head": cell("is_head").lower() in TRUE_VALUES,
        })
    return rows


# --- план ----------------------------------------------------------------

@dataclass
class Plan:
    """План импорта: что создастся, что изменится и где ошибки."""

    source: str = "csv"
    rows: list = field(default_factory=list)            # строки плана
    departments: list = field(default_factory=list)    # новые отделы
    positions: list = field(default_factory=list)      # новые должности
    cycles: list = field(default_factory=list)          # участники циклов подчинения
    errors: list = field(default_factory=list)          # ошибки уровня плана
    # внутренние данные — нужны только для применения
    _entries: list = field(default_factory=list)
    _new_departments: list = field(default_factory=list)
    _new_positions: list = field(default_factory=list)
    _new_leads: list = field(default_factory=list)

    @property
    def can_apply(self) -> bool:
        """Можно ли применить план: ошибок нет ни в строках, ни уровня плана."""
        return not self.errors and not any(row["errors"] for row in self.rows)

    def as_dict(self) -> dict:
        """План в виде ответа API."""
        actions = [row["action"] for row in self.rows]
        return {
            "source": self.source,
            "canApply": self.can_apply,
            "summary": {
                "rows": len(self.rows),
                "createDepartments": len(self.departments),
                "createPositions": len(self.positions),
                "createEmployees": actions.count("create"),
                "updateEmployees": actions.count("update"),
                "unchanged": actions.count("unchanged"),
                "assignLeads": len(self._new_leads),
                "errors": (sum(1 for row in self.rows if row["errors"])
                           + len(self.errors)),
            },
            "departments": [{"path": item["path"], "name": item["name"],
                             "kind": item["kind"], "sortOrder": item["sort_order"]}
                            for item in self.departments],
            "positions": [{"name": item["name"]} for item in self.positions],
            "rows": self.rows,
            "cycles": self.cycles,
            "errors": self.errors,
        }


def _find_cycles(manager_by_employee: dict[int, int | None]) -> list[list[int]]:
    """Циклы в графе подчинения: список участников каждого цикла."""
    done: set[int] = set()
    cycles: list[list[int]] = []
    for start in list(manager_by_employee):
        if start in done:
            continue
        path: list[int] = []
        position: dict[int, int] = {}
        node: int | None = start
        while node is not None and node in manager_by_employee and node not in done:
            if node in position:
                cycles.append(path[position[node]:])
                break
            position[node] = len(path)
            path.append(node)
            node = manager_by_employee.get(node)
        done.update(path)
    return cycles


class _Planner:
    """Сборка плана импорта: отделы, сотрудники, должности, руководители."""

    def __init__(self, rows: list[dict], *, create_missing: bool = False,
                 max_depth: int = rules.DEFAULT_MAX_DEPTH):
        self.rows = rows
        self.create_missing = create_missing
        self.max_depth = max_depth
        self.plan = Plan()

        self.departments = Department.query.all()
        self.employees = Employee.query.all()
        self.users = User.query.all()
        self.leads = DepartmentLead.query.all()
        self.positions = Position.query.all()

        self.departments_by_id = {d.id: d for d in self.departments}
        self.employees_by_id = {e.id: e for e in self.employees}

        self.entries: list[dict] = []
        self.entry_by_key: dict[int, dict] = {}
        self.new_departments: list[dict] = []
        self.new_positions: list[dict] = []
        self.new_leads: list[dict] = []
        self.department_index: dict[tuple, int] = {}
        self.file_email_to_key: dict[str, int] = {}
        self._next_department = _DEPARTMENT_KEY_BASE
        self._next_employee = _EMPLOYEE_KEY_BASE
        self._next_position = _POSITION_KEY_BASE

    # --- ключи новых сущностей ---

    def _department_key(self) -> int:
        self._next_department -= 1
        return self._next_department

    def _employee_key(self) -> int:
        self._next_employee -= 1
        return self._next_employee

    def _position_key(self) -> int:
        self._next_position -= 1
        return self._next_position

    # --- сборка ---

    def build(self) -> Plan:
        self._index_departments()
        self._resolve_departments()
        self._match_employees()
        self._resolve_positions()
        self._resolve_managers()
        self._plan_leads()
        self._plan_managers()
        self._detect_cycles()
        self._build_rows()
        self._check_depth()

        self.plan.departments = self.new_departments
        self.plan.positions = self.new_positions
        self.plan._new_departments = self.new_departments
        self.plan._new_positions = self.new_positions
        self.plan._new_leads = self.new_leads
        self.plan._entries = self.entries
        return self.plan

    # --- отделы ---

    def _index_departments(self) -> None:
        """Индекс существующих отделов: ``{(родитель, название): отдел}``."""
        for department in self.departments:
            key = (department.parent_id, _norm(department.name))
            self.department_index.setdefault(key, department.id)
        self.has_roots = any(d.parent_id is None for d in self.departments)

    def _resolve_departments(self) -> None:
        """Путь подразделения из строки → отдел (существующий или новый)."""
        counters: dict[int, int] = {}
        for row in self.rows:
            entry = self._entry(row)
            parent_key: int | None = None
            parts: list[str] = []
            for depth, name in enumerate(row["department"]):
                parts.append(name)
                index_key = (parent_key, _norm(name))
                if index_key in self.department_index:
                    parent_key = self.department_index[index_key]
                    continue
                # отдела нет — он появится после импорта
                department_key = self._department_key()
                counters[parent_key] = counters.get(parent_key, 0) + 1
                kind = "company" if depth == 0 and not self.has_roots else "department"
                self.new_departments.append({
                    "key": department_key,
                    "parent_key": parent_key,
                    "name": name,
                    "path": " / ".join(parts),
                    "kind": kind,
                    "sort_order": 100 + 10 * counters[parent_key],
                })
                self.department_index[index_key] = department_key
                parent_key = department_key
            entry["department_key"] = parent_key

    # --- сотрудники ---

    def _entry(self, row: dict) -> dict:
        """Карточка строки плана (внутренние данные)."""
        entry = {
            "row": row,
            "line": row["line"],
            "employee": None,
            "employee_key": None,
            "is_new": False,
            "department_key": None,
            "position_key": None,
            "position_name": None,
            "has_manager": bool(row["manager_email"]),
            "wanted_manager": None,
            "manager_key": None,
            "structural_manager": None,
            "lead": None,
            "errors": [],
            "changes": [],
        }
        self.entries.append(entry)
        return entry

    def _match_employees(self) -> None:
        """Сопоставление строк с сотрудниками и проверки строк."""
        by_source: dict[str, Employee] = {}
        for employee in sorted(self.employees, key=lambda item: item.id):
            if employee.source_id:
                by_source.setdefault(employee.source_id, employee)
        by_email: dict[str, list[Employee]] = {}
        for employee in self.employees:
            if employee.email:
                by_email.setdefault((employee.email or "").lower(), []).append(employee)
        by_login: dict[str, User] = {}
        for user in sorted(self.users, key=lambda item: item.id):
            by_login.setdefault((user.login or "").lower(), user)

        seen_emails: dict[str, int] = {}
        seen_external_ids: dict[str, int] = {}
        seen_employees: dict[int, int] = {}

        for row, entry in zip(self.rows, self.entries):
            match_errors: list[str] = []
            employee = None

            # 1. табельный номер
            if row["external_id"]:
                employee = by_source.get(row["external_id"])
            # 2. email
            if employee is None and row["email"]:
                matches = by_email.get(row["email"], [])
                if len(matches) > 1:
                    match_errors.append("email встречается у нескольких сотрудников")
                elif matches:
                    employee = matches[0]
            # 3. логин учётной записи
            if employee is None and row["login"]:
                user = by_login.get(row["login"].lower())
                if user is not None:
                    if user.employee_id is None:
                        match_errors.append("учётная запись не привязана к сотруднику")
                    else:
                        employee = self.employees_by_id.get(user.employee_id)

            # повторы в файле
            duplicate_errors: list[str] = []
            if row["email"]:
                if row["email"] in seen_emails:
                    duplicate_errors.append(
                        f"email повторяется (строка {seen_emails[row['email']]})")
                else:
                    seen_emails[row["email"]] = row["line"]
            if row["external_id"]:
                # табельный номер — ключ идемпотентности: дважды создать одного
                # и того же человека нельзя, даже если email в файле нет
                if row["external_id"] in seen_external_ids:
                    duplicate_errors.append(
                        "табельный номер повторяется "
                        f"(строка {seen_external_ids[row['external_id']]})")
                else:
                    seen_external_ids[row["external_id"]] = row["line"]
            if employee is not None:
                if employee.id in seen_employees:
                    duplicate_errors.append(
                        f"сотрудник уже указан в строке {seen_employees[employee.id]}")
                else:
                    seen_employees[employee.id] = row["line"]

            # сотрудник не найден — создаём или ругаемся
            lookup_errors: list[str] = []
            if employee is None and not match_errors:
                if self.create_missing:
                    if not row["name"]:
                        lookup_errors.append("для нового сотрудника нужно ФИО")
                    else:
                        employee_key = self._employee_key()
                        entry["employee_key"] = employee_key
                        entry["is_new"] = True
                        self.entry_by_key[employee_key] = entry
                else:
                    lookup_errors.append(
                        "сотрудник не найден (включите «Создавать новых»)")

            if employee is not None:
                entry["employee"] = employee
                entry["employee_key"] = employee.id
                self.entry_by_key[employee.id] = entry

            department_errors: list[str] = []
            if not row["department"]:
                department_errors.append("не указано подразделение")

            entry["errors"].extend(duplicate_errors)
            entry["errors"].extend(match_errors)
            entry["errors"].extend(department_errors)
            entry["errors"].extend(lookup_errors)

    # --- должности ---

    def _resolve_positions(self) -> None:
        """Должность строки → существующая или новая."""
        existing: dict[str, Position] = {}
        for position in self.positions:
            existing.setdefault(_norm(position.name), position)
        created: dict[str, dict] = {}

        for entry in self.entries:
            name = entry["row"]["position"]
            if not name:
                continue
            key = _norm(name)
            if key in existing:
                position = existing[key]
                entry["position_key"] = position.id
                entry["position_name"] = position.name
            elif key in created:
                entry["position_key"] = created[key]["key"]
                entry["position_name"] = created[key]["name"]
            else:
                item = {"key": self._position_key(), "name": normalize_text(name)[:160]}
                self.new_positions.append(item)
                created[key] = item
                entry["position_key"] = item["key"]
                entry["position_name"] = item["name"]

    # --- руководители ---

    def _resolve_managers(self) -> None:
        """Руководитель строки: сперва среди строк файла, потом среди сотрудников."""
        for entry in self.entries:
            row = entry["row"]
            if not row["email"] or entry["employee_key"] is None:
                continue
            self.file_email_to_key.setdefault(row["email"], entry["employee_key"])

        by_email: dict[str, list[Employee]] = {}
        for employee in self.employees:
            if employee.email:
                by_email.setdefault((employee.email or "").lower(), []).append(employee)

        for entry in self.entries:
            row = entry["row"]
            if not row["manager_email"]:
                continue
            manager_key = self.file_email_to_key.get(row["manager_email"])
            if manager_key is None:
                matches = by_email.get(row["manager_email"], [])
                if len(matches) > 1:
                    entry["errors"].append(
                        f"руководитель {row['manager_email']}: email встречается "
                        "у нескольких сотрудников")
                    continue
                if not matches:
                    entry["errors"].append(
                        f"руководитель {row['manager_email']} не найден")
                    continue
                manager_key = matches[0].id
            if manager_key == entry["employee_key"]:
                entry["errors"].append("сотрудник указан своим руководителем")
                continue
            entry["wanted_manager"] = manager_key

    # --- руководители отделов ---

    def _plan_leads(self) -> None:
        """Назначения руководителей отделов (столбец «руководит»)."""
        existing_pairs = {(lead.department_id, lead.employee_id) for lead in self.leads}
        primary: dict[int, int] = {}
        for lead in self.leads:
            if lead.is_primary:
                primary.setdefault(lead.department_id, lead.employee_id)

        for entry in self.entries:
            row = entry["row"]
            if not row["is_head"]:
                continue
            department_key = entry["department_key"]
            employee_key = entry["employee_key"]
            if department_key is None or employee_key is None:
                continue
            if (department_key, employee_key) in existing_pairs:
                continue        # назначение уже есть — дубль не создаём
            is_primary = department_key not in primary
            self.new_leads.append({
                "department_key": department_key,
                "employee_key": employee_key,
                "is_primary": is_primary,
            })
            if is_primary:
                primary[department_key] = employee_key

    # --- явный руководитель против руководителя по структуре ---

    def _plan_managers(self) -> None:
        """Руководитель по структуре и решение по явному руководителю."""
        departments_by_id = dict(self.departments_by_id)
        for item in self.new_departments:
            departments_by_id[item["key"]] = SimpleNamespace(
                id=item["key"], name=item["name"], parent_id=item["parent_key"],
                reports_to_none=False)
        self.hypothetical_departments = departments_by_id

        leads_by_department: dict[int, int] = {}
        for lead in self.leads:
            if lead.is_primary:
                leads_by_department.setdefault(lead.department_id, lead.employee_id)
        for item in self.new_leads:
            if item["is_primary"]:
                leads_by_department[item["department_key"]] = item["employee_key"]

        for entry in self.entries:
            department_key = entry["department_key"]
            structural = None
            if department_key is not None and entry["employee_key"] is not None:
                structural = rules.resolve_manager(
                    {"id": entry["employee_key"], "manager_id": None,
                     "department_id": department_key},
                    leads_by_department, departments_by_id)
            entry["structural_manager"] = structural

            if entry["has_manager"]:
                if entry["wanted_manager"] is None:
                    # руководитель из файла не разрешился — строка с ошибкой,
                    # текущего руководителя не трогаем
                    employee = entry["employee"]
                    entry["manager_key"] = employee.manager_id if employee else None
                elif entry["wanted_manager"] == structural:
                    # руководитель по структуре уже тот же — явного сбрасываем
                    entry["manager_key"] = None
                else:
                    entry["manager_key"] = entry["wanted_manager"]
            else:
                # столбец руководителя пуст — текущий явный сохраняется
                employee = entry["employee"]
                entry["manager_key"] = employee.manager_id if employee else None

    # --- циклы подчинения ---

    def _detect_cycles(self) -> None:
        """Циклы подчинения на графе «после импорта»."""
        manager_by_employee: dict[int, int | None] = {
            employee.id: employee.manager_id for employee in self.employees}
        for entry in self.entries:
            if entry["employee_key"] is not None:
                manager_by_employee[entry["employee_key"]] = entry["manager_key"]

        cycle_nodes: set[int] = set()
        for group in _find_cycles(manager_by_employee):
            cycle_nodes.update(group)
        self.cycle_nodes = cycle_nodes

        names = []
        for node in cycle_nodes:
            employee = self.employees_by_id.get(node)
            if employee is not None:
                names.append(employee.full_name or "")
                continue
            entry = self.entry_by_key.get(node)
            if entry is not None:
                names.append(entry["row"]["name"] or "")
        self.plan.cycles = sorted(name for name in names if name)

        for entry in self.entries:
            manager_key = entry["manager_key"]
            if manager_key is not None and manager_key in cycle_nodes:
                entry["errors"].append(
                    "цикл подчинения: руководитель подчиняется сотруднику")

    # --- строки плана ---

    def _department_label(self, key) -> str:
        """Путь отдела «от корня» — человекочитаемое название."""
        if key is None:
            return ""
        return rules.department_path(key, self.hypothetical_departments)

    def _employee_label(self, key) -> str:
        """ФИО сотрудника — человекочитаемое имя."""
        if key is None:
            return ""
        employee = self.employees_by_id.get(key)
        if employee is not None:
            return employee.full_name or ""
        entry = self.entry_by_key.get(key)
        if entry is not None:
            return entry["row"]["name"] or ""
        return ""

    def _build_rows(self) -> None:
        """Строки плана: действие, изменения и ошибки."""
        for entry in self.entries:
            row = entry["row"]
            employee = entry["employee"]
            changes: list[dict] = []

            if employee is not None:
                department_key = entry["department_key"]
                if department_key is not None \
                        and employee.department_id != department_key:
                    changes.append({
                        "field": "department",
                        "old": self._department_label(employee.department_id),
                        "new": self._department_label(department_key),
                    })
                if row["position"]:
                    old_position = employee.position.name if employee.position else ""
                    if _norm(old_position) != _norm(entry["position_name"] or ""):
                        changes.append({
                            "field": "position",
                            "old": old_position,
                            "new": entry["position_name"] or "",
                        })
                if row["name"] and _norm(employee.full_name) != _norm(row["name"]):
                    changes.append({
                        "field": "name",
                        "old": employee.full_name or "",
                        "new": normalize_text(row["name"]),
                    })
                if (employee.manager_id or None) != entry["manager_key"]:
                    changes.append({
                        "field": "manager",
                        "old": self._employee_label(employee.manager_id),
                        "new": self._employee_label(entry["manager_key"]),
                    })
                if entry["lead"] is not None:
                    changes.append({
                        "field": "head",
                        "old": "",
                        "new": self._department_label(entry["lead"]["department_key"]),
                    })
                if row["external_id"] and not employee.source_id:
                    changes.append({
                        "field": "externalId",
                        "old": employee.source_id or "",
                        "new": row["external_id"],
                    })
            entry["changes"] = changes

            if entry["errors"]:
                action = "error"
            elif entry["is_new"]:
                action = "create"
            elif changes:
                action = "update"
            else:
                action = "unchanged"

            manager_key = entry["manager_key"]
            manager_name = self._employee_label(
                manager_key if manager_key is not None else entry["structural_manager"])

            self.plan.rows.append({
                "line": row["line"],
                "employeeId": employee.id if employee is not None else None,
                "name": row["name"] or (employee.full_name if employee else ""),
                "email": row["email"] or (employee.email if employee else ""),
                "externalId": row["external_id"],
                "login": row["login"],
                "department": row["department_text"],
                "position": row["position"] or "",
                "manager": manager_name,
                "managerExplicit": manager_key is not None,
                "isHead": bool(row["is_head"]),
                "action": action,
                "changes": changes,
                "errors": list(entry["errors"]),
            })

    # --- глубина ---

    def _check_depth(self) -> None:
        """Глубина дерева отделов после импорта не должна превышать предел."""
        parent_by_id = {d.id: d.parent_id for d in self.departments}
        for item in self.new_departments:
            parent_by_id[item["key"]] = item["parent_key"]
        depth = rules.tree_max_depth(parent_by_id)
        if depth > self.max_depth:
            self.plan.errors.append({
                "line": None,
                "message": f"Глубина структуры превысит предел {self.max_depth}: "
                           f"после импорта она станет {depth}",
            })


def plan_import(text: str, *, create_missing: bool = False,
                max_depth: int = rules.DEFAULT_MAX_DEPTH) -> Plan:
    """План импорта без записи в базу (только чтения).

    Возвращает :class:`Plan`; ``plan.can_apply`` показывает, можно ли применить
    план. Ошибки формата файла (нет нужных столбцов, слишком много строк)
    поднимаются как :class:`ImportFormatError`.
    """
    rows = parse_csv(text)
    return _Planner(rows, create_missing=create_missing, max_depth=max_depth).build()


# --- применение ----------------------------------------------------------

def apply_import(text: str, *, create_missing: bool = False,
                 max_depth: int = rules.DEFAULT_MAX_DEPTH) -> tuple[Plan, bool]:
    """Применить план импорта в текущей транзакции.

    Возвращает ``(план, применён ли)``. Если в плане есть ошибки — возвращается
    ``(план, False)`` и **ничего не пишется**. Если ошибок нет — изменения
    выполняются в текущей транзакции: коммит и откат делает вызывающий.
    """
    plan = plan_import(text, create_missing=create_missing, max_depth=max_depth)
    if not plan.can_apply:
        return plan, False
    _apply_plan(plan)
    return plan, True


def _apply_plan(plan: Plan) -> None:
    """Записать план в базу (без коммита)."""
    # 1. отделы — сначала родители, потом потомки
    department_objects: dict[int, Department] = {}
    for item in plan._new_departments:
        department = Department(name=item["name"], kind=item["kind"],
                                sort_order=item["sort_order"], description="")
        parent_key = item["parent_key"]
        if parent_key is not None:
            parent = department_objects.get(parent_key)
            if parent is None:
                parent = db.session.get(Department, parent_key)
            if parent is not None:
                department.parent = parent
        db.session.add(department)
        department_objects[item["key"]] = department
    db.session.flush()
    department_ids = {key: obj.id for key, obj in department_objects.items()}

    # 2. должности
    position_objects: dict[int, Position] = {}
    for item in plan._new_positions:
        position = Position(name=item["name"])
        db.session.add(position)
        position_objects[item["key"]] = position
    db.session.flush()
    position_ids = {key: obj.id for key, obj in position_objects.items()}

    # 3. новые сотрудники
    employee_objects: dict[int, Employee] = {}
    for entry in plan._entries:
        if not entry["is_new"]:
            continue
        row = entry["row"]
        employee = Employee(
            full_name=normalize_text(row["name"])[:160],
            email=row["email"] or None,
            source_id=row["external_id"][:32] if row["external_id"] else None,
            is_active=True,
        )
        db.session.add(employee)
        employee_objects[entry["employee_key"]] = employee
    db.session.flush()
    employee_ids = {key: obj.id for key, obj in employee_objects.items()}

    # 4. поля сотрудников
    for entry in plan._entries:
        employee = employee_objects.get(entry["employee_key"])
        if employee is None:
            employee = db.session.get(Employee, entry["employee_key"])
        if employee is None:
            continue
        row = entry["row"]
        department_key = entry["department_key"]
        if department_key is not None:
            employee.department_id = department_ids.get(department_key, department_key)
        position_key = entry["position_key"]
        if position_key is not None:
            employee.position_id = position_ids.get(position_key, position_key)
        if row["name"]:
            employee.full_name = normalize_text(row["name"])[:160]
        manager_key = entry["manager_key"]
        employee.manager_id = employee_ids.get(manager_key, manager_key) \
            if manager_key is not None else None
        if row["external_id"] and not employee.source_id:
            employee.source_id = row["external_id"][:32]

    # 5. назначения руководителей отделов
    actor = _actor_login()
    for item in plan._new_leads:
        assignment = DepartmentLead(
            department_id=department_ids.get(item["department_key"],
                                            item["department_key"]),
            employee_id=employee_ids.get(item["employee_key"], item["employee_key"]),
            is_primary=bool(item["is_primary"]),
            created_by=actor,
        )
        db.session.add(assignment)

    # 6. структура изменилась — поднимаем версию (коммит делает вызывающий)
    bump_structure_version()

"""Перенос структуры компании между окружениями (релиз 1.8.0, порция 5а).

Файл ``podelu.org-structure`` — JSON со структурой: подразделения по пути от
корня, назначения руководителей, функциональные линии, замещения и настройки
структуры. Такой файл выгружают на одном стенде и загружают на другом.

Два шага, как у импорта из CSV:

1. :func:`plan_transfer` — план **без записи в базу**: какие подразделения
   появятся, какие изменятся, какие назначения добавятся, где сотрудники не
   найдены и где превышена глубина;
2. :func:`apply_transfer` — тот же план, применённый **одной транзакцией**:
   при ошибках не меняется ничего.

Правила переноса:

* **подразделение сопоставляется по пути от корня** — так структура переносится
  между окружениями, где идентификаторы разные. Переименованный или перенесённый
  отдел выглядит как новый путь: старый отдел остаётся на месте;
* **отсутствующие в файле подразделения не удаляются** — файл дополняет
  структуру, а не заменяет её; их пути перечисляются в плане
  (``missingInFile``), чтобы администратор видел, что останется на месте;
* у совпавшего подразделения обновляются описание, тип уровня, порядок и
  признак «первое лицо»;
* **руководители**: назначения из файла добавляются, признак основного
  приводится к файлу. Снять назначения, которых в файле нет, можно только с
  флагом ``replace_leads`` — по умолчанию состав не сокращается;
* **функциональные линии и замещения** добавляются; существующие не
  изменяются и не удаляются (в окружении могли поправить период руками).
  Линия на пару «сотрудник → руководитель» в базе одна, поэтому линия из
  файла с другим периодом не заменяет существующую — об этом пишется
  предупреждение; замещения с пересекающимся периодом пропускаются;
* **настройки структуры** (``org_max_depth``) едут вместе с деревом и
  применяются, если передан флаг ``apply_settings``;
* **сотрудники не создаются**: перенос структуры только ссылается на них
  (табельный номер → email → логин). Массовый перенос сотрудников — отдельный
  механизм (порция 5б). Если сотрудник не найден, это ошибка плана; с флагом
  ``skip_missing_employees`` такие назначения пропускаются с предупреждением;
* цикл в объединённом графе подчинения и превышение глубины блокируют
  применение.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

from app.extensions import db
from app.models import (ActingAssignment, Department, DepartmentLead, Employee,
                        OrgStructureState, ReportingLine, SystemSetting, User)
from app.org import lines as line_rules
from app.org import rules
from app.org.state import STATE_ID, bump_structure_version, get_structure_version
from app.services import audit
from app.text_utils import normalize_text

# Имя формата и его версия: файл с другой версией не читаем.
FORMAT = "podelu.org-structure"
FORMAT_VERSION = 1

# Пределы одного файла.
MAX_BYTES = 5_000_000
MAX_DEPARTMENTS = 5000
MAX_REFERENCES = 20_000

# Предельная длина типа уровня — та же, что в правилах структуры.
KIND_MAX = rules.DEPARTMENT_KIND_MAX

# Границы настройки глубины — те же, что в настройках приложения.
DEPTH_MIN = rules.MIN_MAX_DEPTH
DEPTH_MAX = rules.MAX_MAX_DEPTH

# Поля подразделения, которые перенос обновляет у совпавшего отдела.
DEPARTMENT_FIELDS = ("description", "kind", "sort_order", "reports_to_none")


class TransferFormatError(ValueError):
    """Файл не подходит по формату — маршрут отвечает 400."""


def _norm(value) -> str:
    """Канонический вид текста для сравнения: без регистра и лишних пробелов."""
    return normalize_text(str(value or "")).lower()


def _norm_path(path: str) -> str:
    """Путь от корня в каноническом виде: уровни через ``" / "``."""
    parts = [part for part in str(path or "").split(rules.PATH_SEPARATOR) if part.strip()]
    return rules.PATH_SEPARATOR.join(_norm(part) for part in parts)


def _actor_login() -> str:
    """Логин текущего пользователя (для отметки «кто назначил»)."""
    try:
        return audit.actor_login()
    except Exception:  # noqa: BLE001 — вне запроса логина нет
        return ""


def _iso(value) -> str | None:
    """Дата-время в ISO-формате или ``None``."""
    if value is None:
        return None
    return value.isoformat()


def _parse_datetime(value, title: str) -> dt.datetime | None:
    """Разбор даты-времени из файла: ``None``, пустая строка или ISO-формат."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, dt.datetime):
        return value.replace(tzinfo=None)
    try:
        parsed = dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise TransferFormatError(f"{title}: не удалось разобрать дату «{value}»") from error
    return parsed.replace(tzinfo=None)


# --- выгрузка ------------------------------------------------------------

def _employee_ref(employee: Employee | None, login_by_employee: dict[int, str]) -> dict:
    """Ссылка на сотрудника в файле: табельный номер, email, логин, ФИО."""
    if employee is None:
        return {}
    return {
        "externalId": employee.source_id or "",
        "email": (employee.email or "").lower(),
        "login": login_by_employee.get(employee.id, ""),
        "fullName": employee.full_name or "",
    }


def export_structure(max_depth: int | None = None) -> dict:
    """Собрать файл ``podelu.org-structure`` из текущего состояния портала.

    В файл попадают все подразделения, их назначения руководителей, все
    функциональные линии и замещения, а также настройка предельной глубины.
    Сотрудники не выгружаются — только ссылки на них.
    """
    departments = Department.query.order_by(Department.id).all()
    by_id = {d.id: d for d in departments}
    employees = Employee.query.all()
    employees_by_id = {e.id: e for e in employees}
    login_by_employee = {user.employee_id: user.login
                         for user in User.query.filter(User.employee_id.isnot(None)).all()}
    leads = DepartmentLead.query.order_by(DepartmentLead.id).all()
    lines = ReportingLine.query.order_by(ReportingLine.id).all()
    acting = ActingAssignment.query.order_by(ActingAssignment.id).all()

    leads_by_department: dict[int, list[dict]] = {}
    for assignment in leads:
        employee = employees_by_id.get(assignment.employee_id)
        if employee is None:
            # назначение на несуществующего сотрудника в файл не попадает
            continue
        leads_by_department.setdefault(assignment.department_id, []).append({
            "employee": _employee_ref(employee, login_by_employee),
            "isPrimary": bool(assignment.is_primary),
        })

    items = []
    for department in sorted(departments, key=lambda d: (_norm_path(
            rules.department_path(d.id, by_id)), d.id)):
        items.append({
            "path": rules.department_path(department.id, by_id),
            "name": department.name,
            "description": department.description or "",
            "kind": department.kind or "department",
            "sortOrder": (department.sort_order
                          if department.sort_order is not None else 100),
            "reportsToNone": bool(department.reports_to_none),
            "leads": leads_by_department.get(department.id, []),
        })

    state = db.session.get(OrgStructureState, STATE_ID)
    return {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "exportedAt": dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "source": {
            "departments": len(departments),
            "employees": len(employees),
            # версия и отпечаток снимка структуры — по ним видно, что файл
            # выгружен из того же состояния, что и снимок на экране
            "structureVersion": get_structure_version(),
            "fingerprint": state.fingerprint if state is not None else None,
        },
        "settings": {"orgMaxDepth": max_depth},
        "departments": items,
        "lines": [{
            "employee": _employee_ref(employees_by_id.get(line.employee_id),
                                      login_by_employee),
            "manager": _employee_ref(employees_by_id.get(line.manager_id),
                                     login_by_employee),
            "startsAt": _iso(line.starts_at),
            "endsAt": _iso(line.ends_at),
            "comment": line.comment or "",
        } for line in lines],
        "acting": [{
            "acting": _employee_ref(employees_by_id.get(item.acting_employee_id),
                                    login_by_employee),
            "for": _employee_ref(employees_by_id.get(item.for_employee_id),
                                 login_by_employee),
            "startsAt": _iso(item.starts_at),
            "endsAt": _iso(item.ends_at),
            "comment": item.comment or "",
        } for item in acting],
    }


# --- разбор файла --------------------------------------------------------

def parse_transfer(source) -> dict:
    """Разобрать файл переноса: текст JSON, словарь или ``None``.

    Проверяются имя формата, версия, пределы размера и обязательные поля.
    """
    if isinstance(source, dict):
        payload = source
    else:
        text = source or ""
        if not isinstance(text, str):
            raise TransferFormatError("Файл переноса должен быть JSON")
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise TransferFormatError("Текст файла до 5 МБ")
        if not text.strip():
            raise TransferFormatError("Файл пустой")
        try:
            payload = json.loads(text)
        except ValueError as error:
            raise TransferFormatError("Файл переноса должен быть JSON") from error
    if not isinstance(payload, dict):
        raise TransferFormatError("Файл переноса должен быть объектом JSON")
    if payload.get("format") != FORMAT:
        raise TransferFormatError(f"Ожидается файл формата «{FORMAT}»")
    version = payload.get("version")
    if version != FORMAT_VERSION:
        raise TransferFormatError(
            f"Версия файла {version!r} не поддерживается (ожидается {FORMAT_VERSION})")
    departments = payload.get("departments")
    if not isinstance(departments, list) or not departments:
        raise TransferFormatError("В файле нет списка подразделений")
    if len(departments) > MAX_DEPARTMENTS:
        raise TransferFormatError(f"Не больше {MAX_DEPARTMENTS} подразделений в файле")
    for item in departments:
        if not isinstance(item, dict):
            raise TransferFormatError("Подразделение в файле должно быть объектом")
        path = item.get("path") or item.get("name")
        if not isinstance(path, str) or not path.strip():
            raise TransferFormatError("У подразделения в файле нет пути")
    for key in ("lines", "acting"):
        value = payload.get(key)
        if value is not None and not isinstance(value, list):
            raise TransferFormatError(f"Поле «{key}» должно быть списком")
    references = sum(len(item.get("leads") or []) for item in departments)
    references += len(payload.get("lines") or []) + len(payload.get("acting") or [])
    if references > MAX_REFERENCES:
        raise TransferFormatError(f"Не больше {MAX_REFERENCES} ссылок на сотрудников")
    return payload


# --- план ----------------------------------------------------------------

@dataclass
class TransferPlan:
    """План переноса: что создастся, что изменится и где ошибки."""

    departments: list = field(default_factory=list)   # строки подразделений
    leads: list = field(default_factory=list)         # назначения руководителей
    lines: list = field(default_factory=list)         # функциональные линии
    acting: list = field(default_factory=list)        # замещения
    settings: dict = field(default_factory=dict)      # настройки структуры
    missing_in_file: list = field(default_factory=list)  # пути отделов вне файла
    lines_skipped: int = 0    # линии, которые уже есть с тем же периодом
    acting_skipped: int = 0   # замещения, которые уже есть с тем же периодом
    errors: list = field(default_factory=list)        # ошибки уровня плана
    warnings: list = field(default_factory=list)      # пропуски с причиной

    @property
    def can_apply(self) -> bool:
        """Можно ли применить план: ошибок нет."""
        return not self.errors

    def as_dict(self) -> dict:
        """План в виде ответа API."""
        actions = [row["action"] for row in self.departments]
        lead_actions = [row["action"] for row in self.leads]
        return {
            "source": FORMAT,
            "canApply": self.can_apply,
            "summary": {
                "departments": len(self.departments),
                "createDepartments": actions.count("create"),
                "updateDepartments": actions.count("update"),
                "unchangedDepartments": actions.count("unchanged"),
                "addLeads": lead_actions.count("add"),
                "updateLeads": lead_actions.count("update"),
                "removeLeads": lead_actions.count("remove"),
                "addLines": sum(1 for row in self.lines if row["action"] == "add"),
                "addActing": sum(1 for row in self.acting if row["action"] == "add"),
                "skipLines": self.lines_skipped,
                "skipActing": self.acting_skipped,
                "applySettings": 1 if self.settings.get("changed") else 0,
                "missingInFile": len(self.missing_in_file),
                "errors": len(self.errors),
                "warnings": len(self.warnings),
            },
            "departments": self.departments,
            "leads": self.leads,
            "lines": self.lines,
            "acting": self.acting,
            "settings": self.settings,
            "missingInFile": self.missing_in_file,
            "errors": self.errors,
            "warnings": self.warnings,
        }


class _Planner:
    """Сборка плана переноса: подразделения, руководители, линии, замещения."""

    def __init__(self, payload: dict, *, max_depth: int,
                 skip_missing_employees: bool = False,
                 replace_leads: bool = False,
                 apply_settings: bool = False):
        self.payload = payload
        self.max_depth = max_depth
        self.skip_missing_employees = skip_missing_employees
        self.replace_leads = replace_leads
        self.apply_settings = apply_settings
        self.plan = TransferPlan()

        self.departments = Department.query.all()
        self.departments_by_id = {d.id: d for d in self.departments}
        self.employees = Employee.query.all()
        self.employees_by_id = {e.id: e for e in self.employees}
        self.leads = DepartmentLead.query.all()
        self.lines = ReportingLine.query.all()
        self.acting = ActingAssignment.query.all()

        # индексы сотрудников: табельный номер → email → логин
        self.by_external = {(_norm(e.source_id)): e for e in self.employees
                            if (e.source_id or "").strip()}
        self.by_email = {_norm(e.email): e for e in self.employees if (e.email or "").strip()}
        self.by_login = {}
        for user in User.query.filter(User.employee_id.isnot(None)).all():
            employee = self.employees_by_id.get(user.employee_id)
            if employee is not None:
                self.by_login.setdefault(_norm(user.login), employee)

        self.new_departments: list[dict] = []      # новые отделы: {key, parent_key, ...}
        self.department_keys: dict[str, int | None] = {}  # норм. путь → id отдела
        self.matched_ids: set[int] = set()         # существующие отделы из файла
        self._next_key = -1

    # --- сотрудники ---

    def _resolve_employee(self, ref, title: str) -> Employee | None:
        """Сотрудник по ссылке из файла: табельный номер → email → логин."""
        if not isinstance(ref, dict):
            self.plan.errors.append(f"{title}: ссылка на сотрудника повреждена")
            return None
        external = _norm(ref.get("externalId"))
        email = _norm(ref.get("email"))
        login = _norm(ref.get("login"))
        if not (external or email or login):
            # ссылка без идентификаторов не разрешится ни в одном окружении
            self.plan.errors.append(
                f"{title}: в ссылке нет ни табельного номера, ни email, ни логина")
            return None

        by_external_id = self.by_external.get(external) if external else None
        by_email_value = self.by_email.get(email) if email else None
        by_login_value = self.by_login.get(login) if login else None
        found = [item for item in (by_external_id, by_email_value, by_login_value)
                 if item is not None]
        if len({item.id for item in found}) > 1:
            # табельный номер из одного окружения может совпасть с чужим в другом
            names = ", ".join(sorted({item.full_name for item in found}))
            self.plan.errors.append(
                f"{title}: ссылка указывает на разных сотрудников ({names}) — "
                "файл повреждён или сотрудник сменил email")
            return None
        employee = by_external_id or by_email_value or by_login_value
        if employee is None:
            name = ref.get("fullName") or ref.get("email") or ref.get("externalId") or "?"
            message = f"{title}: сотрудник «{name}» не найден в этом окружении"
            if self.skip_missing_employees:
                self.plan.warnings.append(message + " — назначение пропущено")
            else:
                self.plan.errors.append(message)
        return employee

    # --- подразделения ---

    def _department_key(self) -> int:
        self._next_key -= 1
        return self._next_key

    def _plan_departments(self) -> None:
        """Сопоставление по пути от корня: совпавшие обновляются, новые создаются."""
        for department in self.departments:
            path = _norm_path(rules.department_path(department.id, self.departments_by_id))
            self.department_keys[path] = department.id

        items = self.payload.get("departments") or []
        # сначала родители: порядок в файле может быть любым
        ordered = sorted(items, key=lambda item: len(
            [part for part in str(item.get("path") or item.get("name") or "")
             .split(rules.PATH_SEPARATOR) if part.strip()]))
        seen: set[str] = set()
        for item in ordered:
            raw_path = str(item.get("path") or item.get("name") or "").strip()
            path = _norm_path(raw_path)
            if path in seen:
                self.plan.errors.append(f"Путь «{raw_path}» встречается в файле дважды")
                continue
            seen.add(path)

            parts = [part.strip() for part in raw_path.split(rules.PATH_SEPARATOR)
                     if part.strip()]
            name = (item.get("name") or parts[-1] or "").strip()
            if item.get("name") and _norm(item.get("name")) != _norm(parts[-1]):
                # иначе отдел встанет в дерево не по тому пути, что в файле
                self.plan.errors.append(
                    f"«{raw_path}»: название «{item.get('name')}» не совпадает "
                    "с последним уровнем пути")
                continue
            if len(name) > rules.DEPARTMENT_NAME_MAX:
                self.plan.errors.append(
                    f"«{raw_path}»: название длиннее {rules.DEPARTMENT_NAME_MAX} символов")
                continue
            parent_path = rules.PATH_SEPARATOR.join(parts[:-1])
            parent_key = self.department_keys.get(_norm_path(parent_path)) if parent_path else None
            if parent_path and parent_key is None:
                self.plan.errors.append(
                    f"«{raw_path}»: родитель «{parent_path}» не найден в файле")
                continue

            kind = str(item.get("kind") or "department").strip() or "department"
            if len(kind) > KIND_MAX:
                self.plan.errors.append(
                    f"«{raw_path}»: тип уровня длиннее {KIND_MAX} символов")
                continue
            raw_order = item.get("sortOrder")
            if raw_order is None:
                sort_order = 100
            else:
                try:
                    sort_order = int(raw_order)
                except (TypeError, ValueError):
                    self.plan.errors.append(
                        f"«{raw_path}»: порядок «{raw_order}» не число")
                    continue
            values = {
                "description": str(item.get("description") or ""),
                "kind": kind,
                "sort_order": sort_order,
                "reports_to_none": bool(item.get("reportsToNone")),
            }
            department_id = self.department_keys.get(path)
            if department_id is None:
                key = self._department_key()
                self.new_departments.append({
                    "key": key,
                    "parent_key": parent_key,
                    "path": raw_path,
                    "name": name,
                    **values,
                })
                self.department_keys[path] = key
                self.plan.departments.append({
                    "path": raw_path,
                    "parentPath": parent_path,
                    "name": name,
                    "action": "create",
                    "changes": {},
                    "kind": values["kind"],
                    "sortOrder": values["sort_order"],
                    "reportsToNone": values["reports_to_none"],
                    "leads": [],
                })
                continue

            self.matched_ids.add(department_id)
            department = self.departments_by_id.get(department_id)
            changes = {}
            if department is not None:
                current = {
                    "description": department.description or "",
                    "kind": department.kind or "department",
                    "sort_order": (department.sort_order
                                   if department.sort_order is not None else 100),
                    "reports_to_none": bool(department.reports_to_none),
                }
                changes = {field: [current[field], values[field]]
                           for field in DEPARTMENT_FIELDS if current[field] != values[field]}
            self.plan.departments.append({
                "path": raw_path,
                "parentPath": parent_path,
                "name": name,
                "action": "update" if changes else "unchanged",
                "changes": changes,
                "kind": values["kind"],
                "sortOrder": values["sort_order"],
                "reportsToNone": values["reports_to_none"],
                "leads": [],
            })

        # подразделения, которых в файле нет, остаются на месте — показываем их
        self.plan.missing_in_file = sorted(
            rules.department_path(department.id, self.departments_by_id)
            for department in self.departments
            if department.id not in self.matched_ids)

    # --- руководители ---

    def _plan_leads(self) -> None:
        """Назначения руководителей: добавление, смена основного, снятие по флагу."""
        existing_by_department: dict[int, dict[int, DepartmentLead]] = {}
        for assignment in self.leads:
            existing_by_department.setdefault(assignment.department_id, {})[
                assignment.employee_id] = assignment

        for item in self.payload.get("departments") or []:
            raw_path = str(item.get("path") or item.get("name") or "").strip()
            path = _norm_path(raw_path)
            department_id = self.department_keys.get(path)
            if department_id is None:
                continue
            file_leads = item.get("leads") or []
            if not isinstance(file_leads, list):
                self.plan.errors.append(f"«{raw_path}»: список руководителей повреждён")
                continue

            primary_in_file = [lead for lead in file_leads
                               if isinstance(lead, dict) and lead.get("isPrimary")]
            if len(primary_in_file) > 1:
                self.plan.errors.append(
                    f"«{raw_path}»: в файле несколько основных руководителей")
                continue

            wanted: dict[int, bool] = {}
            for lead in file_leads:
                if not isinstance(lead, dict):
                    self.plan.errors.append(f"«{raw_path}»: назначение руководителя повреждено")
                    continue
                employee = self._resolve_employee(
                    lead.get("employee"), f"«{raw_path}», руководитель")
                if employee is None:
                    continue
                wanted[employee.id] = bool(lead.get("isPrimary"))

            current = existing_by_department.get(department_id, {}) \
                if department_id in self.departments_by_id else {}
            for employee_id, is_primary in wanted.items():
                assignment = current.get(employee_id)
                if assignment is None:
                    self.plan.leads.append({
                        "path": raw_path,
                        "employeeId": employee_id,
                        "employeeName": self.employees_by_id[employee_id].full_name,
                        "action": "add",
                        "isPrimary": is_primary,
                    })
                elif bool(assignment.is_primary) != is_primary:
                    self.plan.leads.append({
                        "path": raw_path,
                        "employeeId": employee_id,
                        "employeeName": self.employees_by_id[employee_id].full_name,
                        "action": "update",
                        "isPrimary": is_primary,
                    })
            if self.replace_leads:
                for employee_id, assignment in current.items():
                    if employee_id in wanted:
                        continue
                    self.plan.leads.append({
                        "path": raw_path,
                        "employeeId": employee_id,
                        "employeeName": self.employees_by_id[employee_id].full_name,
                        "action": "remove",
                        "isPrimary": bool(assignment.is_primary),
                    })

    # --- функциональные линии ---

    def _existing_line(self, employee_id: int, manager_id: int) -> ReportingLine | None:
        """Линия с той же парой: в базе она единственная на пару."""
        for line in self.lines:
            if line.employee_id == employee_id and line.manager_id == manager_id:
                return line
        return None

    def _plan_lines(self) -> None:
        """Функциональные линии: добавляем новые, существующие не трогаем."""
        direct = {e.id: e.manager_id for e in self.employees}
        functional: dict[int, list[int]] = {}
        for line in self.lines:
            functional.setdefault(line.employee_id, []).append(line.manager_id)
        planned: list[tuple[int, int]] = []   # пары из файла, которых ещё нет

        for index, item in enumerate(self.payload.get("lines") or [], start=1):
            title = f"Линия подчинения №{index}"
            if not isinstance(item, dict):
                self.plan.errors.append(f"{title}: запись повреждена")
                continue
            employee = self._resolve_employee(item.get("employee"), title)
            manager = self._resolve_employee(item.get("manager"), title)
            if employee is None or manager is None:
                continue
            if employee.id == manager.id:
                self.plan.errors.append(f"{title}: сотрудник не может подчиняться сам себе")
                continue
            starts_at = _parse_datetime(item.get("startsAt"), f"{title}, начало")
            ends_at = _parse_datetime(item.get("endsAt"), f"{title}, окончание")
            if starts_at is not None and ends_at is not None and ends_at <= starts_at:
                self.plan.errors.append(f"{title}: окончание раньше начала")
                continue
            existing_line = self._existing_line(employee.id, manager.id)
            if existing_line is not None or (employee.id, manager.id) in planned:
                # линия на пару в базе одна: повторная загрузка файла её не дублирует
                self.plan.lines_skipped += 1
                if existing_line is not None and (existing_line.starts_at != starts_at
                                                  or existing_line.ends_at != ends_at):
                    self.plan.warnings.append(
                        f"{title}: линия «{employee.full_name}» → «{manager.full_name}» "
                        "уже есть с другим периодом — существующая не изменяется")
                continue
            if employee.manager_id == manager.id:
                self.plan.warnings.append(
                    f"{title}: «{employee.full_name}» и так подчиняется этому руководителю — линия пропущена")
                continue
            if line_rules.has_line_cycle(employee.id, manager.id, direct, functional):
                self.plan.errors.append(
                    f"{title}: линия замкнёт подчинение — «{employee.full_name}» "
                    f"уже подчиняется «{manager.full_name}» через других")
                continue
            planned.append((employee.id, manager.id))
            functional.setdefault(employee.id, []).append(manager.id)
            self.plan.lines.append({
                "employeeId": employee.id,
                "employeeName": employee.full_name,
                "managerId": manager.id,
                "managerName": manager.full_name,
                "action": "add",
                "startsAt": _iso(starts_at),
                "endsAt": _iso(ends_at),
                "comment": str(item.get("comment") or "")[:line_rules.COMMENT_MAX],
            })

    # --- замещения ---

    def _acting_exists(self, acting_id: int, for_id: int,
                       starts_at, ends_at, planned: list) -> bool:
        """Есть ли уже замещение той же пары с пересекающимся периодом."""
        for record in self.acting:
            if (record.acting_employee_id == acting_id
                    and record.for_employee_id == for_id
                    and line_rules.periods_overlap(record.starts_at, record.ends_at,
                                                   starts_at, ends_at)):
                return True
        return any(item[0] == acting_id and item[1] == for_id
                   and line_rules.periods_overlap(item[2], item[3], starts_at, ends_at)
                   for item in planned)

    def _plan_acting(self) -> None:
        """Замещения: добавляем новые, пересекающиеся с существующими пропускаем."""
        planned: list[tuple] = []   # (замещающий, кого, начало, конец)
        for index, item in enumerate(self.payload.get("acting") or [], start=1):
            title = f"Замещение №{index}"
            if not isinstance(item, dict):
                self.plan.errors.append(f"{title}: запись повреждена")
                continue
            acting = self._resolve_employee(item.get("acting"), title)
            target = self._resolve_employee(item.get("for"), title)
            if acting is None or target is None:
                continue
            if acting.id == target.id:
                self.plan.errors.append(f"{title}: сотрудник не может замещать сам себя")
                continue
            starts_at = _parse_datetime(item.get("startsAt"), f"{title}, начало")
            ends_at = _parse_datetime(item.get("endsAt"), f"{title}, окончание")
            if starts_at is None:
                self.plan.errors.append(f"{title}: не указано начало замещения")
                continue
            if ends_at is not None and ends_at <= starts_at:
                self.plan.errors.append(f"{title}: окончание раньше начала")
                continue
            if self._acting_exists(acting.id, target.id, starts_at, ends_at, planned):
                # такое замещение уже есть — повторная загрузка файла его не дублирует
                self.plan.acting_skipped += 1
                continue
            planned.append((acting.id, target.id, starts_at, ends_at))
            self.plan.acting.append({
                "actingId": acting.id,
                "actingName": acting.full_name,
                "forId": target.id,
                "forName": target.full_name,
                "action": "add",
                "startsAt": _iso(starts_at),
                "endsAt": _iso(ends_at),
                "comment": str(item.get("comment") or "")[:line_rules.COMMENT_MAX],
            })

    # --- настройки ---

    def _plan_settings(self) -> None:
        """Настройка предельной глубины: едет вместе с деревом."""
        settings = self.payload.get("settings") or {}
        if not isinstance(settings, dict) or "orgMaxDepth" not in settings:
            self.plan.settings = {"orgMaxDepth": None, "changed": False}
            return
        raw = settings.get("orgMaxDepth")
        try:
            value = int(raw)
        except (TypeError, ValueError):
            self.plan.errors.append(
                f"Настройка orgMaxDepth: «{raw}» не число")
            self.plan.settings = {"orgMaxDepth": None, "changed": False}
            return
        if not DEPTH_MIN <= value <= DEPTH_MAX:
            self.plan.errors.append(
                f"Настройка orgMaxDepth: допустимо от {DEPTH_MIN} до {DEPTH_MAX}")
            self.plan.settings = {"orgMaxDepth": None, "changed": False}
            return
        changed = bool(self.apply_settings) and value != self.max_depth
        self.plan.settings = {
            "orgMaxDepth": value,
            "portal": self.max_depth,
            "changed": changed,
            "applied": bool(self.apply_settings),
        }
        if not self.apply_settings and value != self.max_depth:
            self.plan.warnings.append(
                "Настройка глубины из файла не применяется: флаг «применить настройки» не передан")

    # --- глубина ---

    def _check_depth(self) -> None:
        """Глубина дерева после переноса не должна превышать предел."""
        limit = self.max_depth
        settings = self.plan.settings or {}
        if settings.get("applied") and settings.get("orgMaxDepth"):
            limit = int(settings["orgMaxDepth"])
        parent_by_id: dict[int, int | None] = {
            d.id: d.parent_id for d in self.departments}
        for item in self.new_departments:
            parent_by_id[item["key"]] = item["parent_key"]
        depth = rules.tree_max_depth(parent_by_id)
        if depth > limit:
            self.plan.errors.append(
                f"После переноса глубина структуры {depth} превышает предел {limit}")

    # --- сборка ---

    def build(self) -> TransferPlan:
        self._plan_departments()
        self._plan_leads()
        self._plan_lines()
        self._plan_acting()
        self._plan_settings()
        self._check_depth()
        # состав руководителей подразделения — в строке подразделения
        for row in self.plan.departments:
            row["leads"] = [lead for lead in self.plan.leads if lead["path"] == row["path"]]
        return self.plan


def plan_transfer(payload, *, max_depth: int = rules.DEFAULT_MAX_DEPTH,
                  skip_missing_employees: bool = False,
                  replace_leads: bool = False,
                  apply_settings: bool = False) -> TransferPlan:
    """План переноса без записи в базу."""
    data = parse_transfer(payload)
    planner = _Planner(data, max_depth=max_depth,
                       skip_missing_employees=skip_missing_employees,
                       replace_leads=replace_leads,
                       apply_settings=apply_settings)
    return planner.build()


def apply_transfer(payload, *, max_depth: int = rules.DEFAULT_MAX_DEPTH,
                   skip_missing_employees: bool = False,
                   replace_leads: bool = False,
                   apply_settings: bool = False) -> tuple[TransferPlan, bool]:
    """Применить перенос одной транзакцией.

    Возвращает ``(план, применено ли)``. Если в плане есть ошибки, ничего не
    меняется и ``applied`` — ``False``. Фиксацию делает вызывающий код.
    """
    data = parse_transfer(payload)
    planner = _Planner(data, max_depth=max_depth,
                       skip_missing_employees=skip_missing_employees,
                       replace_leads=replace_leads,
                       apply_settings=apply_settings)
    plan = planner.build()
    if not plan.can_apply:
        return plan, False

    actor = _actor_login()
    # 1. подразделения: родители раньше детей — план уже отсортирован по глубине
    key_to_id: dict[int, int] = {}
    for item in planner.new_departments:
        parent_id = item["parent_key"]
        if parent_id is not None and parent_id < 0:
            parent_id = key_to_id.get(parent_id)
        department = Department(
            name=item["name"],
            parent_id=parent_id,
            description=item["description"],
            kind=item["kind"],
            sort_order=item["sort_order"],
            reports_to_none=item["reports_to_none"],
        )
        db.session.add(department)
        db.session.flush()
        key_to_id[item["key"]] = department.id
    # 2. совпавшие подразделения: обновляем поля
    for row in plan.departments:
        if row["action"] != "update":
            continue
        department_id = planner.department_keys.get(_norm_path(row["path"]))
        department = db.session.get(Department, department_id) if department_id else None
        if department is None:
            continue
        for field_name, pair in (row["changes"] or {}).items():
            setattr(department, field_name, pair[1])
    db.session.flush()

    def department_id_of(path: str) -> int | None:
        value = planner.department_keys.get(_norm_path(path))
        if value is not None and value < 0:
            return key_to_id.get(value)
        return value

    # 3. руководители
    for row in plan.leads:
        department_id = department_id_of(row["path"])
        if department_id is None:
            continue
        assignment = DepartmentLead.query.filter_by(
            department_id=department_id, employee_id=row["employeeId"]).first()
        if row["action"] == "remove":
            if assignment is not None:
                db.session.delete(assignment)
            continue
        if assignment is None:
            assignment = DepartmentLead(department_id=department_id,
                                        employee_id=row["employeeId"],
                                        is_primary=row["isPrimary"],
                                        created_by=actor)
            db.session.add(assignment)
        else:
            assignment.is_primary = row["isPrimary"]
        if row["isPrimary"]:
            for other in DepartmentLead.query.filter_by(department_id=department_id).all():
                if other.employee_id != row["employeeId"]:
                    other.is_primary = False
    db.session.flush()

    # 4. функциональные линии
    for row in plan.lines:
        if row["action"] != "add":
            continue
        db.session.add(ReportingLine(
            employee_id=row["employeeId"],
            manager_id=row["managerId"],
            kind="functional",
            starts_at=dt.datetime.fromisoformat(row["startsAt"]) if row["startsAt"] else None,
            ends_at=dt.datetime.fromisoformat(row["endsAt"]) if row["endsAt"] else None,
            comment=row["comment"],
            created_by=actor,
        ))
    # 5. замещения
    for row in plan.acting:
        if row["action"] != "add":
            continue
        db.session.add(ActingAssignment(
            acting_employee_id=row["actingId"],
            for_employee_id=row["forId"],
            starts_at=dt.datetime.fromisoformat(row["startsAt"]),
            ends_at=dt.datetime.fromisoformat(row["endsAt"]) if row["endsAt"] else None,
            comment=row["comment"],
            created_by=actor,
        ))
    # 6. настройки структуры
    settings = plan.settings or {}
    if settings.get("changed") and settings.get("orgMaxDepth"):
        row = db.session.get(SystemSetting, "org_max_depth")
        if row is None:
            row = SystemSetting(key="org_max_depth")
            db.session.add(row)
        row.value = str(int(settings["orgMaxDepth"]))

    bump_structure_version()
    return plan, True

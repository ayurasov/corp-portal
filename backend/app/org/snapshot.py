"""Снимок структуры компании (релиз 1.8.0).

Снимок — это дерево отделов со счётчиками, руководителями, списком людей и
отпечатком состояния. Собирается он ровно четырьмя запросами (отделы, активные
сотрудники, назначения руководителей, линии функционального подчинения), а
дальше считается в памяти.

Люди появились в снимке в порции 4 (четыре представления структуры): без них
не собрать схему «кто кому подчиняется» и поиск по людям. Руководитель
сотрудника отдаётся уже вычисленным по правилам — клиент правило не знает.

Кэш процесса: ``{версия: снимок}``. Версия структуры растёт при каждом
изменении, поэтому снимок пересобирается только когда версия изменилась
(и когда сменилась база — ключ кэша включает строку подключения).
"""

from __future__ import annotations

import datetime as dt
import hashlib

from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Department, DepartmentLead, Employee, ReportingLine
from app.org import lines as line_rules
from app.org import rules
from app.org.state import get_structure_version

# Кэш процесса: {"key": (подключение, версия), "payload": снимок}.
_CACHE: dict = {"key": None, "payload": None}


def build_structure_snapshot() -> dict:
    """Собрать снимок структуры: дерево, счётчики, люди и отпечаток.

    Ровно четыре запроса: отделы, активные сотрудники (с должностями),
    назначения руководителей и линии функционального подчинения. Всё остальное
    считается в памяти.
    """
    departments = db.session.query(Department).all()
    employees = (db.session.query(Employee)
                 .options(joinedload(Employee.position))
                 .filter(Employee.is_active.is_(True)).all())
    # назначения руководителей вместе с сотрудником и его должностью — одним
    # запросом, чтобы не ходить в базу по каждому назначению
    leads = (db.session.query(DepartmentLead)
             .options(joinedload(DepartmentLead.employee).joinedload(Employee.position))
             .all())
    # линии функционального подчинения — четвёртым запросом; действующие
    # отбираются в памяти, потому что период полуоткрытый и сравнивается с
    # «сейчас» (снимок кэшируется до следующего изменения версии структуры)
    reporting_lines = db.session.query(ReportingLine).all()
    now = dt.datetime.utcnow()

    departments_by_id = {d.id: d for d in departments}
    parent_by_id = {d.id: d.parent_id for d in departments}
    employees_by_id = {e.id: e for e in employees}

    # основной руководитель отдела и все назначения отдела
    leads_by_department: dict[int, int] = {}
    leads_of_department: dict[int, list] = {}
    for lead in leads:
        leads_of_department.setdefault(lead.department_id, []).append(lead)
        if lead.is_primary:
            leads_by_department[lead.department_id] = lead.employee_id
    for items in leads_of_department.values():
        items.sort(key=lambda item: (not item.is_primary,
                                    _employee_name(item.employee),
                                    item.id))

    # сотрудники по отделам и штат отдела
    employees_of_department: dict[int, list] = {}
    for e in employees:
        if e.department_id:
            employees_of_department.setdefault(e.department_id, []).append(e)

    # руководитель каждого сотрудника по правилам
    resolved: dict[int, int | None] = {}
    for e in employees:
        resolved[e.id] = rules.resolve_manager(
            e, leads_by_department, departments_by_id, employees_by_id)

    # сколько сотрудников по правилу подчиняется каждому руководителю —
    # по всей компании, а не только внутри отдела: руководитель отдела часто
    # ведёт людей из других подразделений
    reports_by_manager: dict[int, int] = {}
    for manager_id in resolved.values():
        if manager_id is not None:
            reports_by_manager[manager_id] = reports_by_manager.get(manager_id, 0) + 1

    # действующие функциональные линии: период открыт и оба участника активны
    # (неактивный сотрудник в снимок не попадает, такая линия не рисуется)
    functional_by_employee: dict[int, list[int]] = {}
    functional_reports: dict[int, int] = {}
    for line in sorted(reporting_lines, key=lambda item: item.id):
        if line.employee_id not in employees_by_id or line.manager_id not in employees_by_id:
            continue
        if line.employee_id == line.manager_id:
            continue
        if not line_rules.is_period_active(line.starts_at, line.ends_at, now):
            continue
        functional_by_employee.setdefault(line.employee_id, []).append(line.manager_id)
        functional_reports[line.manager_id] = functional_reports.get(line.manager_id, 0) + 1

    children_by_parent: dict[int, list] = {}
    for d in departments:
        if d.parent_id is not None:
            children_by_parent.setdefault(d.parent_id, []).append(d)

    def node(department: Department) -> dict:
        kids = [node(child) for child in
                sorted(children_by_parent.get(department.id, []),
                       key=lambda c: (c.sort_order or 0, c.name or ""))]
        staff = employees_of_department.get(department.id, [])
        lead_id = leads_by_department.get(department.id)
        primary = next((item for item in leads_of_department.get(department.id, [])
                        if item.is_primary), None)
        direct_reports = reports_by_manager.get(lead_id, 0) if lead_id is not None else 0
        without_lead = sum(1 for e in staff if resolved.get(e.id) is None)
        return {
            "id": department.id,
            "name": department.name,
            "description": department.description or "",
            "kind": department.kind or "department",
            "sortOrder": department.sort_order if department.sort_order is not None else 100,
            "reportsToNone": bool(department.reports_to_none),
            "directCount": len(staff),
            "totalCount": len(staff) + sum(k["totalCount"] for k in kids),
            "directReports": direct_reports,
            "staffWithoutLead": without_lead,
            "lead": _lead_payload(primary.employee if primary is not None else None),
            "leads": [_lead_item(item) for item in leads_of_department.get(department.id, [])],
            "children": kids,
        }

    roots = [node(d) for d in departments if d.parent_id is None]
    roots.sort(key=lambda n: (n["sortOrder"], n["name"]))

    return {
        "items": roots,
        "people": _people_payload(employees, resolved, reports_by_manager,
                                  functional_by_employee, functional_reports),
        "depth": rules.tree_max_depth(parent_by_id),
        "fingerprint": _fingerprint(departments, employees, leads, reporting_lines),
    }


def flat_departments(snapshot: dict) -> list[dict]:
    """Плоские строки подразделений: путь от корня, уровень, руководитель, счётчики.

    Строки идут в порядке дерева (тот же порядок, что и на экране), поэтому
    выгрузка CSV совпадает с таблицей представления. Используется серверной
    выгрузкой ``/api/structure/export``.
    """
    rows: list[dict] = []

    def walk(nodes, parent_path: str, parent_id, level: int) -> None:
        for node in nodes or []:
            name = node.get("name") or ""
            path = f"{parent_path}{rules.PATH_SEPARATOR}{name}" if parent_path else name
            kids = node.get("children") or []
            lead = node.get("lead") or None
            rows.append({
                "id": node.get("id"),
                "name": name,
                "path": path,
                "parentPath": parent_path,
                "parentId": parent_id,
                "level": level,
                "kind": node.get("kind") or "department",
                "leadId": lead.get("id") if lead else None,
                "leadName": lead.get("fullName") if lead else "",
                "leadPosition": (lead.get("position") or "") if lead else "",
                "leadCount": len(node.get("leads") or []),
                "directCount": int(node.get("directCount") or 0),
                "totalCount": int(node.get("totalCount") or 0),
                "childCount": len(kids),
                "branchUnitCount": _branch_units(node),
                "directReports": int(node.get("directReports") or 0),
                "staffWithoutLead": int(node.get("staffWithoutLead") or 0),
            })
            walk(kids, path, node.get("id"), level + 1)

    walk(snapshot.get("items") or [], "", None, 1)
    return rows


def _branch_units(node: dict) -> int:
    """Сколько подразделений во всей ветке узла (без него самого)."""
    return sum(1 + _branch_units(child) for child in (node.get("children") or []))


def _people_payload(employees, resolved, reports_by_manager,
                    functional_by_employee, functional_reports) -> list[dict]:
    """Сотрудники снимка: подразделение, руководитель по правилам, линии.

    ``managerId`` — явный руководитель из карточки сотрудника, а
    ``managerResolvedId`` — тот, кто получился по правилам структуры (явный →
    руководитель отдела → предок → обрыв на «первом лице»). Клиент рисует
    схему подчинения именно по ``managerResolvedId``: правило живёт на сервере.
    """
    people = [{
        "id": e.id,
        "fullName": e.full_name,
        "position": e.position.name if e.position else None,
        "departmentId": e.department_id,
        "managerId": e.manager_id,
        "managerResolvedId": resolved.get(e.id),
        "functionalManagerIds": functional_by_employee.get(e.id, []),
        "directReports": reports_by_manager.get(e.id, 0),
        "functionalReports": functional_reports.get(e.id, 0),
        "photoUrl": f"/api/photos/{e.id}.jpg" if e.photo_file else None,
    } for e in sorted(employees, key=lambda item: (item.full_name or "", item.id))]
    return people


def get_structure_snapshot() -> dict:
    """Снимок структуры из кэша процесса; пересобирается при смене версии."""
    version = get_structure_version()
    key = (str(db.engine.url), version)
    payload = _CACHE.get("payload")
    if payload is not None and _CACHE.get("key") == key:
        return payload
    snapshot = build_structure_snapshot()
    snapshot["version"] = version
    _CACHE["key"] = key
    _CACHE["payload"] = snapshot
    return snapshot


def clear_structure_cache() -> None:
    """Сбросить кэш снимка (после правок данных в обход портала)."""
    _CACHE["key"] = None
    _CACHE["payload"] = None


def _employee_name(employee) -> str:
    """ФИО сотрудника (для сортировки назначений)."""
    if employee is None:
        return ""
    return employee.full_name or ""


def _lead_payload(employee) -> dict | None:
    """Основной руководитель отдела — как в прежнем ответе структуры."""
    if employee is None:
        return None
    return {"id": employee.id, "fullName": employee.full_name,
            "position": employee.position.name if employee.position else None}


def _lead_item(assignment) -> dict:
    """Назначение руководителя отдела.

    ``id`` — сотрудник, как и в поле ``lead``; ``employeeId`` — он же явным
    именем, чтобы админка могла снять назначение; ``assignmentId`` — строка
    таблицы назначений.
    """
    employee = assignment.employee
    employee_id = employee.id if employee is not None else None
    return {
        "id": employee_id,
        "employeeId": employee_id,
        "assignmentId": assignment.id,
        "fullName": employee.full_name if employee is not None else "",
        "position": employee.position.name if employee is not None and employee.position else None,
        "isPrimary": bool(assignment.is_primary),
    }


def _fingerprint(departments, employees, leads, reporting_lines=()) -> str:
    """Отпечаток состояния структуры: sha256 от канонической сериализации.

    В сериализацию входят отделы (идентификатор, название, родитель, тип,
    порядок, признак «никому не подчиняется»), сотрудники (отдел и
    руководитель), назначения руководителей и линии функционального
    подчинения.
    """
    lines: list[str] = []
    for d in sorted(departments, key=lambda item: item.id):
        lines.append("d|{}|{}|{}|{}|{}|{}".format(
            d.id, d.name, d.parent_id, d.kind or "department",
            d.sort_order if d.sort_order is not None else 100,
            int(bool(d.reports_to_none))))
    for e in sorted(employees, key=lambda item: item.id):
        lines.append("e|{}|{}|{}".format(e.id, e.department_id, e.manager_id))
    for lead in sorted(leads, key=lambda item: item.id):
        lines.append("l|{}|{}|{}|{}".format(
            lead.id, lead.department_id, lead.employee_id, int(bool(lead.is_primary))))
    for line in sorted(reporting_lines, key=lambda item: item.id):
        lines.append("f|{}|{}|{}".format(line.id, line.employee_id, line.manager_id))
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()

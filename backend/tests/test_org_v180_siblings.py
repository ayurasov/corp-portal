"""Тесты уникальности названия отдела среди соседей (релиз 1.8.0, порция 2в).

Глобальная уникальность названия снята: одинаковые названия допустимы в
разных ветках структуры. Уникальность действует среди соседей — внутри
одного родителя и без учёта регистра; для корневых отделов соседи — все
корневые отделы.

Проверяем:
  * одноимённые отделы в разных родителях создаются;
  * одноимённый сосед отклоняется с 409 (в том числе в другом регистре);
  * два корневых отдела-тёзки отклоняются с 409;
  * переименование в имя соседа и перенос к соседу-тёзке отклоняются с 409;
  * перенос туда, где имя свободно, проходит;
  * фильтр каталога по названию отдаёт сотрудников обоих отделов, а путь
    в справочнике их различает.
"""

import pytest

from app.extensions import db
from app.models import Department, Employee
from conftest import login


@pytest.fixture()
def portal(client):
    """Клиент с входом администратора."""
    login(client)
    return client


def _create(portal, name, parent_id=None):
    """Создать отдел через API: ``(ответ, идентификатор)``."""
    body = {"name": name}
    if parent_id is not None:
        body["parentId"] = parent_id
    res = portal.post("/api/departments", json=body)
    return res, res.get_json().get("id") if res.status_code == 201 else None


def _employee(name, department):
    """Сотрудник отдела (в своей транзакции)."""
    e = Employee(full_name=name, department_id=department.id)
    db.session.add(e)
    db.session.commit()
    return e


# --- одноимённые отделы в разных ветках ---

def test_same_name_in_different_parents_allowed(portal):
    """Одинаковые названия в разных родителях — оба отдела создаются."""
    _, parent_a = _create(portal, "Родитель-А")
    _, parent_b = _create(portal, "Родитель-Б")
    first, first_id = _create(portal, "Отдел кадров", parent_a)
    second, second_id = _create(portal, "Отдел кадров", parent_b)
    assert first.status_code == 201 and second.status_code == 201
    assert first_id != second_id


def test_same_name_in_same_parent_conflicts(portal):
    """Одноимённый сосед отклоняется с 409."""
    _, parent_id = _create(portal, "Родитель-один")
    created, _ = _create(portal, "Отдел кадров", parent_id)
    assert created.status_code == 201
    duplicate, _ = _create(portal, "Отдел кадров", parent_id)
    assert duplicate.status_code == 409
    assert "уже есть отдел" in (duplicate.get_json().get("message") or "")


def test_same_name_ignores_case(portal):
    """Название сравнивается без учёта регистра."""
    _, parent_id = _create(portal, "Родитель-регистр")
    created, _ = _create(portal, "Отдел кадров", parent_id)
    assert created.status_code == 201
    duplicate, _ = _create(portal, "отдел КАДРОВ", parent_id)
    assert duplicate.status_code == 409


def test_two_root_departments_with_same_name_conflict(portal):
    """Два корневых отдела-тёзки отклоняются с 409."""
    created, _ = _create(portal, "Корневой отдел")
    assert created.status_code == 201
    duplicate, _ = _create(portal, "Корневой отдел")
    assert duplicate.status_code == 409


# --- переименование и перенос ---

def test_rename_to_sibling_name_conflicts(portal):
    """Переименование в имя соседа отклоняется с 409."""
    _, parent_id = _create(portal, "Родитель-переименование")
    _, first_id = _create(portal, "Первый отдел", parent_id)
    _, second_id = _create(portal, "Второй отдел", parent_id)
    res = portal.patch(f"/api/departments/{second_id}", json={"name": "Первый отдел"})
    assert res.status_code == 409
    # первый отдел не пострадал
    assert portal.get("/api/directories").status_code == 200
    names = [d["name"] for d in portal.get("/api/directories").get_json()["departments"]]
    assert names.count("Первый отдел") == 1
    assert first_id is not None


def test_move_into_parent_with_same_named_child_conflicts(portal):
    """Перенос к родителю, где уже есть отдел-тёзка, отклоняется с 409."""
    _, parent_a = _create(portal, "Родитель-приёмник")
    _, parent_b = _create(portal, "Родитель-источник")
    _, _ = _create(portal, "Отдел кадров", parent_a)
    _, moving_id = _create(portal, "Отдел кадров", parent_b)
    res = portal.patch(f"/api/departments/{moving_id}", json={"parentId": parent_a})
    assert res.status_code == 409


def test_move_to_free_parent_allowed(portal):
    """Перенос туда, где имя свободно, проходит."""
    _, parent_a = _create(portal, "Родитель-свободный")
    _, parent_b = _create(portal, "Родитель-занятый")
    _, _ = _create(portal, "Отдел кадров", parent_b)
    _, moving_id = _create(portal, "Отдел кадров", parent_a)
    res = portal.patch(f"/api/departments/{moving_id}", json={"parentId": None})
    assert res.status_code == 204


def test_rename_to_free_name_allowed(portal):
    """Переименование в свободное имя проходит."""
    _, parent_id = _create(portal, "Родитель-свободное-имя")
    _, first_id = _create(portal, "Отдел кадров", parent_id)
    _, second_id = _create(portal, "Отдел охраны", parent_id)
    res = portal.patch(f"/api/departments/{second_id}", json={"name": "Отдел кадров-2"})
    assert res.status_code == 204
    assert first_id is not None


# --- контур: фильтр по названию и справочник ---

def test_filter_by_name_returns_both_departments(portal, app):
    """Фильтр каталога по названию отдаёт сотрудников обоих отделов-тёзок."""
    _, parent_a = _create(portal, "Родитель-фильтр-А")
    _, parent_b = _create(portal, "Родитель-фильтр-Б")
    _, first_id = _create(portal, "Отдел кадров", parent_a)
    _, second_id = _create(portal, "Отдел кадров", parent_b)
    with app.app_context():
        first = db.session.get(Department, first_id)
        second = db.session.get(Department, second_id)
        _employee("Сотрудник первого отдела", first)
        _employee("Сотрудник второго отдела", second)

    res = portal.get("/api/employees?department=Отдел кадров&perPage=500")
    assert res.status_code == 200
    items = res.get_json()["items"]
    assert {i["fullName"] for i in items} == {"Сотрудник первого отдела",
                                               "Сотрудник второго отдела"}
    assert {i["departmentId"] for i in items} == {first_id, second_id}

    # справочник различает тёзок путём от корня
    departments = portal.get("/api/directories").get_json()["departments"]
    paths = {d["id"]: d["path"] for d in departments}
    assert paths[first_id] != paths[second_id]
    assert paths[first_id].endswith("Отдел кадров")

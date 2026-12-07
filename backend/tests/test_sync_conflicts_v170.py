"""Живая синхронизация: разрешение конфликтов (релиз 1.7.0).

Проверяем:

  * «взять из источника» — значение источника записано, запись синхронизирована;
  * «оставить портальное» — значение портала остаётся и на следующем запуске:
    источник его не перезаписывает и конфликт заново не поднимает;
  * новое значение в источнике после решения «оставить портальное» — новый
    конфликт, решение по старому значению его не покрывает;
  * решение «взять из источника» отменяет более раннее «оставить портальное»;
  * повторное разрешение, чужое действие и неизвестное решение отклоняются;
  * маршрут разрешения конфликта отдаёт 200/400/403/404.

Сеть не используется: строки источника собираются вручную.
"""

import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.extensions import db  # noqa: E402
from app.models import Duty, SyncChange  # noqa: E402
from app.sync import journal  # noqa: E402
from app.sync.appliers import duties  # noqa: E402
from app.sync.conflicts import (is_portal_edited, pending_conflict,  # noqa: E402
                                portal_kept_values)
from app.sync.sources import source_by_name  # noqa: E402
from app.sync.types import (ACTION_CONFLICT, ACTION_UPDATED,  # noqa: E402
                            RESOLUTION_PORTAL, RESOLUTION_SOURCE, TRIGGER_MANUAL)
from app.sync.xml import rows_from_xml  # noqa: E402
from conftest import login, make_user  # noqa: E402

DUTIES = source_by_name("duties")

F_DEPT = "ows__x041e__x0422__x0414__x0415__x04"
F_RESP = "ows__x041e__x0442__x0432__x0435__x04"
F_STATUS = "ows__x0421__x0442__x0430__x0442__x04"
F_VERSION = "ows__x0412__x0435__x0440__x0441__x04"
F_DESC = "ows__x041e__x043f__x0438__x0441__x04"


def _rows(title="Новое название", source_id="11") -> list[dict]:
    """Строки источника: одна обязанность с заданным названием."""
    raw = (f"<z:row ows_ID='{source_id}' ows_LinkTitle='{title}' "
           f"{F_DEPT}='13;#Служба персонала' "
           f"{F_RESP}='110;#Специалист по кадрам' "
           f"{F_STATUS}='НЕ ДЕЙСТВУЕТ | НА УТВЕРЖДЕНИИ' {F_VERSION}='G2' "
           f"{F_DESC}='Разработка и внедрение кадровых процедур' />")
    return rows_from_xml(f'<?xml version="1.0"?><root>{raw}</root>')


def _make_conflict(app, *, portal_title="Правка в портале",
                   source_title="Новое название") -> tuple[int, int]:
    """Запись портала, правка в портале и конфликт в журнале.

    Возвращает идентификаторы записи портала и строки журнала: сами объекты
    после выхода из контекста приложения к сессии не привязаны.
    """
    with app.app_context():
        duties.apply(DUTIES, _rows(title="Исходное название"))
        db.session.commit()
        duty = Duty.query.filter_by(source_id="11").one()
        duty.title = portal_title
        # правка человека позже последней синхронизации
        duty.updated_at = dt.datetime.utcnow() + dt.timedelta(minutes=5)
        db.session.commit()

        result = duties.apply(DUTIES, _rows(title=source_title))
        assert result.conflicts == 1, "конфликт должен быть поднят"
        run = journal.create_run("duties", trigger=TRIGGER_MANUAL)
        journal.add_changes(run, result.changes)
        db.session.commit()
        change = SyncChange.query.filter_by(action=ACTION_CONFLICT).one()
        return duty.id, change.id


def test_взять_из_источника_записывает_значение(app):
    """Решение «взять из источника» — значение источника в записи портала."""
    duty_id, change_id = _make_conflict(app)

    with app.app_context():
        change = db.session.get(SyncChange, change_id)
        journal.resolve_conflict(change, RESOLUTION_SOURCE, "admin")

        duty = db.session.get(Duty, duty_id)
        assert duty.title == "Новое название"
        assert not is_portal_edited(duty), "запись синхронизирована"
        assert change.resolution == RESOLUTION_SOURCE
        assert change.resolved_by == "admin"
        assert change.resolved_at is not None

        # следующий запуск расхождения не видит
        result = duties.apply(DUTIES, _rows(title="Новое название"))
        db.session.commit()
        assert result.conflicts == 0
        assert result.unchanged == 1


def test_оставить_портальное_переживает_следующий_запуск(app):
    """Решение «оставить портальное» не теряется на следующем запуске."""
    duty_id, change_id = _make_conflict(app)

    with app.app_context():
        journal.resolve_conflict(db.session.get(SyncChange, change_id),
                                 RESOLUTION_PORTAL, "admin")

        duty = db.session.get(Duty, duty_id)
        assert duty.title == "Правка в портале"
        # отметку синхронизации не сбрасываем: запись остаётся правленной
        assert is_portal_edited(duty)

        # источник предлагает то же значение — конфликт не поднимается заново
        result = duties.apply(DUTIES, _rows(title="Новое название"))
        db.session.commit()

        assert result.conflicts == 0
        assert result.updated == 0
        assert result.unchanged == 1
        assert db.session.get(Duty, duty_id).title == "Правка в портале", (
            "портальное значение не перезаписано")
        # и новой записи о конфликте в журнале не появилось
        assert SyncChange.query.filter_by(action=ACTION_CONFLICT).count() == 1


def test_новое_значение_источника_поднимает_конфликт_заново(app):
    """Решение по старому значению не покрывает новое значение источника."""
    duty_id, change_id = _make_conflict(app)

    with app.app_context():
        journal.resolve_conflict(db.session.get(SyncChange, change_id),
                                 RESOLUTION_PORTAL, "admin")

        result = duties.apply(DUTIES, _rows(title="Другое название"))
        db.session.commit()

        assert result.conflicts == 1
        assert result.changes[0].fields == {
            "title": ["Правка в портале", "Другое название"]}
        assert db.session.get(Duty, duty_id).title == "Правка в портале"


def test_решение_взять_из_источника_отменяет_портальное(app):
    """Позднее решение «взять из источника» отменяет «оставить портальное»."""
    duty_id, change_id = _make_conflict(app)

    with app.app_context():
        journal.resolve_conflict(db.session.get(SyncChange, change_id),
                                 RESOLUTION_PORTAL, "admin")
        # источник предлагает новое значение — новый конфликт
        result = duties.apply(DUTIES, _rows(title="Другое название"))
        run = journal.create_run("duties", trigger=TRIGGER_MANUAL)
        journal.add_changes(run, result.changes)
        db.session.commit()
        second = (SyncChange.query.filter_by(action=ACTION_CONFLICT)
                  .order_by(SyncChange.id.desc()).first())

        journal.resolve_conflict(second, RESOLUTION_SOURCE, "admin")
        assert db.session.get(Duty, duty_id).title == "Другое название"
        assert portal_kept_values("duty", duty_id) == {}

        # и теперь источник снова может обновлять запись
        result = duties.apply(DUTIES, _rows(title="Третье название"))
        db.session.commit()
        assert result.updated == 1
        assert result.changes[0].action == ACTION_UPDATED


def test_повторное_разрешение_отклоняется(app):
    """Разрешить тот же конфликт второй раз нельзя."""
    _, change_id = _make_conflict(app)

    with app.app_context():
        change = db.session.get(SyncChange, change_id)
        journal.resolve_conflict(change, RESOLUTION_PORTAL, "admin")
        with pytest.raises(ValueError, match="уже разрешён"):
            journal.resolve_conflict(change, RESOLUTION_SOURCE, "admin")


def test_неизвестное_решение_и_чужое_действие_отклоняются(app):
    """Неизвестное решение и запись не-конфликт отклоняются."""
    duty_id, change_id = _make_conflict(app)

    with app.app_context():
        change = db.session.get(SyncChange, change_id)
        with pytest.raises(ValueError, match="Неизвестное решение"):
            journal.resolve_conflict(change, "как-нибудь", "admin")

        not_conflict = SyncChange(run_id=change.run_id, source="duties",
                                  entity="duty", entity_id=duty_id,
                                  action=ACTION_UPDATED)
        db.session.add(not_conflict)
        db.session.commit()
        with pytest.raises(ValueError, match="не конфликт"):
            journal.resolve_conflict(not_conflict, RESOLUTION_SOURCE, "admin")


def test_запись_портала_не_найдена(app):
    """Конфликт без существующей записи портала — понятная ошибка."""
    _, change_id = _make_conflict(app)

    with app.app_context():
        change = db.session.get(SyncChange, change_id)
        change.entity_id = 999999
        db.session.commit()
        with pytest.raises(LookupError, match="не найдена"):
            journal.resolve_conflict(change, RESOLUTION_SOURCE, "admin")


def test_pending_conflict_убирает_решённые_поля(app):
    """Из расхождения убираются только поля, по которым решение ещё в силе."""
    duty_id, change_id = _make_conflict(app)

    with app.app_context():
        journal.resolve_conflict(db.session.get(SyncChange, change_id),
                                 RESOLUTION_PORTAL, "admin")

        # то же значение источника — поле убрано
        assert pending_conflict("duty", duty_id,
                                {"title": ["Правка в портале",
                                           "Новое название"]}) == {}
        # новое значение источника — поле остаётся
        assert pending_conflict("duty", duty_id,
                                {"title": ["Правка в портале",
                                           "Другое название"]}) == {
            "title": ["Правка в портале", "Другое название"]}
        # чужое поле решение не покрывает
        assert pending_conflict("duty", duty_id,
                                {"version": ["G1", "G2"]}) == {
            "version": ["G1", "G2"]}
        # у другой записи решения нет
        assert portal_kept_values("duty", duty_id + 1000) == {}


def test_маршрут_разрешения_конфликта(app, client):
    """Маршрут: 200 при решении, 400 при повторе, 404 и 403."""
    _, change_id = _make_conflict(app)

    login(client)
    resolved = client.post(f"/api/sync/conflicts/{change_id}/resolve",
                           json={"choice": "portal"})
    assert resolved.status_code == 200
    assert resolved.get_json()["resolution"] == "portal"

    again = client.post(f"/api/sync/conflicts/{change_id}/resolve",
                        json={"choice": "source"})
    assert again.status_code == 400

    missing = client.post("/api/sync/conflicts/99999999/resolve",
                          json={"choice": "source"})
    assert missing.status_code == 404

    # без полномочия «Интеграции» маршрут закрыт
    with app.app_context():
        make_user("sync-guest", role="user", capabilities=[])
    guest = app.test_client()
    login(guest, "sync-guest", "user123")
    denied = guest.post(f"/api/sync/conflicts/{change_id}/resolve",
                        json={"choice": "source"})
    assert denied.status_code == 403

"""Повторяющиеся события календаря (релиз 1.6.0).

Проверяем:
  * чистую функцию разворачивания повторов (daily/weekly/monthly, граница
    recurrence_until, пропуск месяцев без 31-го, многодневное событие,
    ограничение диапазоном, защита от перебора);
  * API: создание события с повтором и появление нескольких вхождений в ответе
    месяца, выход вхождения за recurrence_until, 400 на неизвестную
    повторяемость и на recurrence_until раньше начала, удаление всей серии,
    внешние события без повторов.
"""

import datetime as dt

from app.calendar.recurrence import (
    MAX_OCCURRENCES,
    RECURRENCE_DAILY,
    RECURRENCE_MONTHLY,
    RECURRENCE_NONE,
    RECURRENCE_WEEKLY,
    event_duration,
    expand_occurrences,
    normalize_recurrence,
    parse_recurrence,
)
from app.extensions import db
from app.models import CalendarEvent
from conftest import login


# ── Чистая функция разворачивания ────────────────────────────────────────────

def test_expand_daily():
    """Каждый день: вхождения идут подряд с первого числа."""
    occurrences = expand_occurrences(
        dt.date(2026, 3, 10), None, RECURRENCE_DAILY, None,
        dt.date(2026, 3, 10), dt.date(2026, 3, 13),
    )
    assert occurrences == [dt.date(2026, 3, 10), dt.date(2026, 3, 11),
                           dt.date(2026, 3, 12), dt.date(2026, 3, 13)]


def test_expand_weekly():
    """Каждую неделю: шаг 7 дней от первого числа."""
    occurrences = expand_occurrences(
        dt.date(2026, 3, 2), None, RECURRENCE_WEEKLY, None,
        dt.date(2026, 3, 1), dt.date(2026, 3, 30),
    )
    assert occurrences == [dt.date(2026, 3, 2), dt.date(2026, 3, 9),
                           dt.date(2026, 3, 16), dt.date(2026, 3, 23),
                           dt.date(2026, 3, 30)]


def test_expand_monthly_skips_months_without_day():
    """Ежемесячно: месяцы, где нет 31-го, пропускаются."""
    occurrences = expand_occurrences(
        dt.date(2026, 1, 31), None, RECURRENCE_MONTHLY, None,
        dt.date(2026, 1, 1), dt.date(2026, 12, 31),
    )
    assert occurrences == [dt.date(2026, 1, 31), dt.date(2026, 3, 31),
                           dt.date(2026, 5, 31), dt.date(2026, 7, 31),
                           dt.date(2026, 8, 31), dt.date(2026, 10, 31),
                           dt.date(2026, 12, 31)]


def test_recurrence_until_is_inclusive():
    """Граница повтора включается в последнее вхождение."""
    occurrences = expand_occurrences(
        dt.date(2026, 3, 2), None, RECURRENCE_WEEKLY, dt.date(2026, 3, 16),
        dt.date(2026, 3, 1), dt.date(2026, 3, 31),
    )
    assert occurrences == [dt.date(2026, 3, 2), dt.date(2026, 3, 9),
                           dt.date(2026, 3, 16)]


def test_without_until_limited_by_range_only():
    """Без recurrence_until повторы ограничены только запрошенным диапазоном."""
    occurrences = expand_occurrences(
        dt.date(2026, 1, 1), None, RECURRENCE_DAILY, None,
        dt.date(2026, 1, 1), dt.date(2026, 1, 5),
    )
    assert occurrences == [dt.date(2026, 1, 1), dt.date(2026, 1, 2),
                           dt.date(2026, 1, 3), dt.date(2026, 1, 4),
                           dt.date(2026, 1, 5)]


def test_range_limits_occurrences():
    """Вхождения за пределами диапазона не выдаются."""
    occurrences = expand_occurrences(
        dt.date(2026, 1, 1), None, RECURRENCE_DAILY, None,
        dt.date(2026, 1, 3), dt.date(2026, 1, 5),
    )
    assert occurrences == [dt.date(2026, 1, 3), dt.date(2026, 1, 4),
                           dt.date(2026, 1, 5)]


def test_multi_day_event_keeps_duration():
    """Длительность многодневного события сохраняется у каждого вхождения."""
    starts, ends = dt.date(2026, 2, 27), dt.date(2026, 3, 2)
    assert event_duration(ends, starts) == 3
    occurrences = expand_occurrences(
        starts, ends, RECURRENCE_WEEKLY, None,
        dt.date(2026, 3, 1), dt.date(2026, 3, 31),
    )
    # вхождение началось до диапазона, но длительность его пересекает — входит
    assert occurrences[0] == dt.date(2026, 2, 27)
    assert occurrences == [dt.date(2026, 2, 27), dt.date(2026, 3, 6),
                           dt.date(2026, 3, 13), dt.date(2026, 3, 20),
                           dt.date(2026, 3, 27)]
    # окончание каждого вхождения — начало плюс длительность
    assert occurrences[-1] + dt.timedelta(days=3) == dt.date(2026, 3, 30)


def test_none_gives_single_occurrence():
    """Без повтора — одно вхождение."""
    occurrences = expand_occurrences(
        dt.date(2026, 3, 10), None, RECURRENCE_NONE, None,
        dt.date(2026, 3, 1), dt.date(2026, 3, 31),
    )
    assert occurrences == [dt.date(2026, 3, 10)]


def test_empty_or_unknown_rule_gives_single_occurrence():
    """Пустое и неизвестное значение правила — одно вхождение."""
    for rule in ("", None, "fortnightly"):
        occurrences = expand_occurrences(
            dt.date(2026, 3, 10), None, rule, None,
            dt.date(2026, 3, 1), dt.date(2026, 3, 31),
        )
        assert occurrences == [dt.date(2026, 3, 10)]
    assert normalize_recurrence("fortnightly") == RECURRENCE_NONE


def test_expand_protects_from_long_range():
    """Защита от перебора: не больше 1000 вхождений на запрос."""
    occurrences = expand_occurrences(
        dt.date(2000, 1, 1), None, RECURRENCE_DAILY, None,
        dt.date(2000, 1, 1), dt.date(2030, 1, 1),
    )
    assert len(occurrences) == MAX_OCCURRENCES


def test_parse_recurrence():
    """Разбор правила повтора: пустое — «none», неизвестное — ошибка."""
    assert parse_recurrence(None) == (RECURRENCE_NONE, None)
    assert parse_recurrence("") == (RECURRENCE_NONE, None)
    assert parse_recurrence("weekly") == (RECURRENCE_WEEKLY, None)
    rule, error = parse_recurrence("fortnightly")
    assert rule is None
    assert "Неизвестный вид повторения" in error


# ── API ───────────────────────────────────────────────────────────────────────

def _create(client, **payload):
    body = {"title": "Планёрка", "startsOn": "2026-03-02"}
    body.update(payload)
    res = client.post("/api/calendar", json=body)
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def _month_events(client, month="2026-03", event_id=None):
    res = client.get(f"/api/calendar?month={month}")
    assert res.status_code == 200
    events = res.get_json()["events"]
    if event_id is not None:
        events = [e for e in events if e["id"] == event_id]
    return events


def test_create_recurring_event_returns_occurrences(client):
    """Событие с повтором разворачивается во вхождения месяца."""
    login(client)
    event = _create(client, recurrence="weekly", recurrenceUntil="2026-03-23")
    assert event["recurrence"] == "weekly"
    assert event["recurrenceUntil"] == "2026-03-23"

    occurrences = _month_events(client, event_id=event["id"])
    assert [o["startsOn"] for o in occurrences] == [
        "2026-03-02", "2026-03-09", "2026-03-16", "2026-03-23"]
    assert occurrences[0]["isOccurrence"] is False
    assert occurrences[1]["isOccurrence"] is True
    assert occurrences[1]["occurrenceDate"] == "2026-03-09"
    assert occurrences[1]["recurrence"] == "weekly"
    assert occurrences[1]["recurrenceUntil"] == "2026-03-23"
    # все вхождения — одна серия с одним id
    assert {o["id"] for o in occurrences} == {event["id"]}


def test_occurrence_does_not_go_beyond_recurrence_until(client):
    """Вхождение не выходит за пределы даты окончания повтора."""
    login(client)
    event = _create(client, recurrence="daily", recurrenceUntil="2026-03-05")
    occurrences = _month_events(client, event_id=event["id"])
    assert [o["startsOn"] for o in occurrences] == [
        "2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"]
    assert all(o["startsOn"] <= "2026-03-05" for o in occurrences)


def test_multi_day_occurrence_keeps_duration(client):
    """У многодневного вхождения длительность сохраняется."""
    login(client)
    event = _create(client, startsOn="2026-03-02", endsOn="2026-03-04",
                    recurrence="weekly")
    occurrences = _month_events(client, event_id=event["id"])
    assert occurrences[0]["startsOn"] == "2026-03-02"
    assert occurrences[0]["endsOn"] == "2026-03-04"
    assert occurrences[1]["startsOn"] == "2026-03-09"
    assert occurrences[1]["endsOn"] == "2026-03-11"


def test_unknown_recurrence_rejected(client):
    """Неизвестный вид повторения — 400 с понятным сообщением."""
    login(client)
    res = client.post("/api/calendar", json={
        "title": "Событие", "startsOn": "2026-03-02", "recurrence": "fortnightly",
    })
    assert res.status_code == 400
    body = res.get_json()
    assert body["error"] == "invalid_request"
    assert "Неизвестный вид повторения" in body["message"]


def test_recurrence_until_before_start_rejected(client):
    """recurrenceUntil раньше начала события — 400."""
    login(client)
    res = client.post("/api/calendar", json={
        "title": "Событие", "startsOn": "2026-03-10", "recurrence": "weekly",
        "recurrenceUntil": "2026-03-01",
    })
    assert res.status_code == 400
    assert "раньше даты начала" in res.get_json()["message"]


def test_patch_sets_recurrence(client):
    """Правка события принимает повторяемость."""
    login(client)
    event = _create(client)
    res = client.patch(f"/api/calendar/{event['id']}", json={
        "recurrence": "daily", "recurrenceUntil": "2026-03-04",
    })
    assert res.status_code == 200
    body = res.get_json()
    assert body["recurrence"] == "daily"
    assert body["recurrenceUntil"] == "2026-03-04"

    occurrences = _month_events(client, event_id=event["id"])
    assert [o["startsOn"] for o in occurrences] == [
        "2026-03-02", "2026-03-03", "2026-03-04"]


def test_patch_rejects_unknown_recurrence(client):
    """Неизвестный вид повторения при правке — 400."""
    login(client)
    event = _create(client)
    res = client.patch(f"/api/calendar/{event['id']}", json={"recurrence": "yearly"})
    assert res.status_code == 400
    assert "Неизвестный вид повторения" in res.get_json()["message"]


def test_patch_rejects_recurrence_until_before_start(client):
    """recurrenceUntil раньше начала события при правке — 400."""
    login(client)
    event = _create(client, startsOn="2026-03-10", recurrence="weekly")
    res = client.patch(f"/api/calendar/{event['id']}",
                       json={"recurrenceUntil": "2026-03-01"})
    assert res.status_code == 400
    assert "раньше даты начала" in res.get_json()["message"]


def test_patch_rejects_start_after_recurrence_until(client):
    """Сдвиг начала за пределы даты окончания повтора — 400."""
    login(client)
    event = _create(client, startsOn="2026-03-02", recurrence="weekly",
                    recurrenceUntil="2026-03-16")
    res = client.patch(f"/api/calendar/{event['id']}", json={"startsOn": "2026-03-20"})
    assert res.status_code == 400
    assert "раньше даты начала" in res.get_json()["message"]


def test_patch_clears_until_when_repetition_disabled(client):
    """Отключение повтора убирает дату окончания и лишние вхождения."""
    login(client)
    event = _create(client, recurrence="weekly", recurrenceUntil="2026-03-23")
    res = client.patch(f"/api/calendar/{event['id']}", json={"recurrence": "none"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["recurrence"] == RECURRENCE_NONE
    assert body["recurrenceUntil"] is None
    assert len(_month_events(client, event_id=event["id"])) == 1


def test_delete_removes_whole_series(client):
    """Удаление убирает всю серию: в базе одна запись."""
    login(client)
    event = _create(client, recurrence="weekly")
    occurrences = _month_events(client, event_id=event["id"])
    assert len(occurrences) == 5

    res = client.delete(f"/api/calendar/{event['id']}")
    assert res.status_code == 204
    assert _month_events(client, event_id=event["id"]) == []


def test_plain_event_stays_single_occurrence(client):
    """Обычное событие остаётся одним вхождением."""
    login(client)
    event = _create(client)
    occurrences = _month_events(client, event_id=event["id"])
    assert len(occurrences) == 1
    assert occurrences[0]["isOccurrence"] is False
    assert occurrences[0]["occurrenceDate"] == "2026-03-02"
    assert occurrences[0]["recurrence"] == RECURRENCE_NONE
    assert occurrences[0]["recurrenceUntil"] is None


def test_month_covers_visible_grid(client):
    """Ответ месяца покрывает видимую сетку: понедельник первой недели — всю последнюю."""
    login(client)
    # декабрь 2026: 1-е число — вторник, последний день — четверг
    edge = _create(client, title="Край сетки", startsOn="2026-11-30")
    inside = _create(client, title="Вне сетки", startsOn="2026-10-30")
    events = _month_events(client, month="2026-12")
    ids = {e["id"] for e in events}
    assert edge["id"] in ids
    assert inside["id"] not in ids


def test_range_from_to_returns_occurrences_in_range(client):
    """Параметры from/to ограничивают выдачу диапазоном."""
    login(client)
    event = _create(client, recurrence="daily")
    res = client.get("/api/calendar?from=2026-03-03&to=2026-03-05")
    assert res.status_code == 200
    occurrences = [e for e in res.get_json()["events"] if e["id"] == event["id"]]
    assert [o["startsOn"] for o in occurrences] == [
        "2026-03-03", "2026-03-04", "2026-03-05"]


def test_external_event_has_no_repeats(client, app):
    """Внешнее событие (отпуск) повторов не имеет и повторяемость не принимает."""
    login(client)
    with app.app_context():
        row = CalendarEvent(title="🌴 Отпуск: Иванов И. И.",
                            starts_on=dt.date(2026, 3, 10),
                            ends_on=dt.date(2026, 3, 15),
                            kind="vacation", external_id="vp-160")
        db.session.add(row)
        db.session.commit()
        event_id = row.id

    events = [e for e in _month_events(client) if e["id"] == event_id]
    assert len(events) == 1
    assert events[0]["external"] is True
    assert events[0]["recurrence"] == RECURRENCE_NONE
    assert events[0]["isOccurrence"] is False

    res = client.patch(f"/api/calendar/{event_id}", json={"recurrence": "daily"})
    assert res.status_code == 400
    assert "внешнего источника" in res.get_json()["message"]

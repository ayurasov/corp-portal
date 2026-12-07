"""Разворачивание повторяющихся событий календаря (релиз 1.6.0).

Событие хранит только первую дату (``starts_on``) и правило повтора,
поэтому список вхождений получается разворачиванием этого правила на лету.
Модуль чистый: к базе не обращается, поэтому правило повтора можно тестировать
отдельно от API.

Правила повторения:
  * ``none``    — одно вхождение (само событие);
  * ``daily``   — каждый день;
  * ``weekly``  — каждую неделю (каждые 7 дней);
  * ``monthly`` — в тот же день месяца; месяцы, где такого дня нет
                  (например, 31-е), пропускаются.
"""

import datetime as dt

# Правила повторения, которые понимает портал.
RECURRENCE_NONE = "none"
RECURRENCE_DAILY = "daily"
RECURRENCE_WEEKLY = "weekly"
RECURRENCE_MONTHLY = "monthly"
RECURRENCES = (RECURRENCE_NONE, RECURRENCE_DAILY, RECURRENCE_WEEKLY, RECURRENCE_MONTHLY)

# Предохранитель от перебора: не больше 1000 вхождений на один запрос.
MAX_OCCURRENCES = 1000

# Человеческие названия правил — для сообщений об ошибках и интерфейса.
RECURRENCE_TITLES = {
    RECURRENCE_NONE: "без повтора",
    RECURRENCE_DAILY: "каждый день",
    RECURRENCE_WEEKLY: "каждую неделю",
    RECURRENCE_MONTHLY: "каждый месяц",
}


def normalize_recurrence(value) -> str:
    """Правило повтора в нижнем регистре; неизвестное значение — как «без повтора»."""
    rule = str(value or "").strip().lower()
    return rule if rule in RECURRENCES else RECURRENCE_NONE


def parse_recurrence(value):
    """Разбор правила повторения из входных данных API.

    Возвращает пару (правило, ошибка): пустое значение — «без повтора»,
    неизвестное — ``None`` и текст ошибки для пользователя.
    """
    raw = "" if value is None else str(value).strip().lower()
    if not raw:
        return RECURRENCE_NONE, None
    if raw not in RECURRENCES:
        allowed = ", ".join(RECURRENCE_TITLES[r] for r in RECURRENCES)
        return None, f"Неизвестный вид повторения «{value}». Доступные варианты: {allowed}"
    return raw, None


def event_duration(ends_on, starts_on) -> int:
    """Длительность события в днях (0 — событие на один день)."""
    if not ends_on or not starts_on or ends_on < starts_on:
        return 0
    return (ends_on - starts_on).days


def _skipped_periods(starts_on: dt.date, duration: int, range_start: dt.date, step_days: int) -> int:
    """Сколько периодов можно пропустить: их вхождения уже не пересекают диапазон."""
    delta = (range_start - dt.timedelta(days=duration) - starts_on).days
    if delta <= 0:
        return 0
    return (delta + step_days - 1) // step_days


def _month_to_start(starts_on: dt.date, duration: int, range_start: dt.date) -> tuple[int, int]:
    """Первый месяц, в котором вхождение ещё может пересечь начало диапазона."""
    year, month = starts_on.year, starts_on.month
    latest = range_start - dt.timedelta(days=duration)
    if (latest.year, latest.month) > (year, month):
        return latest.year, latest.month
    return year, month


def _occurrence_dates(starts_on: dt.date, duration: int, rule: str,
                      range_start: dt.date, range_end: dt.date):
    """Даты начала вхождений по возрастанию — без учёта границы повтора."""
    if rule == RECURRENCE_DAILY:
        step = dt.timedelta(days=1)
        current = starts_on + dt.timedelta(days=_skipped_periods(starts_on, duration, range_start, 1))
        while current <= range_end:
            yield current
            current = current + step
    elif rule == RECURRENCE_WEEKLY:
        step = dt.timedelta(days=7)
        current = starts_on + dt.timedelta(days=7 * _skipped_periods(starts_on, duration, range_start, 7))
        while current <= range_end:
            yield current
            current = current + step
    elif rule == RECURRENCE_MONTHLY:
        day = starts_on.day
        year, month = _month_to_start(starts_on, duration, range_start)
        while True:
            try:
                current = dt.date(year, month, day)
            except ValueError:
                current = None  # такого дня в месяце нет — месяц пропускается
            if current is not None:
                if current > range_end:
                    return
                yield current
            month += 1
            if month > 12:
                month = 1
                year += 1
    else:
        yield starts_on


def expand_occurrences(starts_on, ends_on, recurrence, recurrence_until,
                       range_start, range_end) -> list[dt.date]:
    """Развернуть событие в список дат начала вхождений.

    Возвращает отсортированный список дат начала вхождений — только те
    вхождения, которые пересекаются с диапазоном ``[range_start, range_end]``.
    Длительность многодневного события (``ends_on - starts_on``) сохраняется у
    каждого вхождения, поэтому список содержит только начала, а окончание
    вхождения вычисляется как начало плюс длительность.

    Ограничения: ``recurrence_until`` (включительно) и запрошенный диапазон.
    Если ``recurrence_until`` не задана, повторы ограничены только диапазоном.
    Не больше ``MAX_OCCURRENCES`` вхождений на вызов.
    """
    if not starts_on or not range_start or not range_end or range_end < range_start:
        return []
    rule = normalize_recurrence(recurrence)
    duration = event_duration(ends_on, starts_on)
    occurrences: list[dt.date] = []
    for current in _occurrence_dates(starts_on, duration, rule, range_start, range_end):
        if recurrence_until is not None and current > recurrence_until:
            break  # дошли до границы повтора — дальше повторов нет
        occurrence_end = current + dt.timedelta(days=duration)
        if occurrence_end >= range_start and current <= range_end:
            occurrences.append(current)
            if len(occurrences) >= MAX_OCCURRENCES:
                break
    return occurrences

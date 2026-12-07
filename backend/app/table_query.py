"""Серверная сортировка и постраничная выдача реестров.

Сортировка выполняется в базе — так она охватывает весь набор данных,
а не только загруженную страницу. Пустые значения всегда в конце
(NULLS LAST), независимо от направления.

Параметры запроса (единые для всех реестров):
  sort     — ключ сортировки (из белого списка полей эндпоинта);
  dir      — asc | desc;
  page     — номер страницы, с 1;
  perPage  — размер страницы.

Ответ содержит:
  {"items": [...], "total": N, "page": P, "perPage": S, "pages": K}
"""

from sqlalchemy import func, or_

DEFAULT_PER_PAGE = 50
MAX_PER_PAGE = 500
PER_PAGE_OPTIONS = (25, 50, 100, 200, 500)


def natural_number_key(column):
    """Ключ натуральной сортировки числовых значений: по длине, затем по значению.

    Номера документов и писем — числа без ведущих нулей, поэтому порядок
    «1, 2, …, 9, 10, …, 99, 100» и есть натуральный. Обычная сортировка
    строки дала бы «1, 10, 100, 101, 11, 2».
    """
    trimmed = func.trim(column)
    return (func.length(trimmed), trimmed)


class TableQueryError(ValueError):
    """Некорректные параметры сортировки или постраничной выдачи."""


def parse_per_page(raw, *, default=DEFAULT_PER_PAGE, maximum=MAX_PER_PAGE):
    """Размер страницы: число из запроса либо значение по умолчанию."""
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise TableQueryError("Размер страницы должен быть числом") from exc
    if value < 1:
        raise TableQueryError("Размер страницы должен быть не меньше 1")
    return min(value, maximum)


def parse_page(raw):
    """Номер страницы: положительное целое, иначе 1."""
    if raw in (None, ""):
        return 1
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise TableQueryError("Номер страницы должен быть числом") from exc
    return max(1, value)


def parse_sort(args, allowed, *, default_key=None, default_dir="asc"):
    """Разбирает sort/dir и строит выражение ORDER BY.

    allowed — словарь {ключ: выражение SQLAlchemy или кортеж выражений}.
    Ключ вне списка игнорируется (берётся default_key), направление —
    asc/desc. Пустые значения всегда в конце (NULLS LAST).
    """
    key = (args.get("sort") or "").strip()
    direction = (args.get("dir") or default_dir).strip().lower()
    if direction not in ("asc", "desc"):
        direction = default_dir if default_dir in ("asc", "desc") else "asc"
    if key not in allowed:
        key = default_key if default_key in allowed else next(iter(allowed), None)
    if key is None:
        return (), None, direction
    columns = allowed[key]
    if not isinstance(columns, (tuple, list)):
        columns = (columns,)
    # пустые значения — в конце при любом направлении
    order = tuple((c.asc() if direction == "asc" else c.desc()).nulls_last()
                  for c in columns)
    return order, key, direction


def search_filter(columns, term):
    """Фильтр «содержит» по набору колонок (ilike)."""
    like = f"%{term}%"
    return or_(*[column.ilike(like) for column in columns])


def apply_page(query, *, page, per_page):
    """Отрезает выборку по странице и считает общее число записей.

    Возвращает (items, meta), где meta = {total, page, perPage, pages}.
    """
    total = query.order_by(None).count()
    items = query.limit(per_page).offset((page - 1) * per_page).all()
    pages = max(1, -(-total // per_page)) if per_page else 1
    meta = {
        "total": total,
        "page": page,
        "perPage": per_page,
        "pages": pages,
    }
    return items, meta


def count_of(query):
    """Общее число записей в выборке (без сортировки)."""
    return query.order_by(None).count()


def distinct_count(query, column):
    """Число различных значений колонки в выборке."""
    return query.with_entities(func.count(func.distinct(column))).scalar() or 0

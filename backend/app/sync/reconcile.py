"""Сверка списков источника с записями портала (релиз 1.7.0).

Сверка ничего не меняет — она только читает: снимает описание списка на
источнике (``GetList``) и сравнивает его с тем, что лежит в портале.

Элемент отчёта по одному источнику::

    {"source": "duties",
     "title": "Реестр функциональных обязанностей",
     "listName": "{EB8E7410-…}",
     "sourceTitle": "Обязанности",       # название списка на источнике
     "sourceCount": 202,                  # всего элементов в списке источника
     "sourceFetched": 182,                # сколько отдаёт выборка синхронизации
     "notInView": 20,                     # есть в списке, но вне выборки
     "portalLinked": 182,                 # записей портала со source_id
     "portalTotal": 182,                  # всего записей портала
     "missing": 0,                        # из выборки не хватает в портале
     "extra": 0}                          # есть в портале, нет в источнике

``sourceCount`` — это ``ItemCount`` списка, то есть **все** его элементы, включая
те, что не попадают в выборку по умолчанию (другое представление, скрытые
записи, вложенные папки библиотеки). Синхронизация читает именно выборку, и
сравнивать с ней портал нужно по ``sourceFetched``: иначе у библиотеки
сотрудников «не хватает» показывало бы сотни элементов, которые портал даже не
может прочитать. Разница ``sourceCount - sourceFetched`` вынесена в ``notInView``
и в отчёте видна отдельно.

``sourceFetched`` берётся из последнего завершённого запуска этого источника —
отдельный запрос к источнику ради одного числа не делается. Пока запусков не
было, ``sourceFetched`` пуст, и ``missing`` считается по ``sourceCount``.

Если по списку не удалось получить ответ, элемент отчёта получает поле
``error`` с текстом ошибки — сбой одного списка не роняет весь отчёт.

У корреспонденции два источника (входящая и исходящая) делят одну модель
портала, поэтому записи считаются по направлению: в отчёте по
``correspondence.incoming`` — только входящие.
"""

from __future__ import annotations

import logging

from app.sync import journal
from app.sync import sources as source_registry
from app.sync.types import STATUS_PARTIAL, STATUS_SUCCESS, SourceSpec
from app.sync.xml import list_meta_from_xml, lists_from_collection

LOGGER = logging.getLogger(__name__)

# Статусы запуска, из которых можно узнать размер выборки источника. У
# сбойного запуска счётчик «прочитано» нулевой — он говорит о недоступности
# источника, а не о списке.
USABLE_STATUSES = (STATUS_SUCCESS, STATUS_PARTIAL)


def _last_fetched(source: str) -> int | None:
    """Сколько строк отдала выборка источника на последнем удачном запуске.

    Отдельный запрос к источнику ради одного числа не делается — число берётся
    из журнала запусков. ``None`` — запусков ещё не было (или журнал
    недоступен): тогда про размер выборки ничего не известно.
    """
    try:
        run = journal.last_run(source, statuses=USABLE_STATUSES)
    except Exception as exc:  # журнал недоступен — отчёт собираем без выборки
        LOGGER.warning("Не удалось прочитать последний запуск «%s»: %s",
                       source, exc)
        return None
    if run is None:
        return None
    return int(run.fetched or 0)


def _portal_counts(entity: str, direction: str | None = None) -> tuple[int, int]:
    """Записей портала со ссылкой на источник и записей портала всего.

    У корреспонденции входящая и исходящая приходят разными списками, но
    модель одна (ключ идемпотентности — пара «направление + источник»), поэтому
    считать нужно только записи своего направления: иначе счётчики смешивают
    два источника, а «missing» уходит в минус.
    """
    model = source_registry.ENTITY_MODELS.get(entity)
    if model is None:
        return 0, 0
    query = model.query
    if direction and getattr(model, "direction", None) is not None:
        query = query.filter(model.direction == direction)
    total = query.count()
    linked = (query.filter(model.source_id.isnot(None), model.source_id != "")
              .count())
    return linked, total


def _collect_one(client, spec: SourceSpec) -> dict:
    """Элемент отчёта по одному источнику."""
    linked, total = _portal_counts(spec.entity, spec.direction)
    fetched = _last_fetched(spec.name)
    item = {
        "source": spec.name,
        "title": spec.title,
        "listName": spec.list_name,
        "sourceTitle": spec.title,
        "sourceCount": 0,
        "sourceFetched": fetched,
        "notInView": 0,
        "portalLinked": linked,
        "portalTotal": total,
        "missing": 0,
        "extra": total - linked,
    }
    try:
        meta = list_meta_from_xml(client.list_meta(spec.list_name))
    except Exception as exc:
        item["error"] = str(exc)
        return item
    item["sourceTitle"] = meta.get("title") or spec.title
    count = int(meta.get("itemCount") or 0)
    item["sourceCount"] = count
    if fetched is None:
        # Запусков ещё не было: про размер выборки ничего не известно, поэтому
        # сравниваем портал со всем списком.
        item["missing"] = count - linked
        return item
    item["notInView"] = max(0, count - fetched)
    item["missing"] = fetched - linked
    return item


def collect(client) -> list[dict]:
    """Сверка по каждому источнику: по одному элементу отчёта."""
    return [_collect_one(client, spec) for spec in source_registry.SOURCES]


def build_report(client) -> dict:
    """Полный отчёт сверки: по спискам и общее число списков на источнике."""
    items = collect(client)
    source_lists = 0
    error = ""
    try:
        source_lists = len(lists_from_collection(client.list_collection()))
    except Exception as exc:
        error = str(exc)
    report = {"lists": items, "sourceLists": source_lists}
    if error:
        report["error"] = error
    return report

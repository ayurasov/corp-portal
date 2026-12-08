"""Исполнитель источника: сотрудники (релиз 1.7.0).

Источник — библиотека DocLib3 «Сотрудники» (116 карточек). Метаданные
карточки лежат в двух местах: отдельные поля списка («Подразделение»,
«Должность», «Добавочный») и свойства карточки в поле MetaInfo
(«Ключ:ТИП|значение»). Разбор перенесён из
``scripts/import_employees_doclib3.py`` — те же ключи, те же правила даты
рождения и ссылок на справочники.

Отличия от импорта:

* ``photo_file``, ``is_active`` и ``manager_id`` синхронизация не трогает:
  фото в портале заведено отдельно, активность — настройка учётной записи,
  а руководитель ставится в портале (связь сотрудник → руководитель
  восстанавливается по нескольким проходам, и в журнале изменений она была
  бы нечитаемой). Если значение руководителя всё же попадает в изменения
  (например, при разрешении конфликта), оно проверяется на цикл: значение,
  замыкающее цепочку подчинения, не применяется, а в журнал пишется пропуск
  с причиной — синхронизация из-за одной строки не падает;
* ``work_mode`` и ``location`` приходят из другого списка источника
  («Режим работы сотрудников»), поэтому здесь не меняются;
* отдел и должность записываются в справочники портала: записи, которых в
  портале нет, создаются — так же, как при импорте; отдел ищется по названию
  без учёта регистра, и если отделов с таким названием несколько (тёзки в
  разных ветках структуры), отдел по названию не выбирается: значение отдела
  не применяется (у сотрудника остаётся прежний отдел), а причина попадает
  в журнал запуска — так же, как при замыкании цепочки подчинения;
* пустые значения источника не затирают то, что ввёл человек в портале:
  поля, которого в строке источника нет, в колонку портала не пишется.
  Явно пустое значение (поле есть, содержимое пустое) очищает колонку и
  попадает в журнал как изменение;
* запись, которую правили в портале после синхронизации, источником не
  перезаписывается — она попадает в журнал как конфликт;
* запись, совпавшая с источником, тоже получает отметку о синхронизации
  (``mark_seen``): иначе ``source_synced_at`` остался бы пустым, и правка
  человека в портале не была бы защищена. ``updated_at`` при этом не
  сдвигается — содержимое не менялось.
"""

from __future__ import annotations

import datetime as dt
import re

from app.extensions import db
from app.models import Department, Employee, Position
from app.org import rules
from app.org.state import bump_structure_version
from app.sync.conflicts import (diff_fields, is_portal_edited, mark_seen,
                                mark_synced, pending_conflict)
from app.sync.types import (ACTION_CONFLICT, ACTION_CREATED, ACTION_ERROR,
                            ACTION_SKIPPED, ACTION_UPDATED, ApplyResult,
                            Change, SourceSpec)
from app.sync.xml import field, lookup
from app.text_utils import normalize_text

ENTITY = "employee"


class RowSkipped(Exception):
    """Строку источника нельзя применить: в ней нет обязательного поля.

    Это не поломка данных, а строка, которая не является карточкой сотрудника
    (например, документ библиотеки без ФИО в ``MetaInfo``). Такая строка
    попадает в журнал как пропущенная, а не как ошибка: иначе каждый запуск
    синхронизации сотрудников был бы «частичным» из-за одной посторонней
    записи в списке.
    """


# Колонки портала, которые приходят из источника. Остальные (source_id,
# source_synced_at, updated_at, photo_file, is_active, manager_id,
# work_mode, location, created_at) синхронизация не трогает.
COLUMNS = ("full_name", "email", "phone", "phone_ext", "telegram",
           "birth_date", "department_id", "position_id")

# Поля источника (список DocLib3): колонка портала → (префикс сырого
# внутреннего имени, расшифрованное имя).
FIELDS = {
    "department": ("_x041f__x043e__x0434__x0440__x0430__x0437__x0434__x0435__x043b__x0435__x043d__x0438__x0435_",
                   "Подразделение"),
    "position": ("_x0414__x043e__x043b__x0436__x043d__x043e__x0441__x0442__x044c_",
                 "Должность"),
    "phone_ext": ("_x0414__x043e__x0431__x0430__x0432__x043e__x0447__x043d__x044b__x0439_",
                  "Добавочный"),
}

# Ключи свойств карточки (MetaInfo).
META = {
    "full_name": "vti_title",
    "email": "Электронная почта",
    "phone": "Контакты",
    "telegram": "Telegram",
    "birth_date": "Дата рождения",
    "department": "Подразделение",
    "phone_ext": "Добавочный",
}

# Ограничения длины колонок портала.
LENGTHS = {"full_name": 160, "email": 160, "phone": 48, "phone_ext": 16,
           "telegram": 64}

# Число с дробной частью из нулей: «223.000000000000» → «223».
_TRAILING_ZEROS = re.compile(r"^(-?\d+)\.0+$")
# Строки свойств карточки разделены переводом строки.
_NEWLINE = re.compile(r"\r\n|\r|\n")


def _read(rec: dict, prefix: str, decoded: str) -> tuple[bool, str]:
    """Значение поля источника и признак, что поле в строке есть.

    Различаются два случая: поля в строке нет (источник ничего не прислал —
    колонку портала не трогаем) и поле есть, но пустое (источник прислал
    пустоту — колонку очищаем).
    """
    names = [key for key in rec
             if key.startswith("ows_")
             and key[4:].lower().startswith(prefix.lower())]
    if names:
        exact = "ows_" + prefix
        name = exact if exact in names else min(names, key=lambda key: (len(key), key))
        return True, field({name: rec.get(name, "")}, name)
    for key in sorted(rec, key=lambda name: (name.startswith("ows_"), len(name), name)):
        if key == "_id" or not key.lower().startswith(decoded.lower()):
            continue
        return True, field({key: rec.get(key, "")}, key)
    return False, ""


def _meta(raw: str) -> dict:
    """Свойства карточки из MetaInfo: «Ключ:ТИП|значение» → {ключ: значение}.

    Имя ключа может прийти с префиксом-ссылкой («748;#Telegram:SW») —
    префикс отбрасывается, иначе значение теряется.
    """
    out: dict = {}
    for part in _NEWLINE.split(raw or ""):
        if "|" not in part:
            continue
        key, value = part.split("|", 1)
        key = key.strip()
        if ";#" in key:
            key = key.split(";#", 1)[1].strip()
        key = key.split(":", 1)[0].strip()
        if key:
            out[key] = value.strip()
    return out


def _integer(value: str) -> str:
    """Числовое значение источника: «223.000000000000» → «223»."""
    text = (value or "").strip()
    match = _TRAILING_ZEROS.match(text)
    return match.group(1) if match else text


def _birth_date(value: str) -> dt.date | None:
    """Дата рождения из свойств карточки: «2004-06-13T00:00:00Z» → дата.

    Неразбираемая дата — ошибка строки, а не тихий пропуск: в журнале будет
    видно, что карточка не применена.
    """
    text = (value or "").strip()
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text[:10])
    except ValueError as exc:
        raise ValueError(f"не удалось разобрать дату рождения «{value}»") from exc


def _lookup_name(value: str) -> str:
    """Название из ссылочного поля источника («187;#Старший инженер»)."""
    _, names = lookup(value or "")
    return normalize_text(names[0]) if names else ""


def _reference_index(model) -> dict:
    """Справочник портала: {название в нижнем регистре: идентификатор}."""
    return {(item.name or "").lower(): item.id for item in model.query.all()}


def _department_index() -> dict:
    """Справочник отделов портала: {название в нижнем регистре: идентификаторы}.

    Одному названию могут соответствовать несколько отделов — тёзки в разных
    ветках структуры. Поэтому в справочнике хранится список идентификаторов,
    а не один: иначе одноимённые отделы схлопывались бы молча.
    """
    index: dict[str, list[int]] = {}
    for item in Department.query.all():
        index.setdefault((item.name or "").lower(), []).append(item.id)
    return index


def _department_id(index: dict, name: str) -> tuple[int | None, str | None]:
    """Отдел портала по названию источника.

    Возвращает пару ``(идентификатор, причина пропуска)``:

    * отдела, которого в портале нет, создаётся — так же, как при импорте:
      иначе отдел сотрудника некуда записать;
    * отделов с таким названием несколько — выбрать один по названию нельзя,
      поэтому значение отдела не применяется (у сотрудника остаётся прежний
      отдел), а причина попадает в журнал запуска синхронизации.
    """
    name = normalize_text(name)
    if not name:
        return None, None
    key = name.lower()
    ids = index.get(key) or []
    if len(ids) == 1:
        return ids[0], None
    if len(ids) > 1:
        return None, ("Отдел не применён: в портале несколько отделов с "
                      f"названием «{name}»")
    record = Department(name=name[:160])
    db.session.add(record)
    db.session.flush()
    index.setdefault(key, []).append(record.id)
    return record.id, None


def _reference_id(model, index: dict, name: str) -> int | None:
    """Идентификатор записи справочника по названию источника.

    Записи справочника, которой в портале нет, создаются — так же, как при
    импорте: иначе отдел и должность сотрудника некуда записать. Название
    сравнивается без учёта регистра: SQLite не приводит кириллицу в нижний
    регистр, поэтому сравниваем в Python.
    """
    name = normalize_text(name)
    if not name:
        return None
    key = name.lower()
    if key in index:
        return index[key]
    record = model(name=name[:160])
    db.session.add(record)
    db.session.flush()
    index[key] = record.id
    return record.id


def _values(rec: dict, refs: dict) -> tuple[dict, str | None]:
    """Значения сотрудника из строки источника — в терминах колонок портала.

    Второе значение — причина, по которой значение поля не применено (отдел
    с неоднозначным названием): поле убирается из значений, а причина
    попадает в журнал запуска синхронизации.
    """
    meta = _meta(rec.get("ows_MetaInfo") or "")
    full_name = normalize_text(meta.get(META["full_name"]) or "")
    if not full_name:
        raise RowSkipped("в карточке нет ФИО — это не карточка сотрудника")
    values: dict = {"full_name": full_name[:LENGTHS["full_name"]]}
    reason: str | None = None

    for column, key in (("email", META["email"]), ("phone", META["phone"]),
                        ("telegram", META["telegram"])):
        if key in meta:
            text = normalize_text(meta[key])
            values[column] = text[:LENGTHS[column]] or None

    if META["birth_date"] in meta:
        values["birth_date"] = _birth_date(meta[META["birth_date"]])

    found, phone_ext = _read(rec, *FIELDS["phone_ext"])
    if not found and META["phone_ext"] in meta:
        found, phone_ext = True, meta[META["phone_ext"]]
    if found:
        text = _integer(phone_ext)
        values["phone_ext"] = text[:LENGTHS["phone_ext"]] or None

    found, department = _read(rec, *FIELDS["department"])
    if not found and META["department"] in meta:
        found, department = True, meta[META["department"]]
    if found:
        name = normalize_text(department)
        if name:
            department_id, reason = _department_id(refs["department"], name)
            if department_id is not None:
                values["department_id"] = department_id

    found, position = _read(rec, *FIELDS["position"])
    if found:
        name = _lookup_name(position)
        # Ссылка на удалённую должность приходит без названия — тогда
        # значение портала не трогаем: неизвестная ссылка не должна
        # затирать то, что в портале настроено руками.
        if name:
            values["position_id"] = _reference_id(
                Position, refs["position"], name)

    return values, reason


def _write(record, values: dict) -> None:
    """Записать значения источника в запись портала."""
    for name, value in values.items():
        setattr(record, name, value)


def _summary(values: dict) -> str:
    """Короткое описание сотрудника для журнала изменений."""
    return f"Сотрудник: {values.get('full_name') or ''}"[:255]


def _guard_manager(values: dict, record) -> tuple[dict, str | None]:
    """Руководитель, замыкающий подчинение, не применяется.

    Возвращает исправленные значения и причину пропуска (или ``None``).
    Значение руководителя в источнике сейчас не приходит, но проверка
    нужна: она защищает и путь разрешения конфликтов, где поле могло бы
    попасть в запись извне.
    """
    if "manager_id" not in values:
        return values, None
    manager_id = values.get("manager_id")
    if manager_id is None or record is None:
        return values, None
    manager_by_employee = {row[0]: row[1] for row in
                           db.session.query(Employee.id, Employee.manager_id).all()}
    if rules.has_reporting_cycle(record.id, manager_id, manager_by_employee):
        safe = dict(values)
        safe.pop("manager_id")
        return safe, ("Руководитель не применён: новое значение замыкает "
                      "цепочку подчинения")
    return values, None


def apply(spec: SourceSpec, rows: list[dict]) -> ApplyResult:
    """Применить строки источника к записям портала.

    Транзакцию не коммитит и в журнал не пишет — это делает воркер.
    """
    result = ApplyResult(fetched=len(rows))
    # Справочники портала на запуск: отдел и должность ищутся по названию, а
    # не в справочнике по каждой карточке. Отделы — списком идентификаторов:
    # одноимённые отделы в разных ветках не схлопываются молча.
    refs = {"department": _department_index(),
            "position": _reference_index(Position)}
    for rec in rows or []:
        source_id = str((rec or {}).get("_id") or "").strip()
        if not source_id:
            result.add(Change(ACTION_SKIPPED, entity=ENTITY,
                              summary="Строка источника без идентификатора"))
            continue
        try:
            values, field_reason = _values(rec, refs)
        except RowSkipped as exc:
            result.add(Change(ACTION_SKIPPED, source_id=source_id, entity=ENTITY,
                              summary=f"Строка источника пропущена: {exc}"))
            continue
        except Exception as exc:
            result.add(Change(ACTION_ERROR, source_id=source_id, entity=ENTITY,
                              summary=f"Не удалось разобрать строку источника: {exc}"))
            continue
        pending: list[Change] = []
        try:
            # Отдельная точка сохранения на строку: ошибка записи не отменяет
            # уже применённые строки этого же запуска.
            with db.session.begin_nested():
                record = Employee.query.filter_by(source_id=source_id).first()
                values, skip_reason = _guard_manager(values, record)
                if skip_reason:
                    pending.append(Change(ACTION_SKIPPED, source_id=source_id,
                                          entity=ENTITY, summary=skip_reason))
                if field_reason:
                    # значение отдела не применено — причина в журнале запуска
                    pending.append(Change(ACTION_SKIPPED, source_id=source_id,
                                          entity=ENTITY, summary=field_reason))
                if record is None:
                    record = Employee(source_id=source_id, **values)
                    db.session.add(record)
                    mark_synced(record)
                    db.session.flush()
                    pending.append(Change(ACTION_CREATED, source_id=source_id,
                                          entity=ENTITY, entity_id=record.id,
                                          summary=_summary(values)))
                    if values.get("department_id"):
                        # структура изменилась — снимок надо пересобрать
                        bump_structure_version()
                else:
                    diff = diff_fields(record, values)
                    if not diff:
                        result.unchanged += 1
                        # содержимое не менялось, но запись видел источник —
                        # отметка нужна, иначе правка в портале не будет
                        # защищена приоритетом портала
                        mark_seen(record)
                    elif is_portal_edited(record):
                        fields = pending_conflict(ENTITY, record.id,
                                                  _journal_fields(diff))
                        if fields:
                            pending.append(Change(ACTION_CONFLICT, source_id=source_id,
                                                  entity=ENTITY, entity_id=record.id,
                                                  summary=_summary(values),
                                                  fields=fields))
                        else:
                            # решение «оставить портальное» уже принято, а
                            # источник предлагает то же значение
                            result.unchanged += 1
                    else:
                        _write(record, values)
                        mark_synced(record)
                        db.session.flush()
                        pending.append(Change(ACTION_UPDATED, source_id=source_id,
                                              entity=ENTITY, entity_id=record.id,
                                              summary=_summary(values),
                                              fields=_journal_fields(diff)))
                        if "department_id" in diff or "manager_id" in diff:
                            # структура изменилась — снимок надо пересобрать
                            bump_structure_version()
            for change in pending:
                result.add(change)
        except Exception as exc:
            result.add(Change(ACTION_ERROR, source_id=source_id, entity=ENTITY,
                              summary=f"Не удалось применить строку источника: {exc}"))
    return result


def _journal_fields(diff: dict) -> dict:
    """Значения изменений — в виде, пригодном для JSON-журнала.

    Даты в журнале хранятся ISO-строкой: JSON не умеет ``date``.
    """
    out: dict = {}
    for name, pair in (diff or {}).items():
        values = []
        for value in pair:
            if isinstance(value, dt.datetime):
                values.append(value.isoformat())
            elif isinstance(value, dt.date):
                values.append(value.isoformat())
            else:
                values.append(value)
        out[name] = values
    return out


def apply_fields(record, fields: dict) -> None:
    """Записать значения источника в запись портала.

    ``fields`` — {поле: [значение в портале, значение в источнике]}: берётся
    значение источника. Принимается и словарь {поле: значение} — так его
    передаёт разрешение конфликта. Даты приходят ISO-строкой (так их хранит
    журнал) и приводятся обратно к типу колонки.

    Смена отдела или руководителя меняет структуру — версия структуры
    растёт, чтобы снимок был пересобран.
    """
    structural = False
    for name, pair in (fields or {}).items():
        if name not in COLUMNS:
            continue
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            value = pair[1]
        else:
            value = pair
        if name == "birth_date" and isinstance(value, str):
            try:
                value = dt.date.fromisoformat(value[:10])
            except ValueError:
                continue
        if name in ("department_id", "manager_id"):
            structural = True
        setattr(record, name, value)
    if structural:
        bump_structure_version()

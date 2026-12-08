"""Массовый перенос сотрудников между окружениями (релиз 1.8.0, порция 5б).

Файл ``podelu.employees`` — карточки сотрудников: ФИО, контакты, должность,
подразделение по пути от корня, руководитель и фото. Такой файл выгружают на
одном стенде и загружают на другом.

Два шага, как у переноса структуры:

1. :func:`plan_transfer` — план **без записи в базу**: какие сотрудники
   появятся, какие поля изменятся и где значения расходятся;
2. :func:`apply_transfer` — тот же план с решениями администратора, применённый
   **одной транзакцией**: при ошибках не меняется ничего.

Правила переноса:

* **сотрудник сопоставляется по email**, а если его в файле нет — по табельному
  номеру; ссылка, указывающая на разных сотрудников, — ошибка плана;
* **учётные записи не создаются**: перенос заполняет карточки сотрудников, а
  доступ выдаётся отдельно в разделе «Пользователи»;
* **подразделения и должности** создаются по пути и названию, если их нет;
* **табельный номер** новому сотруднику записывается из файла — по нему
  сотрудника находит живая синхронизация; у существующего сотрудника он не
  меняется;
* **поле, где в системе пусто**, заполняется из файла без вопроса; **поле, где в
  файле пусто**, не стирается;
* **расхождение** — оба значения непустые и разные: по умолчанию остаётся
  значение системы, администратор может выбрать «из файла» или «своё»;
* **правило живой синхронизации**: у записи, которую правили в портале после
  последней синхронизации, значение из файла не применяется — только «своё».
  Снять защиту можно флагом ``overwrite_portal_edits``;
* **отсутствующие в файле сотрудники не отключаются**;
* цикл подчинения и превышение глубины структуры блокируют применение.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass, field

from app.extensions import db
from app.models import Department, Employee, Position
from app.org import rules
from app.org.state import bump_structure_version
from app.services import audit
from app.sync.conflicts import is_portal_edited
from app.text_utils import normalize_text

# Имя формата и его версия: файл с другой версией не читаем.
FORMAT = "podelu.employees"
FORMAT_VERSION = 1

# Пределы одного файла.
MAX_BYTES = 5_000_000
MAX_RECORDS = 5000
MAX_PHOTO_BYTES = 5 * 1024 * 1024
# Архив с фотографиями: на стенде фото сотрудников занимают сотни килобайт
# каждое, поэтому выгрузка сотни карточек выходит за пределы текстового
# лимита. Предел архива должен быть заведомо больше выгрузки — иначе файл,
# который портал сам отдал, нельзя было бы загрузить обратно.
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024

# Пределы текстовых полей — те же, что в маршрутах карточки сотрудника.
TEXT_LIMITS = {
    "fullName": 160,
    "email": 160,
    "phone": 48,
    "phoneExt": 16,
    "telegram": 64,
    "workMode": 80,
    "location": 120,
}
POSITION_LIMIT = 160

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Значения, которым соответствует «да» и «нет» в булевом поле файла.
_TRUE = {"1", "true", "yes", "y", "on", "да", "д", "активен"}
_FALSE = {"0", "false", "no", "n", "off", "нет", "н", "неактивен"}

# Заголовки CSV: русские и английские синонимы.
CSV_ALIASES = {
    "email": {"email", "почта", "электронная почта", "e-mail"},
    "externalId": {"externalid", "external_id", "табельный номер", "табельный", "ид"},
    "fullName": {"fullname", "full_name", "фио", "сотрудник", "имя"},
    "phone": {"phone", "телефон"},
    "phoneExt": {"phoneext", "phone_ext", "вн. номер", "внутренний номер", "добавочный"},
    "telegram": {"telegram", "телеграм"},
    "birthDate": {"birthdate", "birth_date", "дата рождения"},
    "workMode": {"workmode", "work_mode", "режим работы"},
    "location": {"location", "город", "место работы"},
    "isActive": {"isactive", "is_active", "активен", "статус"},
    "position": {"position", "должность"},
    "department": {"department", "подразделение", "отдел"},
    "manager": {"manager", "руководитель"},
}

# Порядок колонок CSV-выгрузки.
CSV_COLUMNS = tuple(CSV_ALIASES.keys())


class TransferFormatError(ValueError):
    """Файл не подходит по формату — маршрут отвечает 400."""


@dataclass(frozen=True)
class FieldSpec:
    """Поле карточки сотрудника в файле переноса."""

    key: str            # имя в файле
    column: str | None  # колонка модели (у фото её нет)
    label: str
    kind: str           # text | email | date | bool | position | department | manager | photo


FIELDS = (
    FieldSpec("fullName", "full_name", "ФИО", "text"),
    FieldSpec("email", "email", "Email", "email"),
    FieldSpec("phone", "phone", "Телефон", "text"),
    FieldSpec("phoneExt", "phone_ext", "Внутренний номер", "text"),
    FieldSpec("telegram", "telegram", "Telegram", "text"),
    FieldSpec("birthDate", "birth_date", "Дата рождения", "date"),
    FieldSpec("workMode", "work_mode", "Режим работы", "text"),
    FieldSpec("location", "location", "Город", "text"),
    FieldSpec("isActive", "is_active", "Активен", "bool"),
    FieldSpec("position", "position_id", "Должность", "position"),
    FieldSpec("department", "department_id", "Подразделение", "department"),
    FieldSpec("manager", "manager_id", "Руководитель", "manager"),
    FieldSpec("photo", None, "Фото", "photo"),
)
FIELD_BY_KEY = {spec.key: spec for spec in FIELDS}


def _norm(value) -> str:
    """Канонический вид текста для сравнения: без регистра и лишних пробелов."""
    return normalize_text(str(value or "")).lower()


def _text(value) -> str:
    """Текст поля из файла: без лишних пробелов."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "да" if value else "нет"
    return normalize_text(str(value))


def _is_empty(value) -> bool:
    """Пустое значение файла: ``None`` или строка без текста."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _bool(value) -> bool | None:
    """Булево значение файла; ``None`` — пустое или нераспознанное."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return None


def _date(value) -> dt.date | None:
    """Дата из файла; ``None`` — пусто. Неверная дата — ошибка формата."""
    if _is_empty(value):
        return None
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except ValueError as error:
        raise TransferFormatError(f"Дата рождения: «{value}» — нужен формат ГГГГ-ММ-ДД") from error


def _actor_login() -> str:
    """Логин текущего пользователя (для отметки «кто перенёс»)."""
    try:
        return audit.actor_login()
    except Exception:  # noqa: BLE001 — вне запроса логина нет
        return ""


def _sha256(data: bytes) -> str:
    """Отпечаток содержимого файла."""
    return hashlib.sha256(data).hexdigest()


def _photo_extension(data: bytes) -> str | None:
    """Расширение файла по его содержимому; ``None`` — не изображение."""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _split_path(value: str) -> list[str]:
    """Путь подразделения из файла: уровни через «/», «>», «\\» или « / »."""
    parts = re.split(r"\s*(?:/|>|\\)\s*", str(value or ""))
    return [normalize_text(part) for part in parts if part.strip()]


def _display(value) -> str | bool | None:
    """Значение для показа в плане."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, dt.date):
        return value.isoformat()
    text = str(value)
    return text or None


# --- выгрузка ------------------------------------------------------------

def _employee_record(employee: Employee, departments_by_id: dict,
                     photos: dict[int, bytes] | None = None) -> dict:
    """Запись сотрудника в файле переноса."""
    record = {
        "email": (employee.email or "").lower(),
        "externalId": employee.source_id or "",
        "fullName": employee.full_name or "",
        "phone": employee.phone or "",
        "phoneExt": employee.phone_ext or "",
        "telegram": employee.telegram or "",
        "birthDate": employee.birth_date.isoformat() if employee.birth_date else "",
        "workMode": employee.work_mode or "",
        "location": employee.location or "",
        "isActive": bool(employee.is_active),
        "position": employee.position.name if employee.position else "",
        "department": rules.department_path(employee.department_id, departments_by_id)
        if employee.department_id else "",
        "manager": (employee.manager.email or "").lower() if employee.manager else "",
    }
    if photos is not None and employee.id in photos:
        record["photo"] = photos[employee.id][0]
    return record


def export_records(photos: dict[int, tuple[str, bytes]] | None = None) -> list[dict]:
    """Записи всех сотрудников — содержимое файла переноса."""
    departments = Department.query.all()
    by_id = {d.id: d for d in departments}
    query = Employee.query.order_by(Employee.full_name, Employee.id)
    return [_employee_record(employee, by_id, photos) for employee in query.all()]


def export_document(photos: dict[int, tuple[str, bytes]] | None = None) -> dict:
    """Документ ``podelu.employees`` целиком."""
    records = export_records(photos)
    return {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "exportedAt": dt.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "source": {"employees": len(records)},
        "employees": records,
    }


def export_csv(records: list[dict] | None = None) -> str:
    """Те же записи в CSV: разделитель «;», заголовки по-русски."""
    rows = records if records is not None else export_records()
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([
        "Email", "Табельный номер", "ФИО", "Телефон", "Вн. номер", "Telegram",
        "Дата рождения", "Режим работы", "Город", "Активен", "Должность",
        "Подразделение", "Руководитель",
    ])
    for record in rows:
        writer.writerow([
            record.get("email", ""),
            record.get("externalId", ""),
            record.get("fullName", ""),
            record.get("phone", ""),
            record.get("phoneExt", ""),
            record.get("telegram", ""),
            record.get("birthDate", ""),
            record.get("workMode", ""),
            record.get("location", ""),
            "да" if record.get("isActive") else "нет",
            record.get("position", ""),
            record.get("department", ""),
            record.get("manager", ""),
        ])
    return buffer.getvalue()


def export_zip(photos: dict[int, tuple[str, bytes]]) -> bytes:
    """ZIP-архив: ``employees.json`` + папка ``avatars/`` + ``README.txt``.

    ``photos`` — ``{сотрудник: (имя файла в архиве, содержимое)}``.
    """
    document = export_document(photos)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("employees.json", json.dumps(document, ensure_ascii=False, indent=2))
        archive.writestr(
            "README.txt",
            "Файл переноса сотрудников портала «По Делу».\n"
            "employees.json — карточки сотрудников; avatars/ — их фото.\n"
            "Загрузите архив на вкладке «Перенос сотрудников» администрирования.\n")
        for _employee_id, (name, data) in sorted(photos.items()):
            archive.writestr(name, data)
    return buffer.getvalue()


# --- разбор файла --------------------------------------------------------

def _csv_records(text: str) -> list[dict]:
    """Записи из CSV: заголовки по-русски или по-английски, разделитель «;» или «,»."""
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise TransferFormatError("Файл пустой")
    header = [_norm(cell) for cell in rows[0]]
    columns: dict[int, str] = {}
    for index, title in enumerate(header):
        for key, aliases in CSV_ALIASES.items():
            if title in {_norm(alias) for alias in aliases}:
                columns[index] = key
                break
    if "email" not in columns.values() and "externalId" not in columns.values():
        raise TransferFormatError("В файле нет столбца: email или табельный номер сотрудника")
    records = []
    for line, row in enumerate(rows[1:], start=2):
        record: dict = {}
        for index, key in columns.items():
            if index < len(row):
                record[key] = row[index]
        record["line"] = line
        records.append(record)
    return records


def _json_records(payload: dict) -> list[dict]:
    """Записи из документа JSON."""
    if payload.get("format") != FORMAT:
        raise TransferFormatError(f"Ожидается файл формата «{FORMAT}»")
    version = payload.get("version")
    if version != FORMAT_VERSION:
        raise TransferFormatError(
            f"Версия файла {version!r} не поддерживается (ожидается {FORMAT_VERSION})")
    items = payload.get("employees")
    if not isinstance(items, list):
        raise TransferFormatError("В файле нет списка сотрудников")
    records = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise TransferFormatError("Запись сотрудника в файле должна быть объектом")
        record = dict(item)
        record["line"] = index
        records.append(record)
    return records


def _zip_document(data: bytes) -> tuple[list[dict], dict[str, bytes]]:
    """Записи и фото из ZIP-архива."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise TransferFormatError("Архив повреждён или не является ZIP") from error
    with archive:
        names = archive.namelist()
        document_name = next((name for name in names
                              if name.lower().endswith(".json") and "/" not in name), None)
        if document_name is None:
            raise TransferFormatError("В архиве нет файла employees.json")
        try:
            payload = json.loads(archive.read(document_name).decode("utf-8-sig"))
        except ValueError as error:
            raise TransferFormatError("Файл employees.json повреждён") from error
        if not isinstance(payload, dict):
            raise TransferFormatError("Файл employees.json должен быть объектом JSON")
        records = _json_records(payload)
        photos: dict[str, bytes] = {}
        for name in names:
            if name.endswith("/") or name == document_name:
                continue
            if not name.lower().startswith("avatars/"):
                continue
            blob = archive.read(name)
            if len(blob) > MAX_PHOTO_BYTES:
                raise TransferFormatError(f"Фото «{name}» больше 5 МБ")
            if _photo_extension(blob) is None:
                raise TransferFormatError(f"Файл «{name}» не является изображением")
            photos[name] = blob
    return records, photos


def parse_transfer(source) -> dict:
    """Разобрать файл переноса: текст JSON, текст CSV, словарь или ZIP-архив.

    Возвращает ``{"records": [...], "photos": {имя: байты}, "kind": "json|csv|zip"}``.
    """
    photos: dict[str, bytes] = {}
    kind = "json"
    if isinstance(source, dict):
        records = _json_records(source)
    elif isinstance(source, (bytes, bytearray)):
        if len(source) > MAX_ARCHIVE_BYTES:
            raise TransferFormatError("Архив больше 200 МБ")
        records, photos = _zip_document(bytes(source))
        kind = "zip"
    else:
        text = source or ""
        if not isinstance(text, str):
            raise TransferFormatError("Файл переноса должен быть JSON, CSV или ZIP")
        if len(text.encode("utf-8")) > MAX_BYTES:
            raise TransferFormatError("Текст файла больше 5 МБ")
        if not text.strip():
            raise TransferFormatError("Файл пустой")
        if text.lstrip().startswith("{"):
            try:
                payload = json.loads(text)
            except ValueError as error:
                raise TransferFormatError("Файл переноса должен быть JSON") from error
            if not isinstance(payload, dict):
                raise TransferFormatError("Файл переноса должен быть объектом JSON")
            records = _json_records(payload)
        else:
            records = _csv_records(text)
            kind = "csv"

    if not records:
        raise TransferFormatError("В файле нет сотрудников")
    if len(records) > MAX_RECORDS:
        raise TransferFormatError(f"Не больше {MAX_RECORDS} сотрудников в файле")
    return {"records": records, "photos": photos, "kind": kind}


# --- план ----------------------------------------------------------------

@dataclass
class TransferPlan:
    """План переноса сотрудников: записи, новые справочники и ошибки."""

    entries: list = field(default_factory=list)
    departments: list = field(default_factory=list)
    positions: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def can_apply(self) -> bool:
        """Можно ли применить план: ошибок нет."""
        return not self.errors and not any(entry["errors"] for entry in self.entries)

    def as_dict(self) -> dict:
        """План в виде ответа API (внутренние поля записей не показываем)."""
        entries = [{key: value for key, value in entry.items() if not key.startswith("_")}
                   for entry in self.entries]
        actions = [entry["action"] for entry in entries]
        conflicts = sum(1 for entry in entries
                        for item in entry["fields"] if item["conflict"])
        photos = sum(1 for entry in entries
                     for item in entry["fields"]
                     if item["field"] == "photo" and item["choice"] == "incoming")
        return {
            "source": FORMAT,
            "canApply": self.can_apply,
            "summary": {
                "employees": len(entries),
                "create": actions.count("create"),
                "update": actions.count("update"),
                "unchanged": actions.count("unchanged"),
                "conflicts": conflicts,
                "newDepartments": len(self.departments),
                "newPositions": len(self.positions),
                "photos": photos,
                "errors": len(self.errors) + sum(len(entry["errors"]) for entry in entries),
                "warnings": len(self.warnings) + sum(len(entry["warnings"]) for entry in entries),
            },
            "employees": entries,
            "departments": self.departments,
            "positions": self.positions,
            "errors": self.errors,
            "warnings": self.warnings,
        }


class _Planner:
    """Сборка плана переноса: сотрудники, поля, справочники, подчинение."""

    def __init__(self, document: dict, *, max_depth: int,
                 decisions: dict | None = None,
                 overwrite_portal_edits: bool = False,
                 photos_dir: str | None = None):
        self.records = document["records"]
        self.photos = document["photos"]
        self.kind = document["kind"]
        self.max_depth = max_depth
        self.decisions = decisions or {}
        self.overwrite_portal_edits = overwrite_portal_edits
        self.photos_dir = photos_dir
        self.plan = TransferPlan()

        self.employees = Employee.query.all()
        self.employees_by_id = {e.id: e for e in self.employees}
        self.departments = Department.query.all()
        self.departments_by_id = {d.id: d for d in self.departments}
        self.positions = Position.query.all()

        # индексы сотрудников: email → сотрудники, табельный номер → сотрудник
        self.by_email: dict[str, list[Employee]] = {}
        for employee in self.employees:
            if (employee.email or "").strip():
                self.by_email.setdefault(_norm(employee.email), []).append(employee)
        self.by_external: dict[str, Employee] = {}
        for employee in sorted(self.employees, key=lambda item: item.id):
            if (employee.source_id or "").strip():
                self.by_external.setdefault(_norm(employee.source_id), employee)

        # справочники: (родитель, название) → отдел; название → должность
        self.department_index: dict[tuple, int] = {}
        for department in self.departments:
            self.department_index.setdefault(
                (department.parent_id, _norm(department.name)), department.id)
        self.has_roots = any(d.parent_id is None for d in self.departments)
        self.position_index: dict[str, int] = {}
        for position in self.positions:
            self.position_index.setdefault(_norm(position.name), position.id)

        self.new_departments: list[dict] = []
        self.new_positions: list[dict] = []
        self.entries: list[dict] = []
        self.employee_key_by_email: dict[str, int] = {}   # email файла → ключ сотрудника
        self._next_department = -1
        self._next_employee = -1
        self._next_position = -1
        self._department_counters: dict[int | None, int] = {}
        self._photo_hashes: dict[int, str | None] = {}

    # --- справочники ---

    def _department_key(self) -> int:
        self._next_department -= 1
        return self._next_department

    def _employee_key(self) -> int:
        self._next_employee -= 1
        return self._next_employee

    def _position_key(self) -> int:
        self._next_position -= 1
        return self._next_position

    def _resolve_department(self, path_text: str) -> int | None:
        """Путь подразделения → существующий отдел или ключ нового."""
        parts = _split_path(path_text)
        if not parts:
            return None
        parent_key: int | None = None
        built: list[str] = []
        for depth, name in enumerate(parts):
            built.append(name)
            index_key = (parent_key, _norm(name))
            existing = self.department_index.get(index_key)
            if existing is not None:
                parent_key = existing
                continue
            key = self._department_key()
            self._department_counters[parent_key] = self._department_counters.get(parent_key, 0) + 1
            self.new_departments.append({
                "key": key,
                "parent_key": parent_key,
                "name": name,
                "path": rules.PATH_SEPARATOR.join(built),
                "kind": "company" if depth == 0 and not self.has_roots else "department",
                "sort_order": 100 + 10 * self._department_counters[parent_key],
            })
            self.department_index[index_key] = key
            parent_key = key
        return parent_key

    def _resolve_position(self, name: str) -> int | None:
        """Название должности → существующая или ключ новой."""
        key = _norm(name)
        if not key:
            return None
        existing = self.position_index.get(key)
        if existing is not None:
            return existing
        item = {"key": self._position_key(), "name": normalize_text(name)[:POSITION_LIMIT]}
        self.new_positions.append(item)
        self.position_index[key] = item["key"]
        return item["key"]

    def _department_display(self, key: int | None) -> str | None:
        """Путь подразделения по ключу — для показа в плане."""
        if key is None:
            return None
        if key > 0:
            return rules.department_path(key, self.departments_by_id) or None
        for item in self.new_departments:
            if item["key"] == key:
                return item["path"]
        return None

    def _position_display(self, key: int | None) -> str | None:
        """Название должности по ключу — для показа в плане."""
        if key is None:
            return None
        if key > 0:
            for position in self.positions:
                if position.id == key:
                    return position.name
            return None
        for item in self.new_positions:
            if item["key"] == key:
                return item["name"]
        return None

    def _employee_display(self, key: int | None) -> str | None:
        """ФИО сотрудника по ключу — для показа в плане."""
        if key is None:
            return None
        if key > 0:
            employee = self.employees_by_id.get(key)
            return employee.full_name if employee else None
        for entry in self.entries:
            if entry["_employee_key"] == key:
                return entry["fullName"] or None
        return None

    # --- сотрудники ---

    def _match(self, record: dict) -> tuple[Employee | None, list[str]]:
        """Сотрудник по записи файла: email, затем табельный номер."""
        email = _norm(record.get("email"))
        external = _norm(record.get("externalId"))
        if not email and not external:
            return None, ["нет ни email, ни табельного номера"]
        by_email = self.by_email.get(email, []) if email else []
        if len(by_email) > 1:
            return None, ["email встречается у нескольких сотрудников"]
        employee = by_email[0] if by_email else None
        by_external = self.by_external.get(external) if external else None
        if employee is not None and by_external is not None and by_external.id != employee.id:
            return None, ["email и табельный номер указывают на разных сотрудников"]
        if employee is None:
            employee = by_external
        return employee, []

    def _current_photo_hash(self, employee: Employee) -> str | None:
        """Отпечаток текущего фото сотрудника; ``None`` — файла нет."""
        if employee.id in self._photo_hashes:
            return self._photo_hashes[employee.id]
        value = None
        if self.photos_dir and employee.photo_file:
            import os

            path = os.path.join(self.photos_dir, employee.photo_file)
            try:
                with open(path, "rb") as handle:
                    value = _sha256(handle.read())
            except OSError:
                value = None
        self._photo_hashes[employee.id] = value
        return value

    def _entry(self, record: dict, line: int) -> dict:
        """Карточка записи плана."""
        email = _text(record.get("email")).lower()
        entry = {
            "key": email or f"line:{line}",
            "line": line,
            "action": "unchanged",
            "employeeId": None,
            "fullName": _text(record.get("fullName")),
            "email": email,
            "externalId": _text(record.get("externalId")),
            "fields": [],
            "errors": [],
            "warnings": [],
            "_employee": None,
            "_employee_key": None,
            "_is_new": False,
            "_writes": {},
            "_manager_key": None,
            "_photo": None,
        }
        self.entries.append(entry)
        return entry

    def _choices(self, entry: dict, employee: Employee | None, conflict: bool,
                 allow_custom: bool = True) -> list[str]:
        """Доступные решения по полю."""
        if employee is None:
            return ["incoming"]
        if not conflict:
            return ["incoming"]
        choices = ["current", "incoming"]
        if allow_custom:
            choices.append("custom")
        # правило живой синхронизации: правку человека файл не затирает
        if is_portal_edited(employee) and not self.overwrite_portal_edits:
            choices = [choice for choice in choices if choice != "incoming"]
        return choices

    def _decision(self, entry: dict, field_key: str) -> dict:
        """Решение администратора по полю записи."""
        fields = (self.decisions.get(entry["key"]) or {}).get("fields") or {}
        decision = fields.get(field_key) or {}
        return decision if isinstance(decision, dict) else {}

    def _plan_photo(self, entry: dict, record: dict, employee: Employee | None) -> None:
        """Фото: то же самое содержимое расхождением не считается."""
        name = _text(record.get("photo"))
        if not name:
            return
        blob = self.photos.get(name)
        if blob is None:
            entry["warnings"].append(f"Фото «{name}» в архиве нет — пропущено")
            return
        incoming_hash = _sha256(blob)
        current_exists = bool(employee and employee.photo_file)
        current_hash = self._current_photo_hash(employee) if current_exists else None
        if current_exists and current_hash == incoming_hash:
            return
        conflict = current_exists
        choices = self._choices(entry, employee, conflict, allow_custom=False)
        decision = self._decision(entry, "photo")
        choice = decision.get("choice") or ("current" if conflict else "incoming")
        if choice not in choices:
            entry["errors"].append(
                f"Фото: решение «{choice}» недоступно (доступно: {', '.join(choices)})")
            return
        entry["fields"].append({
            "field": "photo",
            "label": "Фото",
            "kind": "photo",
            "current": current_exists,
            "incoming": True,
            "conflict": conflict,
            "choices": choices,
            "choice": choice,
            "value": None,
            "note": self._edited_note(employee) if conflict else None,
        })
        if choice == "incoming":
            entry["_photo"] = (name, blob, incoming_hash)

    def _edited_note(self, employee: Employee | None) -> str | None:
        """Пояснение к полю записи, которую правили в портале."""
        if employee is None or self.overwrite_portal_edits or not is_portal_edited(employee):
            return None
        return ("Запись правили в портале после последней синхронизации — "
                "значение из файла не применяется")

    def _plan_fields(self, entry: dict, record: dict) -> None:
        """Поля записи: что запишется, где расхождение и какое решение принято."""
        employee = entry["_employee"]
        for spec in FIELDS:
            if spec.key == "photo":
                self._plan_photo(entry, record, employee)
                continue
            raw = record.get(spec.key)
            if _is_empty(raw):
                continue

            current_value = None
            current_display = None
            incoming_value = None
            incoming_display = None

            if spec.kind in ("text", "email"):
                incoming_value = _text(raw)
                if not incoming_value:
                    continue
                limit = TEXT_LIMITS[spec.key]
                if len(incoming_value) > limit:
                    entry["errors"].append(f"{spec.label}: длиннее {limit} символов")
                    continue
                if spec.kind == "email":
                    if not EMAIL_RE.match(incoming_value):
                        entry["errors"].append(f"Email: «{incoming_value}» некорректен")
                        continue
                    taken = self.by_email.get(_norm(incoming_value), [])
                    if taken and (employee is None or taken[0].id != employee.id):
                        entry["errors"].append(
                            f"Email «{incoming_value}» уже занят другим сотрудником")
                        continue
                if employee is not None:
                    current_value = getattr(employee, spec.column, None) or None
                current_display = _display(current_value)
                incoming_display = incoming_value
            elif spec.kind == "date":
                try:
                    incoming_value = _date(raw)
                except TransferFormatError as error:
                    entry["errors"].append(str(error))
                    continue
                if incoming_value is None:
                    continue
                if employee is not None:
                    current_value = employee.birth_date
                current_display = _display(current_value)
                incoming_display = _display(incoming_value)
            elif spec.kind == "bool":
                incoming_value = _bool(raw)
                if incoming_value is None:
                    entry["errors"].append(f"{spec.label}: «{raw}» не распознано (да или нет)")
                    continue
                if employee is not None:
                    current_value = bool(employee.is_active)
                current_display = _display(current_value)
                incoming_display = _display(incoming_value)
            elif spec.kind == "position":
                name = _text(raw)
                if not name:
                    continue
                if len(name) > POSITION_LIMIT:
                    entry["errors"].append(f"{spec.label}: длиннее {POSITION_LIMIT} символов")
                    continue
                incoming_value = self._resolve_position(name)
                if employee is not None:
                    current_value = employee.position_id
                current_display = self._position_display(current_value)
                incoming_display = self._position_display(incoming_value)
            elif spec.kind == "department":
                path_text = _text(raw)
                if not path_text:
                    continue
                incoming_value = self._resolve_department(path_text)
                if incoming_value is None:
                    continue
                if employee is not None:
                    current_value = employee.department_id
                current_display = self._department_display(current_value)
                incoming_display = self._department_display(incoming_value)
            else:  # manager — разбирается отдельным проходом
                continue

            conflict = bool(employee is not None and current_value is not None
                            and current_value != incoming_value)
            decision = self._decision(entry, spec.key)
            # Явное решение «своё значение» действует и там, где файл совпадает с
            # системой: иначе поле, которое администратор решил поправить, было бы
            # нечем применить (а занятый email — нечем отклонить).
            explicit_custom = (decision.get("choice") or "") == "custom"
            if employee is not None and current_value == incoming_value \
                    and not explicit_custom:
                continue      # поле совпадает — в плане не показываем

            choices = self._choices(entry, employee, conflict)
            if explicit_custom and "custom" not in choices:
                choices = [*choices, "custom"]
            choice = decision.get("choice") or ("current" if conflict else "incoming")
            custom_value = decision.get("value")
            if choice not in choices:
                entry["errors"].append(
                    f"{spec.label}: решение «{choice}» недоступно "
                    f"(доступно: {', '.join(choices)})")
                continue

            final = None
            if choice == "incoming":
                final = incoming_value
            elif choice == "custom":
                final = self._custom_value(entry, spec, custom_value)
                if final is None:
                    continue

            entry["fields"].append({
                "field": spec.key,
                "label": spec.label,
                "kind": spec.kind,
                "current": current_display,
                "incoming": incoming_display,
                "conflict": conflict,
                "choices": choices,
                "choice": choice,
                "value": custom_value if choice == "custom" else None,
                "note": self._edited_note(employee) if conflict else None,
            })
            if final is not None:
                entry["_writes"][spec.column] = final

    def _custom_value(self, entry: dict, spec: FieldSpec, value):
        """Проверить и привести своё значение поля; ``None`` — ошибка записи."""
        if spec.kind in ("text", "email"):
            text = _text(value)
            limit = TEXT_LIMITS[spec.key]
            if not text:
                entry["errors"].append(f"{spec.label}: своё значение пустое")
                return None
            if len(text) > limit:
                entry["errors"].append(f"{spec.label}: длиннее {limit} символов")
                return None
            if spec.kind == "email":
                if not EMAIL_RE.match(text):
                    entry["errors"].append(f"Email: «{text}» некорректен")
                    return None
                taken = self.by_email.get(_norm(text), [])
                if taken and (entry["_employee"] is None
                              or taken[0].id != entry["_employee"].id):
                    entry["errors"].append(f"Email «{text}» уже занят другим сотрудником")
                    return None
            return text
        if spec.kind == "date":
            try:
                parsed = _date(value)
            except TransferFormatError as error:
                entry["errors"].append(str(error))
                return None
            if parsed is None:
                entry["errors"].append(f"{spec.label}: своё значение пустое")
                return None
            return parsed
        if spec.kind == "bool":
            parsed = _bool(value)
            if parsed is None:
                entry["errors"].append(f"{spec.label}: своё значение не распознано")
                return None
            return parsed
        if spec.kind == "position":
            name = _text(value)
            if not name:
                entry["errors"].append(f"{spec.label}: своё значение пустое")
                return None
            return self._resolve_position(name)
        if spec.kind == "department":
            path_text = _text(value)
            if not path_text:
                entry["errors"].append(f"{spec.label}: своё значение пустое")
                return None
            return self._resolve_department(path_text)
        entry["errors"].append(f"{spec.label}: своё значение не поддерживается")
        return None

    def _plan_managers(self) -> None:
        """Руководители: ищутся среди записей файла, затем среди сотрудников."""
        for entry, record in zip(self.entries, self.records):
            raw = record.get("manager")
            if _is_empty(raw):
                continue
            email = _norm(raw)
            manager_key = self.employee_key_by_email.get(email)
            if manager_key is None:
                matches = self.by_email.get(email, [])
                if len(matches) > 1:
                    entry["errors"].append(
                        f"Руководитель «{raw}»: email встречается у нескольких сотрудников")
                    continue
                if not matches:
                    entry["warnings"].append(
                        f"Руководитель «{raw}» не найден — назначение пропущено")
                    continue
                manager_key = matches[0].id
            if manager_key == entry["_employee_key"]:
                entry["errors"].append("Сотрудник указан своим руководителем")
                continue

            employee = entry["_employee"]
            current_key = employee.manager_id if employee is not None else None
            conflict = bool(employee is not None and current_key is not None
                            and current_key != manager_key)
            decision = self._decision(entry, "manager")
            explicit_custom = (decision.get("choice") or "") == "custom"
            if employee is not None and current_key == manager_key \
                    and not explicit_custom:
                continue
            choices = self._choices(entry, employee, conflict)
            if explicit_custom and "custom" not in choices:
                choices = [*choices, "custom"]
            choice = decision.get("choice") or ("current" if conflict else "incoming")
            custom_value = decision.get("value")
            if choice not in choices:
                entry["errors"].append(
                    f"Руководитель: решение «{choice}» недоступно "
                    f"(доступно: {', '.join(choices)})")
                continue
            final = manager_key
            if choice == "custom":
                final = self._custom_manager(entry, custom_value)
                if final is None:
                    continue
            entry["fields"].append({
                "field": "manager",
                "label": "Руководитель",
                "kind": "manager",
                "current": self._employee_display(current_key),
                "incoming": self._employee_display(manager_key),
                "conflict": conflict,
                "choices": choices,
                "choice": choice,
                "value": custom_value if choice == "custom" else None,
                "note": self._edited_note(employee) if conflict else None,
            })
            if choice in ("incoming", "custom"):
                entry["_manager_key"] = final

    def _custom_manager(self, entry: dict, value) -> int | None:
        """Свой руководитель: email сотрудника из файла или портала."""
        email = _norm(value)
        if not email:
            entry["errors"].append("Руководитель: своё значение пустое")
            return None
        key = self.employee_key_by_email.get(email)
        if key is None:
            matches = self.by_email.get(email, [])
            if len(matches) != 1:
                entry["errors"].append(f"Руководитель «{value}» не найден")
                return None
            key = matches[0].id
        if key == entry["_employee_key"]:
            entry["errors"].append("Сотрудник указан своим руководителем")
            return None
        return key

    def _detect_cycles(self) -> None:
        """Цикл подчинения в объединённом графе блокирует применение."""
        manager_by: dict[int, int | None] = {e.id: e.manager_id for e in self.employees}
        for entry in self.entries:
            if entry["_manager_key"] is not None:
                manager_by[entry["_employee_key"]] = entry["_manager_key"]
        for entry in self.entries:
            if entry["_manager_key"] is None:
                continue
            seen: set[int] = set()
            current: int | None = entry["_employee_key"]
            while current is not None and current in manager_by:
                if current in seen:
                    entry["errors"].append(
                        f"Цикл подчинения: «{entry['fullName'] or entry['key']}» "
                        "подчиняется самому себе через других")
                    break
                seen.add(current)
                current = manager_by.get(current)

    def _check_depth(self) -> None:
        """Глубина структуры после переноса не должна превышать предел."""
        if not self.new_departments:
            return
        parent_by_id: dict[int, int | None] = {d.id: d.parent_id for d in self.departments}
        for item in self.new_departments:
            parent_by_id[item["key"]] = item["parent_key"]
        depth = rules.tree_max_depth(parent_by_id)
        if depth > self.max_depth:
            self.plan.errors.append(
                f"После переноса глубина структуры {depth} превышает предел {self.max_depth}")

    # --- сборка ---

    def build(self) -> TransferPlan:
        seen_emails: dict[str, int] = {}
        seen_externals: dict[str, int] = {}
        seen_employees: dict[int, int] = {}

        for record in self.records:
            line = int(record.get("line") or 0)
            entry = self._entry(record, line)
            email = _norm(record.get("email"))
            external = _norm(record.get("externalId"))

            employee, match_errors = self._match(record)
            entry["errors"].extend(match_errors)

            if email:
                if email in seen_emails:
                    entry["errors"].append(f"email повторяется (строка {seen_emails[email]})")
                else:
                    seen_emails[email] = line
            if external:
                if external in seen_externals:
                    entry["errors"].append(
                        f"табельный номер повторяется (строка {seen_externals[external]})")
                else:
                    seen_externals[external] = line
            if employee is not None:
                if employee.id in seen_employees:
                    entry["errors"].append(
                        f"сотрудник уже указан в строке {seen_employees[employee.id]}")
                else:
                    seen_employees[employee.id] = line

            if employee is not None:
                entry["_employee"] = employee
                entry["_employee_key"] = employee.id
                entry["employeeId"] = employee.id
            elif not match_errors:
                if not entry["fullName"]:
                    entry["errors"].append("для нового сотрудника нужно ФИО")
                else:
                    entry["_is_new"] = True
                    entry["_employee_key"] = self._employee_key()

            if email and entry["_employee_key"] is not None:
                self.employee_key_by_email.setdefault(email, entry["_employee_key"])

            if entry["errors"]:
                continue
            self._plan_fields(entry, record)

        self._plan_managers()
        self._detect_cycles()
        self._check_depth()

        for entry in self.entries:
            if entry["errors"]:
                entry["action"] = "error"
            elif entry["_is_new"]:
                entry["action"] = "create"
            elif entry["fields"] or entry["_manager_key"] is not None:
                entry["action"] = "update"
            else:
                entry["action"] = "unchanged"

        self.plan.entries = self.entries
        self.plan.departments = self.new_departments
        self.plan.positions = self.new_positions
        return self.plan


def _as_document(source) -> dict:
    """Разобранный документ переноса: готовый или из сырого источника."""
    if isinstance(source, dict) and "records" in source and "photos" in source:
        return source
    return parse_transfer(source)


def plan_transfer(source, *, max_depth: int = rules.DEFAULT_MAX_DEPTH,
                  decisions: dict | None = None,
                  overwrite_portal_edits: bool = False,
                  photos_dir: str | None = None) -> TransferPlan:
    """План переноса без записи в базу."""
    planner = _Planner(_as_document(source), max_depth=max_depth, decisions=decisions,
                       overwrite_portal_edits=overwrite_portal_edits,
                       photos_dir=photos_dir)
    return planner.build()


def apply_transfer(source, *, photos_dir: str | None = None,
                   max_depth: int = rules.DEFAULT_MAX_DEPTH,
                   decisions: dict | None = None,
                   overwrite_portal_edits: bool = False) -> tuple[TransferPlan, bool]:
    """Применить перенос одной транзакцией.

    Возвращает ``(план, применено ли)``. Если в плане есть ошибки, ничего не
    меняется и ``applied`` — ``False``. Фиксацию делает вызывающий код.
    """
    import os
    import uuid

    planner = _Planner(_as_document(source), max_depth=max_depth, decisions=decisions,
                       overwrite_portal_edits=overwrite_portal_edits,
                       photos_dir=photos_dir)
    plan = planner.build()
    if not plan.can_apply:
        return plan, False

    # 1. подразделения: план уже отсортирован «родители раньше детей»
    department_ids: dict[int, int] = {}
    for item in planner.new_departments:
        parent_id = item["parent_key"]
        if parent_id is not None and parent_id < 0:
            parent_id = department_ids.get(parent_id)
        department = Department(name=item["name"], parent_id=parent_id, kind=item["kind"],
                                sort_order=item["sort_order"], description="")
        db.session.add(department)
        db.session.flush()
        department_ids[item["key"]] = department.id

    # 2. должности
    position_ids: dict[int, int] = {}
    for item in planner.new_positions:
        position = Position(name=item["name"])
        db.session.add(position)
        db.session.flush()
        position_ids[item["key"]] = position.id

    # 3. сотрудники: новые создаются, существующим пишутся выбранные поля
    employee_ids: dict[int, int] = {}
    for entry in planner.entries:
        employee = entry["_employee"]
        if employee is None:
            employee = Employee(full_name=entry["fullName"], is_active=True)
            if entry["externalId"]:
                # по табельному номеру сотрудника найдёт живая синхронизация
                employee.source_id = entry["externalId"]
            db.session.add(employee)
            db.session.flush()
            entry["_employee"] = employee
        employee_ids[entry["_employee_key"]] = employee.id
        entry["employeeId"] = employee.id
        for column, value in entry["_writes"].items():
            if column == "department_id" and value is not None and value < 0:
                value = department_ids.get(value)
            elif column == "position_id" and value is not None and value < 0:
                value = position_ids.get(value)
            setattr(employee, column, value)
    db.session.flush()

    # 4. руководители — после того, как все сотрудники получили идентификаторы
    for entry in planner.entries:
        manager_key = entry["_manager_key"]
        if manager_key is None:
            continue
        manager_id = manager_key if manager_key > 0 else employee_ids.get(manager_key)
        if manager_id is not None:
            entry["_employee"].manager_id = manager_id
    db.session.flush()

    # 5. фото: файлы пишутся на диск, в базе остаётся только имя
    if photos_dir:
        os.makedirs(photos_dir, exist_ok=True)
        for entry in planner.entries:
            if not entry["_photo"]:
                continue
            _name, blob, _hash = entry["_photo"]
            employee = entry["_employee"]
            extension = _photo_extension(blob) or ".jpg"
            file_name = f"emp_{employee.id}_{uuid.uuid4().hex[:8]}{extension}"
            with open(os.path.join(photos_dir, file_name), "wb") as handle:
                handle.write(blob)
            old = (os.path.join(photos_dir, employee.photo_file)
                   if employee.photo_file else None)
            employee.photo_file = file_name
            if old and os.path.isfile(old):
                try:
                    os.remove(old)
                except OSError:
                    pass       # старое фото уже убрали — перенос от этого не падает
    elif any(entry["_photo"] for entry in planner.entries):
        plan.warnings.append("Фото не записаны: каталог фотографий не передан")

    bump_structure_version()
    return plan, True

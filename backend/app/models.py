"""Модели данных corp-portal.

Информационная модель воспроизводит структуру корпоративного портала заказчика
на SharePoint 2007 — см. docs/research/SUMMARY.md: справочник организации,
реестры положений, извещения. Продукт не привязан к конкретной компании.
"""

import datetime as dt

from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db

from sqlalchemy.types import JSON


class SystemSetting(db.Model):
    """Настройки приложения key-value (паттерн SystemSettingORM todo-planner)."""

    __tablename__ = "system_settings"

    key = db.Column(db.String(64), primary_key=True)
    value = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, nullable=False,
                           default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow)


class ProductLink(db.Model):
    """Реестр продуктов линейки: карточка-ссылка на стенд продукта."""

    __tablename__ = "product_links"

    id = db.Column(db.Integer, primary_key=True)
    # идентификатор записи на старом портале (SharePoint item ID) — ключ
    # идемпотентности при импорте
    source_id = db.Column(db.String(32), index=True)
    name = db.Column(db.String(120), nullable=False)
    url = db.Column(db.String(400))
    description = db.Column(db.String(300), default="")
    icon = db.Column(db.String(32), default="link")
    show_on_home = db.Column(db.Boolean, nullable=False, default=True)
    sso_enabled = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    # product — продукт линейки; repository — репозитории и сервисы разработки
    kind = db.Column(db.String(16), nullable=False, default="product", server_default="product")
    sort_order = db.Column(db.Integer, nullable=False, default=100)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class AuditEvent(db.Model):
    """Журнал аудита: кто и когда менял сущности портала."""

    __tablename__ = "audit_events"

    id = db.Column(db.Integer, primary_key=True)
    at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow, index=True)
    actor_login = db.Column(db.String(80), default="")
    action = db.Column(db.String(64), nullable=False, index=True)
    entity = db.Column(db.String(48), nullable=False)
    entity_id = db.Column(db.String(48))
    details = db.Column(JSON)


class EntityHistoryEntry(db.Model):
    """История изменений конкретной сущности: было → стало.

    Журнал аудита отвечает на вопрос «кто что делал», а эта таблица — «что
    именно изменилось в записи»: при разборе правки структуры или настроек
    нужен diff, а не только факт действия.
    """

    __tablename__ = "entity_history_entries"

    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(48), nullable=False, index=True)
    entity_id = db.Column(db.String(48), nullable=False, index=True)
    action = db.Column(db.String(64), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    actor_login = db.Column(db.String(80), default="")
    # {поле: {"from": было, "to": стало}}
    changes = db.Column(JSON, nullable=False, default=dict)
    at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow, index=True)


class Notification(db.Model):
    """Уведомление пользователя (паттерн todo-planner)."""

    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    type = db.Column(db.String(48), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, default="")
    read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class NotificationSettings(db.Model):
    """Per-user настройки типов уведомлений (JSON)."""

    __tablename__ = "notification_settings"

    user_id = db.Column(db.Integer, primary_key=True)
    settings = db.Column(JSON, nullable=False, default=dict)
    last_birthday_digest = db.Column(db.Date)


class CalendarEvent(db.Model):
    """Корпоративное событие календаря."""

    __tablename__ = "calendar_events"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default="")
    starts_on = db.Column(db.Date, nullable=False, index=True)
    ends_on = db.Column(db.Date)
    kind = db.Column(db.String(24), nullable=False, default="event")  # event | holiday | meeting | vacation
    external_id = db.Column(db.String(64), index=True)  # идемпотентность внешних источников (vacation-planner)
    created_by = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class CorrespondenceRecord(db.Model):
    """Журнал регистрации корреспонденции (входящая/исходящая).

    Схема — списки List56/List60 старого портала: рег. № и дата, корреспондент,
    тема/содержание, исх. № и дата документа, способ, ответственный/исполнитель.
    """

    __tablename__ = "correspondence_records"

    id = db.Column(db.Integer, primary_key=True)
    direction = db.Column(db.String(16), nullable=False, index=True)  # incoming | outgoing
    # идентификатор записи на старом портале (SharePoint item ID) — ключ
    # идемпотентности при импорте: рег. номер на источнике не уникален
    source_id = db.Column(db.String(32))
    __table_args__ = (
        db.UniqueConstraint("direction", "source_id", name="uq_correspondence_direction_source"),
    )
    reg_number = db.Column(db.String(32), nullable=False)
    reg_date = db.Column(db.Date, nullable=False, index=True)
    correspondent = db.Column(db.String(250), nullable=False)         # организация-контрагент
    counterparty_person = db.Column(db.String(250))                   # получатель (исх.) / автор (вх.)
    subject = db.Column(db.String(500))                               # тема / содержание
    doc_number = db.Column(db.String(64))                             # исх. № письма
    doc_date = db.Column(db.Date)
    delivery_method = db.Column(db.String(48))                        # электронно / почта
    responsible = db.Column(db.String(160))
    executor = db.Column(db.String(160))
    phone = db.Column(db.String(48))
    created_by = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class IntegrationKey(db.Model):
    """Ключ интеграции для продуктов линейки (ADR-0058 todo-planner).

    Сам ключ не хранится — только SHA-256 хэш; показывается префикс.
    """

    __tablename__ = "integration_keys"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    app = db.Column(db.String(48), nullable=False)          # todo-planner, vacation-planner, ...
    scopes = db.Column(JSON, nullable=False, default=list)  # org.read, users.read, news.read, documents.read
    key_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    key_prefix = db.Column(db.String(16), nullable=False)   # для отображения: cp_abc123…
    issued_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)
    last_used_at = db.Column(db.DateTime)
    revoked_at = db.Column(db.DateTime)


class Department(db.Model):
    """Отделы компании (на портале: список «Отделы компании (HR)»)."""

    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False, unique=True)
    description = db.Column(db.Text, default="")
    parent_id = db.Column(db.Integer, db.ForeignKey("departments.id"))

    employees = db.relationship("Employee", back_populates="department")
    children = db.relationship("Department", back_populates="parent",
                               cascade="all, delete-orphan")
    parent = db.relationship("Department", back_populates="children", remote_side=[id])


class Position(db.Model):
    """Справочник должностей (на портале: «СПИСОК ДОЛЖНОСТЕЙ»)."""

    __tablename__ = "positions"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False, unique=True)

    employees = db.relationship("Employee", back_populates="position")


class User(db.Model):
    """Учётная запись. auth_source — задел под доменную аутентификацию bps (AD/LDAP),
    как corporate_auth в todo-planner."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    login = db.Column(db.String(80), nullable=False, unique=True, index=True)
    email = db.Column(db.String(160), unique=True)
    display_name = db.Column(db.String(160), nullable=False)
    password_hash = db.Column(db.String(255))
    auth_source = db.Column(db.String(16), nullable=False, default="local")
    role = db.Column(db.String(16), nullable=False, default="user")
    capabilities = db.Column(JSON, nullable=False, default=list)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    # Настройки пользователя на сервере: тема, плотность, размер страницы,
    # видимость колонок. Переносятся между устройствами, в отличие от localStorage.
    preferences = db.Column(JSON, nullable=False, default=dict)
    # Что видит руководитель: direct — только прямых подчинённых,
    # branch — всю ветку подчинённых (включая подчинённых своих подчинённых).
    visibility_scope = db.Column(db.String(16), nullable=False, default="direct")

    employee = db.relationship("Employee", back_populates="user")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


class Employee(db.Model):
    """Сотрудник (на портале: библиотека фото «Сотрудники» + справочники)."""

    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
    # идентификатор карточки на старом портале (SharePoint item ID) — ключ
    # идемпотентности при импорте
    source_id = db.Column(db.String(32), index=True)
    full_name = db.Column(db.String(160), nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    position_id = db.Column(db.Integer, db.ForeignKey("positions.id"))
    email = db.Column(db.String(160))
    phone = db.Column(db.String(48))      # «Контакты» карточки DocLib3
    phone_ext = db.Column(db.String(16))  # «Добавочный» / «Внутренние номера»
    telegram = db.Column(db.String(64))
    birth_date = db.Column(db.Date)       # «Дата рождения» (ПДн — только аутентифицированным)
    work_mode = db.Column(db.String(80))  # «Режим работы сотрудников»
    location = db.Column(db.String(120))
    photo_file = db.Column(db.String(255))  # имя файла в PHOTOS_DIR (instance/photos)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)
    # непосредственный руководитель (на портале — поле «Руководитель» карточки
    # DocLib3). По нему восстанавливается иерархия отделов.
    manager_id = db.Column(db.Integer, db.ForeignKey("employees.id"), index=True)

    department = db.relationship("Department", back_populates="employees")
    position = db.relationship("Position", back_populates="employees")
    user = db.relationship("User", back_populates="employee")
    manager = db.relationship("Employee", remote_side=[id], foreign_keys=[manager_id],
                              backref=db.backref("subordinates", lazy="dynamic"))


class Announcement(db.Model):
    """Извещение главной страницы портала."""

    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
    # идентификатор записи на старом портале (SharePoint item ID) — ключ
    # идемпотентности при импорте
    source_id = db.Column(db.String(32), index=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False, default="")
    is_important = db.Column(db.Boolean, nullable=False, default=False)
    author_name = db.Column(db.String(160), nullable=False, default="Администрация")
    published_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class PolicyDocument(db.Model):
    """Реестр положений внутренней политики (схема списков List17/34/30 портала).

    Статус на портале — пара значений через «|»:
    «ДЕЙСТВУЕТ | УТВЕРЖДЕН», «НЕ ДЕЙСТВУЕТ | ГОТОВИТСЯ», «НЕ ДЕЙСТВУЕТ | НА УТВЕРЖДЕНИИ».
    Здесь храним раздельно: action_status + approval_status.
    """

    __tablename__ = "policy_documents"

    id = db.Column(db.Integer, primary_key=True)
    # идентификатор записи на старом портале (SharePoint item ID) — ключ
    # идемпотентности при импорте: номера документов повторяются
    source_id = db.Column(db.String(32), index=True)
    number = db.Column(db.String(32))                     # «Номер» (173)
    doc_type = db.Column(db.String(48), nullable=False)   # «ТИП Документа»: Положение / ПРОЦЕДУРА / ИНФОРМ.ЗАПИСЬ
    section = db.Column(db.String(160))                   # «ДОКУМЕНТ»: Общие правила работы ГК
    title = db.Column(db.String(250), nullable=False, index=True)
    description = db.Column(db.Text, default="")
    action_status = db.Column(db.String(32), nullable=False, default="НЕ ДЕЙСТВУЕТ")
    approval_status = db.Column(db.String(32), nullable=False, default="ГОТОВИТСЯ")
    focus_groups = db.Column(db.Text, default="")         # «Фокус-группа»: вся компания / подразделения (через ;)
    responsible = db.Column(db.String(160))               # «Ответственный»
    version = db.Column(db.String(16))                    # «Версия» (G2)
    file_url = db.Column(db.String(255))                  # файл в библиотеке (DocLib) — задел
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow
    )


class Duty(db.Model):
    """Реестр функциональных обязанностей (List13)."""

    __tablename__ = "duties"

    id = db.Column(db.Integer, primary_key=True)
    # идентификатор записи на старом портале (SharePoint item ID) — ключ
    # идемпотентности при импорте: названия на источнике обрезаны
    source_id = db.Column(db.String(32), index=True)
    title = db.Column(db.String(250), nullable=False, index=True)  # функция
    department_name = db.Column(db.String(160))           # «ОТДЕЛ»
    responsible_position = db.Column(db.String(160))      # «Ответственный» (должность)
    status = db.Column(db.String(48), nullable=False, default="ДЕЙСТВУЕТ")
    version = db.Column(db.String(16))
    description = db.Column(db.Text, default="")


class DocumentBlob(db.Model):
    """Неизменяемый контент файла: чанки по 1 МБ, дедупликация по sha256
    (паттерн AttachmentBlob из todo-planner, ADR-0035)."""

    __tablename__ = "document_blobs"

    id = db.Column(db.Integer, primary_key=True)
    sha256 = db.Column(db.String(64), nullable=False, unique=True, index=True)
    size = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    chunks = db.relationship(
        "DocumentBlobChunk", order_by="DocumentBlobChunk.idx",
        back_populates="blob", cascade="all, delete-orphan",
    )
    files = db.relationship("DocumentFile", back_populates="blob")


class DocumentBlobChunk(db.Model):
    __tablename__ = "document_blob_chunks"

    id = db.Column(db.Integer, primary_key=True)
    blob_id = db.Column(db.Integer, db.ForeignKey("document_blobs.id"), nullable=False)
    idx = db.Column(db.Integer, nullable=False)
    data = db.Column(db.LargeBinary, nullable=False)

    blob = db.relationship("DocumentBlob", back_populates="chunks")


class DocumentFile(db.Model):
    """Файл документа библиотеки портала (метаданные + ссылка на blob)."""

    __tablename__ = "document_files"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(250), nullable=False, index=True)
    file_name = db.Column(db.String(255), nullable=False)
    category = db.Column(db.String(255), default="")   # путь папки библиотеки («BackOffice»)
    mime_type = db.Column(db.String(120), nullable=False, default="application/octet-stream")
    size = db.Column(db.Integer, nullable=False, default=0)
    policy_id = db.Column(db.Integer, db.ForeignKey("policy_documents.id"))
    correspondence_id = db.Column(db.Integer, db.ForeignKey("correspondence_records.id"))
    blob_id = db.Column(db.Integer, db.ForeignKey("document_blobs.id"), nullable=False)
    uploaded_by = db.Column(db.String(160))
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    blob = db.relationship("DocumentBlob", back_populates="files")
    policy = db.relationship("PolicyDocument", backref="files")
    correspondence = db.relationship("CorrespondenceRecord", backref="files")

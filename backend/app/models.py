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
    # куда перейти по клику: раздел портала («/correspondence?q=…»).
    # Пусто — уведомление без перехода, только отметка прочтения.
    link = db.Column(db.String(255))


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
    # Повторяемость: none | daily | weekly | monthly. Событие хранит только
    # первую дату (starts_on) и правило — повторы разворачиваются при выдаче.
    recurrence = db.Column(db.String(16), nullable=False, default="none")
    recurrence_until = db.Column(db.Date)  # до какой даты повторять, включительно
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
    # Ссылка на справочник контрагентов (v1.5.0). Корреспондент остаётся текстом:
    # в журнале встречаются названия, которых нет в справочнике, поэтому ссылка
    # заполняется только при выборе из справочника или точном совпадении.
    counterparty_id = db.Column(db.Integer, db.ForeignKey("counterparties.id"), index=True)
    # Живая синхронизация (v1.7.0): когда запись последний раз пришла из
    # источника и когда её правили в портале. По разнице видно, что правка
    # сделана человеком после синхронизации — такой случай не перезаписывается.
    source_synced_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, onupdate=dt.datetime.utcnow)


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
    """Отделы компании (на портале: список «Отделы компании (HR)»).

    Релиз 1.8.0 добавил три поля структуры:
      * ``kind`` — свободная строка типа отдела (словарь типов появится
        в v1.9.0; пока любая строка до 32 символов);
      * ``sort_order`` — порядок отделов внутри родителя;
      * ``reports_to_none`` — отдел обрывает цепочку подчинения: его
        руководитель не подчиняется выше (первое лицо компании).

    Название отдела уникально **среди соседей** — внутри одного родителя и
    без учёта регистра (релиз 1.8.0, порция 2в). Глобальная уникальность
    снята: одинаковые названия в разных ветках структуры допустимы, поэтому
    контур работает по идентификатору отдела, а не по названию.
    """

    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, default="")
    parent_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    kind = db.Column(db.String(32), nullable=False, default="department",
                     server_default="department")
    sort_order = db.Column(db.Integer, nullable=False, default=100, server_default="100")
    reports_to_none = db.Column(db.Boolean, nullable=False, default=False,
                                server_default=db.false())

    employees = db.relationship("Employee", back_populates="department")
    children = db.relationship("Department", back_populates="parent",
                               cascade="all, delete-orphan")
    parent = db.relationship("Department", back_populates="children", remote_side=[id])
    # назначения руководителей отдела (релиз 1.8.0)
    leads = db.relationship("DepartmentLead", back_populates="department",
                            cascade="all, delete-orphan")

    # Уникальность названия среди соседей: у двух корневых отделов
    # ``parent_id`` равен NULL, а NULL в обычном UNIQUE считается различным,
    # поэтому индекс строится по выражениям.
    __table_args__ = (
        db.Index("uq_departments_sibling_name",
                 db.text("COALESCE(parent_id, 0)"), db.text("lower(name)"),
                 unique=True),
    )


class DepartmentLead(db.Model):
    """Назначение руководителя отдела (релиз 1.8.0).

    До 1.8.0 руководитель отдела определялся эвристикой по карточкам
    сотрудников; теперь он назначается явно. Основной руководитель отдела
    — тот, у кого ``is_primary``; он же становится руководителем отдела
    в дереве структуры.
    """

    __tablename__ = "department_leads"

    id = db.Column(db.Integer, primary_key=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="CASCADE"),
                              nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    is_primary = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)
    created_by = db.Column(db.String(80))

    department = db.relationship("Department", back_populates="leads")
    employee = db.relationship("Employee", back_populates="lead_assignments")

    __table_args__ = (
        db.UniqueConstraint("department_id", "employee_id", name="uq_department_lead"),
    )


class OrgStructureState(db.Model):
    """Состояние структуры компании (релиз 1.8.0).

    Всегда одна строка (id = 1). ``version`` растёт при каждом изменении
    структуры — по нему снимок структуры понимает, что его пора пересобрать;
    ``fingerprint`` — отпечаток последнего собранного снимка.
    """

    __tablename__ = "org_structure_state"

    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    fingerprint = db.Column(db.String(64))
    updated_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow,
                           onupdate=dt.datetime.utcnow)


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
    # Живая синхронизация (v1.7.0): когда запись последний раз пришла из
    # источника и когда её правили в портале. По разнице видно, что правка
    # сделана человеком после синхронизации — такой случай не перезаписывается.
    source_synced_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, onupdate=dt.datetime.utcnow)
    # непосредственный руководитель (на портале — поле «Руководитель» карточки
    # DocLib3). По нему восстанавливается иерархия отделов.
    manager_id = db.Column(db.Integer, db.ForeignKey("employees.id"), index=True)

    department = db.relationship("Department", back_populates="employees")
    position = db.relationship("Position", back_populates="employees")
    user = db.relationship("User", back_populates="employee")
    # назначения руководителем (релиз 1.8.0): вместе с сотрудником исчезают
    # и его назначения — иначе осталась бы запись о несуществующем сотруднике
    lead_assignments = db.relationship("DepartmentLead", back_populates="employee",
                                       cascade="all, delete-orphan")
    manager = db.relationship("Employee", remote_side=[id], foreign_keys=[manager_id],
                              backref=db.backref("subordinates", lazy="dynamic"))
    # функциональные (матричные) линии подчинения (релиз 1.8.0, порция 2б):
    # подчинённый может быть функционально подчинён другому руководителю
    # без правки карточки. Линии исчезают вместе с сотрудником.
    functional_lines = db.relationship(
        "ReportingLine", foreign_keys="ReportingLine.employee_id",
        back_populates="employee", cascade="all, delete-orphan")
    functional_managers = db.relationship(
        "ReportingLine", foreign_keys="ReportingLine.manager_id",
        back_populates="manager", cascade="all, delete-orphan")
    # замещения (кто замещает кого на время отпуска): «выход» — кого замещаю
    # сам, «вход» — кто замещает меня
    acting_out = db.relationship(
        "ActingAssignment", foreign_keys="ActingAssignment.acting_employee_id",
        back_populates="acting", cascade="all, delete-orphan")
    acting_in = db.relationship(
        "ActingAssignment", foreign_keys="ActingAssignment.for_employee_id",
        back_populates="target", cascade="all, delete-orphan")


class ReportingLine(db.Model):
    """Функциональная (матричная) линия подчинения (релиз 1.8.0, порция 2б).

    Линия не заменяет непосредственного руководителя, а добавляет вторую
    линию подчинения: сотрудник функционально подчиняется руководителю
    в конкретный период (``starts_at`` … ``ends_at``). Период открытый,
    если границы не заданы.

    Пара «сотрудник — руководитель» уникальна: вторая линия между теми же
    людьми не заводится, чтобы в графе подчинения не было дублей.
    """

    __tablename__ = "reporting_lines"

    id = db.Column(db.Integer, primary_key=True)
    # подчинённый
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    # функциональный руководитель
    manager_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    kind = db.Column(db.String(16), nullable=False, default="functional",
                     server_default="functional")
    starts_at = db.Column(db.DateTime)
    ends_at = db.Column(db.DateTime)
    comment = db.Column(db.Text, nullable=False, default="", server_default="")
    created_by = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    employee = db.relationship("Employee", foreign_keys=[employee_id],
                               back_populates="functional_lines")
    manager = db.relationship("Employee", foreign_keys=[manager_id],
                              back_populates="functional_managers")

    __table_args__ = (
        db.UniqueConstraint("employee_id", "manager_id", name="uq_reporting_line"),
    )


class ActingAssignment(db.Model):
    """Замещение руководителя на время отпуска (релиз 1.8.0, порция 2б).

    ``acting_employee_id`` — кто замещает, ``for_employee_id`` — кого
    замещают. Права замещающего действуют в период с ``starts_at`` по
    ``ends_at`` (второе ограничение необязательно).

    Ограничения уникальности здесь нет: одна и та же пара может замещать
    друг друга в разные периоды (например, летом и зимой).
    """

    __tablename__ = "acting_assignments"

    id = db.Column(db.Integer, primary_key=True)
    acting_employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"),
                                   nullable=False, index=True)
    for_employee_id = db.Column(db.Integer, db.ForeignKey("employees.id", ondelete="CASCADE"),
                                nullable=False, index=True)
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime)
    comment = db.Column(db.Text, nullable=False, default="", server_default="")
    created_by = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    acting = db.relationship("Employee", foreign_keys=[acting_employee_id],
                             back_populates="acting_out")
    target = db.relationship("Employee", foreign_keys=[for_employee_id],
                             back_populates="acting_in")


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
    # Закреплённое извещение показывается первым независимо от даты публикации.
    is_pinned = db.Column(db.Boolean, nullable=False, default=False, index=True)
    author_name = db.Column(db.String(160), nullable=False, default="Администрация")
    published_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)
    # Живая синхронизация (v1.7.0): когда запись последний раз пришла из
    # источника и когда её правили в портале. По разнице видно, что правка
    # сделана человеком после синхронизации — такой случай не перезаписывается.
    source_synced_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, onupdate=dt.datetime.utcnow)


class AnnouncementRead(db.Model):
    """Отметка прочтения извещения пользователем (per-user состояние)."""

    __tablename__ = "announcement_reads"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    announcement_id = db.Column(db.Integer, db.ForeignKey("announcements.id"),
                                nullable=False, index=True)
    read_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint("user_id", "announcement_id",
                            name="uq_announcement_read_user"),
    )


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
    # Живая синхронизация (v1.7.0): когда запись последний раз пришла из источника.
    source_synced_at = db.Column(db.DateTime)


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
    # Живая синхронизация (v1.7.0): когда запись последний раз пришла из
    # источника и когда её правили в портале. По разнице видно, что правка
    # сделана человеком после синхронизации — такой случай не перезаписывается.
    source_synced_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, onupdate=dt.datetime.utcnow)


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
    description = db.Column(db.Text, default="")   # краткое описание файла
    # Не пусто — документ в архиве: скрыт из основного списка, но не удалён.
    archived_at = db.Column(db.DateTime, index=True)

    blob = db.relationship("DocumentBlob", back_populates="files")
    policy = db.relationship("PolicyDocument", backref="files")
    correspondence = db.relationship("CorrespondenceRecord", backref="files")
    # Извлечённый текст содержимого (v1.6.1): одна запись на файл, удаляется
    # вместе с файлом — «сиротский» индекс не нужен.
    text = db.relationship(
        "DocumentText", back_populates="file", uselist=False,
        cascade="all, delete-orphan", single_parent=True,
    )


class DocumentText(db.Model):
    """Текст, извлечённый из содержимого файла, — индекс поиска по содержимому.

    Текст хранится уже нормализованным и в нижнем регистре: `lower()` в SQLite
    не приводит кириллицу, поэтому регистр приводится на стороне Python при
    индексации, а запрос ищется обычным LIKE одинаково в SQLite и Postgres.
    """

    __tablename__ = "document_texts"

    id = db.Column(db.Integer, primary_key=True)
    file_id = db.Column(db.Integer, db.ForeignKey("document_files.id"),
                        nullable=False, unique=True, index=True)
    # Нормализованный текст (NFC, без диакритик, «ё» → «е», нижний регистр).
    # Длинные документы обрезаются при индексации — см. text_extract.MAX_CHARS.
    text_norm = db.Column(db.Text, nullable=False, default="")
    char_count = db.Column(db.Integer, nullable=False, default=0)
    # Чем извлечён текст: txt | docx | xlsx | pptx | odt | rtf | pdf | office | none
    extractor = db.Column(db.String(40), nullable=False, default="")
    # ok — текст есть; empty — текста нет (скан, пустой файл);
    # unsupported — формат не индексируется; error — извлечение сорвалось.
    status = db.Column(db.String(20), nullable=False, default="ok", index=True)
    error = db.Column(db.String(255))
    indexed_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    file = db.relationship("DocumentFile", back_populates="text")


# --- Журнал живой синхронизации с внешним источником (релиз 1.7.0) ---


class SyncRun(db.Model):
    """Один запуск синхронизации: очередь, выполнение и итоговые счётчики."""

    __tablename__ = "sync_runs"

    id = db.Column(db.Integer, primary_key=True)
    # источник: имя из app.sync.sources, «all» (все источники) или «reconcile»
    source = db.Column(db.String(64), nullable=False, index=True)
    # повод: schedule (по расписанию) | manual (из администрирования)
    trigger = db.Column(db.String(16), nullable=False, default="schedule")
    # queued (ждёт воркера) | running | success | partial | failed
    status = db.Column(db.String(16), nullable=False, default="queued", index=True)
    requested_by = db.Column(db.String(160))     # логин при ручном запуске
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)
    fetched = db.Column(db.Integer, nullable=False, default=0)     # записей пришло
    created = db.Column(db.Integer, nullable=False, default=0)
    updated = db.Column(db.Integer, nullable=False, default=0)
    unchanged = db.Column(db.Integer, nullable=False, default=0)
    conflicts = db.Column(db.Integer, nullable=False, default=0)
    errors = db.Column(db.Integer, nullable=False, default=0)
    message = db.Column(db.Text)                 # ошибка или краткая сводка
    details = db.Column(JSON)                    # подробности (например, отчёт сверки)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    changes = db.relationship(
        "SyncChange", back_populates="run", cascade="all, delete-orphan",
        order_by="SyncChange.id",
    )


class SyncChange(db.Model):
    """Что именно изменилось в одном запуске; конфликт — тоже запись."""

    __tablename__ = "sync_changes"

    id = db.Column(db.Integer, primary_key=True)
    run_id = db.Column(db.Integer, db.ForeignKey("sync_runs.id"), nullable=False, index=True)
    source = db.Column(db.String(64), nullable=False, index=True)
    source_id = db.Column(db.String(64), index=True)
    entity = db.Column(db.String(32), nullable=False)   # correspondence | duty | policy | announcement | employee
    entity_id = db.Column(db.Integer, index=True)
    # created | updated | conflict | error | skipped
    action = db.Column(db.String(16), nullable=False, index=True)
    summary = db.Column(db.String(255))                 # по-человечески: «Письмо № 123 — тема»
    # {поле: [значение в портале, значение в источнике]} — для конфликта нужно,
    # чтобы применить вариант источника позже, не запрашивая источник снова.
    fields = db.Column(JSON)
    # чем закончился конфликт: source (взять источник) | portal (оставить портал)
    resolution = db.Column(db.String(16))
    resolved_by = db.Column(db.String(160))
    resolved_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)

    run = db.relationship("SyncRun", back_populates="changes")


# --- Корпоративные реестры компании (списки старого портала bps-dc) ---
# Ключ идемпотентности у всех один: source_id — идентификатор элемента
# SharePoint (item ID). Импорт выполняется скриптом scripts/import_registries.py.


class Counterparty(db.Model):
    """Контрагенты — организации, с которыми ведётся переписка (список List12).

    На источнике заполнены в основном названия; телефон, почта и контактное
    лицо есть лишь у части записей, поэтому поля контактов — необязательные.
    """

    __tablename__ = "counterparties"

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.String(32), unique=True, index=True)
    name = db.Column(db.String(500), nullable=False, index=True)
    contact_person = db.Column(db.String(250))
    phone = db.Column(db.String(64))
    email = db.Column(db.String(160))
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class SoftwareItem(db.Model):
    """Совместимое программное обеспечение (список List2).

    Категория и статус — как на источнике: «Совместимо», «Не совместимо»,
    «Частично совместимо (есть ограничения)», «На проверке», «Новая запись».
    """

    __tablename__ = "software_items"

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.String(32), unique=True, index=True)
    name = db.Column(db.String(250), nullable=False, index=True)
    category = db.Column(db.String(160), index=True)
    status = db.Column(db.String(80), index=True)
    technology = db.Column(db.String(250))
    links = db.Column(db.Text)            # ссылки на источник, могут идти через запятую
    notes = db.Column(db.Text)
    variant = db.Column(db.String(250))
    version = db.Column(db.String(64))
    title = db.Column(db.String(250))
    source_created_at = db.Column(db.DateTime)


class ServerNode(db.Model):
    """Серверная инфраструктура (список List42).

    Внутренний адрес — в поле Title источника, внешний — в отдельном поле.
    Объёмы памяти и дисков приходят числами с плавающей точкой («96.0000000000000»).
    """

    __tablename__ = "server_nodes"

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.String(32), unique=True, index=True)
    internal_ip = db.Column(db.String(64), index=True)
    external_ip = db.Column(db.String(64))
    platform = db.Column(db.String(160), index=True)
    config = db.Column(db.Text)
    cpu = db.Column(db.Float)
    ram = db.Column(db.Float)
    ssd = db.Column(db.Float)
    hdd = db.Column(db.Float)
    raid_config = db.Column(db.String(160))
    purpose = db.Column(db.String(250), index=True)
    vms = db.Column(db.Text)
    project = db.Column(db.String(250))
    comment = db.Column(db.Text)
    check_note = db.Column(db.String(250))
    source_created_at = db.Column(db.DateTime)


class MediaMention(db.Model):
    """Контроль СМИ — упоминания компании в прессе (список List7).

    На источнике ссылка и заголовок хранятся в одном поле «URL» через запятую,
    поэтому при импорте они разносятся по url/source/title.
    """

    __tablename__ = "media_mentions"

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.String(32), unique=True, index=True)
    url = db.Column(db.String(500), nullable=False)
    title = db.Column(db.String(500))
    source = db.Column(db.String(250))
    published_at = db.Column(db.Date, index=True)
    comment = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=dt.datetime.utcnow)


class DemoStand(db.Model):
    """Демо-стенды продуктов линейки (список List67)."""

    __tablename__ = "demo_stands"

    id = db.Column(db.Integer, primary_key=True)
    source_id = db.Column(db.String(32), unique=True, index=True)
    product = db.Column(db.String(250), nullable=False, index=True)
    url = db.Column(db.String(500))
    status = db.Column(db.String(80), index=True)
    contact = db.Column(db.String(250))
    reserved_until = db.Column(db.Date)
    source_created_at = db.Column(db.DateTime)

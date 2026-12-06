"""Модели данных corp-portal.

Информационная модель воспроизводит структуру корпоративного портала заказчика
на SharePoint 2007 — см. docs/research/SUMMARY.md: справочник организации,
реестры положений, извещения. Продукт не привязан к конкретной компании.
"""

import datetime as dt

from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class Department(db.Model):
    """Отделы компании (на портале: список «Отделы компании (HR)»)."""

    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False, unique=True)
    description = db.Column(db.Text, default="")

    employees = db.relationship("Employee", back_populates="department")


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
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    employee = db.relationship("Employee", back_populates="user")

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


class Employee(db.Model):
    """Сотрудник (на портале: библиотека фото «Сотрудники» + справочники)."""

    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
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

    department = db.relationship("Department", back_populates="employees")
    position = db.relationship("Position", back_populates="employees")
    user = db.relationship("User", back_populates="employee")


class Announcement(db.Model):
    """Извещение главной страницы портала."""

    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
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
    title = db.Column(db.String(250), nullable=False, index=True)  # функция
    department_name = db.Column(db.String(160))           # «ОТДЕЛ»
    responsible_position = db.Column(db.String(160))      # «Ответственный» (должность)
    status = db.Column(db.String(48), nullable=False, default="ДЕЙСТВУЕТ")
    version = db.Column(db.String(16))
    description = db.Column(db.Text, default="")

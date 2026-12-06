"""Вход по учётной записи домена (адаптация ADR-0051 todo-planner).

Каталог LDAP (Active Directory): при настроенном сервисном биндинге сотрудник
ищется по логину, затем приложение привязывается (bind) от имени найденной записи
с введённым паролем; без сервисной записи — прямой bind DOMAIN\\login.
Найденная запись сопоставляется с учётной записью портала по логину, затем по
email; при первом входе привязывается к каталогу (auth_source=ldap).

Настройки окружения:
  AUTH_LDAP_ENABLED        true — вход по домену включён (по умолчанию выключен)
  AUTH_LDAP_URL            ldap://dc.example.local:389
  AUTH_LDAP_DOMAIN         короткое имя домена для прямого бинда (bps)
  AUTH_LDAP_BASE_DN        база поиска (DC=bps,DC=local)
  AUTH_LDAP_BIND_DN        сервисная учётная запись для поиска (опционально)
  AUTH_LDAP_BIND_PASSWORD
  AUTH_LDAP_USER_FILTER    фильтр; {login} — введённый логин (экранируется)
  AUTH_LDAP_CREATE_USERS   active | inactive | пусто — создавать ли записи
  AUTH_LDAP_TIMEOUT        секунд (по умолчанию 5)
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from flask import current_app

from app.extensions import db
from app.models import User

SOURCE_LOCAL = "local"
SOURCE_LDAP = "ldap"

DEFAULT_USER_FILTER = (
    "(&(objectClass=user)(|(sAMAccountName={login})(userPrincipalName={login})(mail={login})))"
)


class DirectoryUnavailable(RuntimeError):
    """Каталог не отвечает, не настроен или пакет ldap3 не установлен."""


@dataclass
class DirectoryUser:
    login: str
    display_name: str
    email: str | None = None
    position: str | None = None
    dn: str = ""


@dataclass
class LdapAuthConfig:
    url: str
    domain: str = ""
    base_dn: str = ""
    bind_dn: str = ""
    bind_password: str = ""
    user_filter: str = DEFAULT_USER_FILTER
    create_users: str = ""  # "", active, inactive
    timeout: int = 5
    login_hint: str = ""

    @classmethod
    def from_env(cls, env=None) -> "LdapAuthConfig | None":
        env = os.environ if env is None else env
        if (env.get("AUTH_LDAP_ENABLED") or "").strip().lower() not in {"1", "true", "yes"}:
            return None
        url = (env.get("AUTH_LDAP_URL") or "").strip()
        if not url:
            return None
        return cls(
            url=url,
            domain=(env.get("AUTH_LDAP_DOMAIN") or "").strip(),
            base_dn=(env.get("AUTH_LDAP_BASE_DN") or "").strip(),
            bind_dn=(env.get("AUTH_LDAP_BIND_DN") or "").strip(),
            bind_password=(env.get("AUTH_LDAP_BIND_PASSWORD") or "").strip(),
            user_filter=(env.get("AUTH_LDAP_USER_FILTER") or DEFAULT_USER_FILTER).strip(),
            create_users=(env.get("AUTH_LDAP_CREATE_USERS") or "").strip(),
            timeout=int((env.get("AUTH_LDAP_TIMEOUT") or "5").strip() or 5),
            login_hint=(env.get("AUTH_LDAP_LOGIN_HINT") or "").strip(),
        )


def _escape(value: str) -> str:
    return re.sub(r"([\\\*\(\)\0])", r"\\\1", value)


def _cfg() -> LdapAuthConfig | None:
    return LdapAuthConfig.from_env()


def is_enabled() -> bool:
    return _cfg() is not None


def login_hint() -> str:
    cfg = _cfg()
    return cfg.login_hint if cfg else ""


def _ldap3():
    try:
        import ldap3  # noqa: PLC0415

        return ldap3
    except ImportError as e:  # pragma: no cover
        raise DirectoryUnavailable("пакет ldap3 не установлен") from e


def authenticate_with_directory(login_value: str, password: str) -> DirectoryUser | None:
    """Проверяет пароль по каталогу. None — неверные данные;
    DirectoryUnavailable — каталог недоступен/не настроен."""
    cfg = _cfg()
    if cfg is None:
        raise DirectoryUnavailable("вход по домену выключен")

    ldap3 = _ldap3()
    server = ldap3.Server(cfg.url, connect_timeout=cfg.timeout, get_info=None)
    try:
        if cfg.bind_dn:
            # сервисный поиск → bind от имени найденной записи
            with ldap3.Connection(server, user=cfg.bind_dn, password=cfg.bind_password,
                                  auto_bind=True, receive_timeout=cfg.timeout) as conn:
                filt = cfg.user_filter.replace("{login}", _escape(login_value))
                conn.search(cfg.base_dn, filt, attributes=["sAMAccountName", "displayName", "mail", "title"])
                if not conn.entries:
                    return None
                entry = conn.entries[0]
                user_dn = entry.entry_dn
                login_name = str(entry.sAMAccountName) if "sAMAccountName" in entry else login_value
                display = str(entry.displayName) if "displayName" in entry else login_name
                email = str(entry.mail) if "mail" in entry else None
                position = str(entry.title) if "title" in entry else None
            bind_user = user_dn
        else:
            # прямой bind DOMAIN\login
            login_name, display, email, position = login_value, login_value, None, None
            bind_user = f"{cfg.domain}\\{login_value}" if cfg.domain else login_value

        conn = ldap3.Connection(server, user=bind_user, password=password,
                                auto_bind=True, receive_timeout=cfg.timeout)
        try:
            # самопоиск от имени вошедшего: подтягиваем ФИО/email/должность
            if not cfg.bind_dn and cfg.base_dn:
                filt = cfg.user_filter.replace("{login}", _escape(login_value))
                if conn.search(cfg.base_dn, filt,
                               attributes=["sAMAccountName", "displayName", "mail", "title"]):
                    entry = conn.entries[0]
                    login_name = str(entry.sAMAccountName) if "sAMAccountName" in entry else login_name
                    display = str(entry.displayName) if "displayName" in entry else display
                    email = str(entry.mail) if "mail" in entry else None
                    position = str(entry.title) if "title" in entry else None
        finally:
            conn.unbind()
        return DirectoryUser(login=login_name, display_name=display,
                             email=email, position=position, dn=bind_user)
    except DirectoryUnavailable:
        raise
    except Exception as e:  # noqa: BLE001 — ldap3 кидает разнообразные исключения
        msg = str(e)
        if "invalid credentials" in msg.lower() or "52e" in msg:
            return None
        raise DirectoryUnavailable(f"каталог недоступен: {msg}") from e


def find_or_create_user(directory_user: DirectoryUser) -> User:
    """Сопоставление записи каталога с учётной записью портала (логин → email)."""
    user = User.query.filter_by(login=directory_user.login).first()
    if user is None and directory_user.email:
        matches = User.query.filter(
            db.func.lower(User.email) == directory_user.email.lower()
        ).all()
        if len(matches) == 1:
            user = matches[0]
    if user is None:
        cfg = _cfg()
        if cfg and cfg.create_users in {"active", "inactive"}:
            user = User(
                login=directory_user.login,
                email=directory_user.email,
                display_name=directory_user.display_name or directory_user.login,
                auth_source=SOURCE_LDAP,
                is_active=cfg.create_users == "active",
                capabilities=[],
            )
            db.session.add(user)
            db.session.flush()
            return user
        return None
    # привязка к каталогу при первом входе
    user.auth_source = SOURCE_LDAP
    if directory_user.display_name:
        user.display_name = directory_user.display_name
    if directory_user.email and not user.email:
        user.email = directory_user.email
    db.session.flush()
    return user

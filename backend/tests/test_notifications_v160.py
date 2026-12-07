"""Уведомления v1.6.0: ссылка в уведомлении, настройки, регистрация письма.

Проверяем:
  * сохранение и возврат link в ленте уведомлений;
  * уведомление о регистрации письма (получатели — только с полномочием,
    автор уведомление не получает, в ссылке есть регистрационный номер);
  * форму настроек: значения по умолчанию, сохранение, ошибки валидации,
    чтение старой строки без новых ключей;
  * порог напоминаний в дайджесте дней рождения.
"""

import datetime as dt

from conftest import login, make_user


def _client_for(app, login_value, password="user123"):
    """Отдельный клиент, вошедший под указанной учётной записью."""
    client = app.test_client()
    login(client, login_value, password)
    return client


def _notifications(app, login_value, password="user123"):
    """Лента уведомлений указанного пользователя."""
    return _client_for(app, login_value, password).get("/api/notifications").get_json()


# --- Ссылка в уведомлении -------------------------------------------------------

def test_notification_link_saved_and_returned(app):
    """Ссылка сохраняется в уведомлении и возвращается в ленте."""
    from app.extensions import db
    from app.models import Notification
    from app.services import notification_service

    with app.app_context():
        user = make_user("linkuser")
        created = notification_service.notify(
            [user], "news.published", "Извещение со ссылкой", "Текст",
            link="/correspondence?q=17")
        assert created == 1
        row = Notification.query.filter_by(user_id=user.id).one()
        assert row.link == "/correspondence?q=17"

    data = _notifications(app, "linkuser")
    item = next(n for n in data["items"] if n["title"] == "Извещение со ссылкой")
    assert item["link"] == "/correspondence?q=17"


def test_notification_without_link_and_long_link(app):
    """Без ссылки поле пустое, длинная ссылка обрезается до 255 символов."""
    from app.extensions import db
    from app.models import Notification
    from app.services import notification_service

    with app.app_context():
        user = make_user("linkedge")
        notification_service.notify([user], "news.published", "Без ссылки", "Текст")
        notification_service.notify([user], "news.published", "Длинная ссылка", "",
                                    link="/" + "a" * 300)
        rows = Notification.query.filter_by(user_id=user.id).all()
        assert {r.title: r.link for r in rows}["Без ссылки"] is None
        assert len({r.title: r.link for r in rows}["Длинная ссылка"]) == 255

    data = _notifications(app, "linkedge")
    assert next(n for n in data["items"] if n["title"] == "Без ссылки")["link"] is None


# --- Регистрация письма ---------------------------------------------------------

def test_correspondence_registration_notification(app):
    """О регистрации письма узнают только пользователи с полномочием."""
    with app.app_context():
        make_user("corr_author", capabilities=["correspondence.manage"])
        make_user("corr_colleague", capabilities=["correspondence.manage"])
        make_user("corr_plain")

    client = _client_for(app, "corr_author")
    res = client.post("/api/correspondence", json={
        "direction": "incoming",
        "regNumber": "42",
        "correspondent": "ООО «Ромашка»",
        "subject": "Договор поставки",
    })
    assert res.status_code == 201

    # автор уведомление не получает
    author_items = _notifications(app, "corr_author")["items"]
    assert not [n for n in author_items if n["type"] == "correspondence.registered"]

    # коллега с полномочием — получает
    colleague_items = _notifications(app, "corr_colleague")["items"]
    note = next(n for n in colleague_items if n["type"] == "correspondence.registered")
    assert note["title"] == "Зарегистрировано письмо №42"
    assert note["body"] == "ООО «Ромашка» · Договор поставки"
    assert note["link"].startswith("/correspondence?q=")
    assert "42" in note["link"]
    assert "direction=incoming" in note["link"]

    # пользователь без полномочия — не получает
    plain_items = _notifications(app, "corr_plain")["items"]
    assert not [n for n in plain_items if n["type"] == "correspondence.registered"]


def test_correspondence_notification_respects_user_setting(app):
    """Выключенный пользователем тип уведомлений не присылается."""
    with app.app_context():
        make_user("corr_author2", capabilities=["correspondence.manage"])
        make_user("corr_colleague2", capabilities=["correspondence.manage"])

    client = _client_for(app, "corr_colleague2")
    res = client.put("/api/notifications/settings",
                     json={"types": {"correspondence.registered": False}})
    assert res.status_code == 200

    author = _client_for(app, "corr_author2")
    res = author.post("/api/correspondence", json={
        "direction": "outgoing",
        "regNumber": "7",
        "correspondent": "АО «Вектор»",
        "subject": "Письмо-приглашение",
    })
    assert res.status_code == 201

    items = _notifications(app, "corr_colleague2")["items"]
    assert not [n for n in items if n["type"] == "correspondence.registered"]


def test_correspondence_creation_survives_notification_failure(app, monkeypatch):
    """Ошибка отправки уведомления не ломает создание записи."""
    from app.services import notification_service

    def _boom(*_args, **_kwargs):
        raise RuntimeError("уведомления недоступны")

    monkeypatch.setattr(notification_service, "notify_capability_holders", _boom)

    with app.app_context():
        make_user("corr_author3", capabilities=["correspondence.manage"])

    client = _client_for(app, "corr_author3")
    res = client.post("/api/correspondence", json={
        "direction": "incoming",
        "regNumber": "99",
        "correspondent": "ООО «Весна»",
        "subject": "Счёт",
    })
    assert res.status_code == 201
    assert res.get_json()["regNumber"] == "99"


# --- Настройки ------------------------------------------------------------------

def test_settings_defaults(app):
    """Без сохранённых настроек — значения по умолчанию."""
    client = _client_for(app, "admin", "admin123")
    res = client.get("/api/notifications/settings")
    assert res.status_code == 200
    data = res.get_json()
    assert data["reminderDays"] == 3
    assert data["quietHours"] == {"enabled": False, "from": "22:00", "to": "08:00"}
    assert data["types"]["news.published"] is True
    assert data["types"]["document.published"] is True
    assert data["types"]["correspondence.registered"] is True
    assert data["types"]["birthday.reminder"] is True

    labels = {c["type"]: c["label"] for c in data["catalogue"]}
    assert labels["correspondence.registered"] == "Новые записи корреспонденции"
    assert labels["birthday.reminder"] == "Дни рождения (за 3 дня)"


def test_settings_save_and_read(app):
    """Сохранение настроек: новая форма, частичное обновление, хранение."""
    from app.extensions import db
    from app.models import NotificationSettings, User

    client = _client_for(app, "admin", "admin123")
    res = client.put("/api/notifications/settings", json={
        "types": {"news.published": False},
        "quietHours": {"enabled": True, "from": "23:30", "to": "07:15"},
        "reminderDays": 7,
    })
    assert res.status_code == 200

    data = client.get("/api/notifications/settings").get_json()
    assert data["types"]["news.published"] is False
    assert data["types"]["document.published"] is True
    assert data["quietHours"] == {"enabled": True, "from": "23:30", "to": "07:15"}
    assert data["reminderDays"] == 7
    labels = {c["type"]: c["label"] for c in data["catalogue"]}
    assert labels["birthday.reminder"] == "Дни рождения (за 7 дней)"

    # частичное обновление не сбрасывает остальные настройки
    res = client.put("/api/notifications/settings", json={"reminderDays": 5})
    assert res.status_code == 200
    data = client.get("/api/notifications/settings").get_json()
    assert data["reminderDays"] == 5
    assert data["types"]["news.published"] is False
    assert data["quietHours"]["enabled"] is True

    # хранение: типы плоскими ключами, рядом — зарезервированные ключи
    with app.app_context():
        uid = User.query.filter_by(login="admin").one().id
        row = db.session.get(NotificationSettings, uid)
        assert row.settings["news.published"] is False
        assert row.settings["quietHours"]["from"] == "23:30"
        assert row.settings["reminderDays"] == 5


def test_settings_legacy_flat_form(app):
    """Прежняя плоская форма {тип: bool} продолжает работать."""
    client = _client_for(app, "admin", "admin123")
    res = client.put("/api/notifications/settings", json={"birthday.reminder": False})
    assert res.status_code == 200
    data = client.get("/api/notifications/settings").get_json()
    assert data["types"]["birthday.reminder"] is False


def test_settings_invalid_time(app):
    """Неверное время тихих часов — 400 с понятным сообщением."""
    client = _client_for(app, "admin", "admin123")

    res = client.put("/api/notifications/settings",
                     json={"quietHours": {"enabled": True, "from": "25:00", "to": "08:00"}})
    assert res.status_code == 400
    assert "HH:MM" in res.get_json()["message"]

    res = client.put("/api/notifications/settings",
                     json={"quietHours": {"enabled": True, "from": "8:00", "to": "09:00"}})
    assert res.status_code == 400

    res = client.put("/api/notifications/settings",
                     json={"quietHours": {"enabled": True, "from": "08:00", "to": "08:00"}})
    assert res.status_code == 400
    assert res.get_json()["message"]

    # неверные значения не сохранились
    data = client.get("/api/notifications/settings").get_json()
    assert data["quietHours"] == {"enabled": False, "from": "22:00", "to": "08:00"}


def test_settings_invalid_reminder_days(app):
    """Порог вне диапазона 1..14 — 400 с понятным сообщением."""
    client = _client_for(app, "admin", "admin123")
    for value in (0, 15, -1, "abc", 2.5):
        res = client.put("/api/notifications/settings", json={"reminderDays": value})
        assert res.status_code == 400, value
        assert res.get_json()["message"]

    data = client.get("/api/notifications/settings").get_json()
    assert data["reminderDays"] == 3


def test_settings_legacy_row_without_new_keys(app):
    """Старая строка без новых ключей читается со значениями по умолчанию."""
    from app.extensions import db
    from app.models import NotificationSettings

    with app.app_context():
        user = make_user("legacyuser")
        db.session.add(NotificationSettings(
            user_id=user.id, settings={"news.published": False}))
        db.session.commit()

    client = _client_for(app, "legacyuser")
    data = client.get("/api/notifications/settings").get_json()
    assert data["types"]["news.published"] is False
    assert data["types"]["document.published"] is True
    assert data["quietHours"] == {"enabled": False, "from": "22:00", "to": "08:00"}
    assert data["reminderDays"] == 3


# --- Порог напоминаний о днях рождения ------------------------------------------

def test_birthday_digest_uses_reminder_days(app):
    """Дайджест дней рождения учитывает порог пользователя."""
    from app.extensions import db
    from app.models import Employee, Notification, NotificationSettings, User
    from app.services import notification_service

    with app.app_context():
        db.session.add(Employee(
            full_name="Тестовый сотрудник",
            birth_date=dt.date.today() + dt.timedelta(days=6)))
        db.session.commit()
        uid = User.query.filter_by(login="admin").one().id

        # порог по умолчанию (3 дня): день рождения через 6 дней не попадает
        assert notification_service.generate_birthday_digest(uid) == 0

        # порог 7 дней: напоминание приходит, текст соответствует порогу
        notification_service.save_settings(uid, {"reminderDays": 7})
        row = db.session.get(NotificationSettings, uid)
        row.last_birthday_digest = None
        db.session.commit()
        assert notification_service.generate_birthday_digest(uid) == 1
        note = Notification.query.filter_by(user_id=uid,
                                           type="birthday.reminder").one()
        assert "Тестовый сотрудник" in note.title
        assert "7 дней" in note.body

        labels = {c["type"]: c["label"] for c in notification_service.catalogue_for(uid)}
        assert labels["birthday.reminder"] == "Дни рождения (за 7 дней)"

"""Тесты извещений: закрепление, порядок, отметки о прочтении (release 1.6.0).

Проверяем:
  * порядок ленты: сначала закреплённые, затем новые по дате публикации
    (и в постраничном режиме, и в старом режиме с параметром limit);
  * признаки isPinned и isRead в элементах ленты;
  * отметку о прочтении: идемпотентность и 404 на несуществующее извещение;
  * счётчик непрочитанных и массовую отметку «прочитать все»;
  * отбор непрочитанных (?unread=1);
  * удаление извещения вместе с отметками о прочтении;
  * права на запись по полномочию news.manage.
"""

import datetime as dt

from conftest import login, make_user

from app.extensions import db
from app.models import Announcement, AnnouncementRead, Notification


def _create(client, *, title="Извещение", body="Текст извещения", pinned=False):
    """Создать извещение через API; возвращает его id."""
    res = client.post("/api/announcements",
                      json={"title": title, "body": body, "isPinned": pinned})
    assert res.status_code == 201
    return res.get_json()["id"]


def _create_at(app, client, *, title, published_at, pinned=False):
    """Создать извещение с заданной датой публикации."""
    aid = _create(client, title=title, pinned=pinned)
    with app.app_context():
        a = db.session.get(Announcement, aid)
        a.published_at = published_at
        db.session.commit()
    return aid


def _items(client, **params):
    res = client.get("/api/announcements", query_string=params)
    assert res.status_code == 200
    return res.get_json()["items"]


def test_pinned_announcements_go_first(app, client):
    login(client)
    pinned_id = _create_at(app, client, title="Закреплённое",
                           published_at=dt.datetime(2030, 3, 1, 12, 0), pinned=True)
    new_id = _create_at(app, client, title="Новое",
                        published_at=dt.datetime(2030, 2, 1, 12, 0))
    old_id = _create_at(app, client, title="Старое",
                        published_at=dt.datetime(2030, 1, 1, 12, 0))

    ids = [a["id"] for a in _items(client)]
    assert ids[0] == pinned_id
    assert ids.index(pinned_id) < ids.index(new_id) < ids.index(old_id)

    by_id = {a["id"]: a for a in _items(client)}
    assert by_id[pinned_id]["isPinned"] is True
    assert by_id[new_id]["isPinned"] is False
    assert by_id[new_id]["isRead"] is False

    # постраничная выдача — тот же порядок
    paged = _items(client, page=1, perPage=50)
    assert [a["id"] for a in paged][0] == pinned_id

    # старый режим выдачи с параметром limit работает
    limited = _items(client, limit=3)
    assert len(limited) == 3
    assert limited[0]["id"] == pinned_id


def test_announcement_pin_toggle(client):
    login(client)
    aid = _create(client, title="Закрепить", pinned=True)
    by_id = {a["id"]: a for a in _items(client)}
    assert by_id[aid]["isPinned"] is True

    res = client.patch(f"/api/announcements/{aid}", json={"isPinned": False})
    assert res.status_code == 204
    by_id = {a["id"]: a for a in _items(client)}
    assert by_id[aid]["isPinned"] is False

    res = client.patch(f"/api/announcements/{aid}", json={"isPinned": True})
    assert res.status_code == 204
    by_id = {a["id"]: a for a in _items(client)}
    assert by_id[aid]["isPinned"] is True


def test_mark_announcement_read_is_idempotent(app, client):
    login(client)
    aid = _create(client, title="Прочитать меня")

    res = client.post(f"/api/announcements/{aid}/read")
    assert res.status_code == 200
    assert res.get_json() == {"ok": True}

    res = client.post(f"/api/announcements/{aid}/read")
    assert res.status_code == 200
    assert res.get_json() == {"ok": True}

    with app.app_context():
        marks = AnnouncementRead.query.filter_by(announcement_id=aid).all()
    assert len(marks) == 1

    by_id = {a["id"]: a for a in _items(client)}
    assert by_id[aid]["isRead"] is True


def test_read_of_unknown_announcement_returns_404(client):
    login(client)
    res = client.post("/api/announcements/999999/read")
    assert res.status_code == 404
    assert res.get_json()["error"] == "not_found"


def test_unread_count_and_read_all(app, client):
    login(client)
    first = _create(client, title="Первое")
    second = _create(client, title="Второе")

    res = client.get("/api/announcements/unread-count")
    assert res.status_code == 200
    total = res.get_json()["count"]
    assert total >= 2

    res = client.post("/api/announcements/read-all")
    assert res.status_code == 200
    assert res.get_json()["marked"] == total

    assert client.get("/api/announcements/unread-count").get_json()["count"] == 0
    # повторный вызов ничего не помечает
    assert client.post("/api/announcements/read-all").get_json()["marked"] == 0

    by_id = {a["id"]: a for a in _items(client)}
    assert by_id[first]["isRead"] is True
    assert by_id[second]["isRead"] is True


def test_unread_filter(client):
    login(client)
    aid = _create(client, title="Непрочитанное")

    ids = [a["id"] for a in _items(client, unread=1)]
    assert aid in ids

    assert client.post(f"/api/announcements/{aid}/read").status_code == 200
    ids = [a["id"] for a in _items(client, unread=1)]
    assert aid not in ids


def test_delete_announcement_removes_read_marks(app, client):
    login(client)
    aid = _create(client, title="Удаляемое")
    assert client.post(f"/api/announcements/{aid}/read").status_code == 200

    with app.app_context():
        assert AnnouncementRead.query.filter_by(announcement_id=aid).count() == 1

    res = client.delete(f"/api/announcements/{aid}")
    assert res.status_code == 204

    with app.app_context():
        assert AnnouncementRead.query.filter_by(announcement_id=aid).count() == 0
        assert db.session.get(Announcement, aid) is None


def test_announcements_write_requires_capability(app, client):
    with app.app_context():
        make_user("plain160ann")
        make_user("editor160ann", capabilities=["news.manage"])

    login(client, "plain160ann", "user123")
    assert client.post("/api/announcements", json={"title": "Попытка"}).status_code == 403
    assert client.patch("/api/announcements/1", json={"title": "Правка"}).status_code == 403
    assert client.delete("/api/announcements/1").status_code == 403

    login(client, "editor160ann", "user123")
    res = client.post("/api/announcements", json={"title": "Извещение", "body": "Текст"})
    assert res.status_code == 201
    aid = res.get_json()["id"]
    assert client.patch(f"/api/announcements/{aid}",
                        json={"isPinned": True}).status_code == 204
    assert client.delete(f"/api/announcements/{aid}").status_code == 204


def test_admin_keeps_announcements_access(client):
    login(client)
    assert client.post("/api/announcements",
                       json={"title": "От администратора"}).status_code == 201


def test_publication_notification_links_to_announcements(app, client):
    """Уведомление о публикации ведёт в раздел извещений портала."""
    login(client)
    _create(client, title="Со ссылкой на раздел")
    with app.app_context():
        notes = (Notification.query
                 .filter_by(type="news.published")
                 .order_by(Notification.id.desc()).all())
    assert notes
    assert notes[0].title == "Со ссылкой на раздел"
    assert notes[0].link == "/announcements"

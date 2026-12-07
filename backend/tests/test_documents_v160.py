"""Тесты библиотеки документов: архив, описание и права (release 1.6.0).

Проверяем:
  * архивирование и восстановление документа: ответ 200 с полным payload,
    события аудита documents.archived / documents.restored;
  * отбор архивных документов (?archived=1) и сохранение поиска и фильтра
    по категории в обоих режимах;
  * права на запись по полномочию documents.manage: 403 без полномочия,
    201/200 с полномочием, администратору доступно всё;
  * описание документа при загрузке (multipart) и при правке, обрезка
    до 2000 символов;
  * выгрузку CSV: только действующие документы, колонка «Описание»;
  * 404 на архивирование и восстановление несуществующего документа.
"""

import io

from conftest import login, make_user

from app.models import AuditEvent


def _upload(client, *, title="Документ", filename="документ.txt",
            content="Содержимое документа", category="", description=""):
    """Загрузка документа через API (multipart)."""
    data = {
        "file": (io.BytesIO(content.encode("utf-8")), filename),
        "title": title,
        "category": category,
        "description": description,
    }
    return client.post("/api/documents", data=data,
                       content_type="multipart/form-data")


def _ids(client, **params):
    res = client.get("/api/documents", query_string=params)
    assert res.status_code == 200
    return [d["id"] for d in res.get_json()["items"]]


def test_document_archive_and_restore(app, client):
    login(client)
    res = _upload(client, title="Регламент", filename="reglament.txt")
    assert res.status_code == 201
    doc = res.get_json()
    doc_id = doc["id"]
    assert doc["archived"] is False
    assert doc["archivedAt"] is None

    res = client.post(f"/api/documents/{doc_id}/archive")
    assert res.status_code == 200
    archived = res.get_json()
    assert archived["id"] == doc_id
    assert archived["archived"] is True
    assert archived["archivedAt"]

    # из обычного списка документ исчез, в архиве — виден
    assert doc_id not in _ids(client)
    assert _ids(client, archived=1) == [doc_id]

    res = client.post(f"/api/documents/{doc_id}/restore")
    assert res.status_code == 200
    restored = res.get_json()
    assert restored["archived"] is False
    assert restored["archivedAt"] is None
    assert doc_id in _ids(client)

    with app.app_context():
        actions = [e.action for e in AuditEvent.query.all()]
    assert "documents.archived" in actions
    assert "documents.restored" in actions


def test_archive_and_restore_are_idempotent(app, client):
    login(client)
    doc_id = _upload(client, title="Приказ").get_json()["id"]

    first = client.post(f"/api/documents/{doc_id}/archive").get_json()
    second = client.post(f"/api/documents/{doc_id}/archive").get_json()
    assert first["archivedAt"] == second["archivedAt"]

    client.post(f"/api/documents/{doc_id}/restore")
    third = client.post(f"/api/documents/{doc_id}/restore").get_json()
    assert third["archived"] is False
    assert third["archivedAt"] is None


def test_archived_filter_keeps_search_and_category(client):
    login(client)
    first = _upload(client, title="Регламент", category="Общие",
                    filename="first.txt").get_json()
    second = _upload(client, title="Приказ", category="Общие",
                     filename="second.txt").get_json()
    client.post(f"/api/documents/{second['id']}/archive")

    # поиск работает в обоих режимах
    assert _ids(client, q="Регламент") == [first["id"]]
    assert _ids(client, q="Приказ") == []
    assert _ids(client, q="Приказ", archived=1) == [second["id"]]

    # фильтр по категории сохраняется
    assert _ids(client, category="Общие") == [first["id"]]
    assert _ids(client, category="Общие", archived=1) == [second["id"]]


def test_documents_write_requires_capability(app, client):
    with app.app_context():
        make_user("plain160")
        make_user("manager160", capabilities=["documents.manage"])

    login(client, "plain160", "user123")
    assert _upload(client, title="Попытка").status_code == 403
    assert client.patch("/api/documents/1", json={"title": "Правка"}).status_code == 403
    assert client.delete("/api/documents/1").status_code == 403
    assert client.post("/api/documents/1/archive").status_code == 403
    assert client.post("/api/documents/1/restore").status_code == 403

    login(client, "manager160", "user123")
    res = _upload(client, title="Регламент")
    assert res.status_code == 201
    doc_id = res.get_json()["id"]
    assert client.patch(f"/api/documents/{doc_id}",
                        json={"title": "Правка"}).status_code == 200
    assert client.post(f"/api/documents/{doc_id}/archive").status_code == 200
    assert client.post(f"/api/documents/{doc_id}/restore").status_code == 200
    assert client.delete(f"/api/documents/{doc_id}").status_code == 204


def test_admin_keeps_documents_access(app, client):
    login(client)
    res = _upload(client, title="Регламент")
    assert res.status_code == 201
    doc_id = res.get_json()["id"]
    assert client.post(f"/api/documents/{doc_id}/archive").status_code == 200


def test_document_description_on_upload_and_patch(client):
    login(client)
    res = _upload(client, title="С прочтением", description="Краткое описание файла")
    assert res.status_code == 201
    doc = res.get_json()
    assert doc["description"] == "Краткое описание файла"
    doc_id = doc["id"]

    res = client.patch(f"/api/documents/{doc_id}", json={"description": "Новое описание"})
    assert res.status_code == 200
    assert res.get_json()["description"] == "Новое описание"

    # описание обрезается до 2000 символов
    res = client.patch(f"/api/documents/{doc_id}", json={"description": "я" * 2500})
    assert res.status_code == 200
    assert res.get_json()["description"] == "я" * 2000

    # пустое описание очищает поле
    res = client.patch(f"/api/documents/{doc_id}", json={"description": "  "})
    assert res.get_json()["description"] == ""


def test_document_export_only_active_with_description(client):
    login(client)
    active = _upload(client, title="Действующий документ", filename="active.txt",
                     description="Описание файла").get_json()
    archived = _upload(client, title="Архивный документ", filename="archived.txt").get_json()
    client.post(f"/api/documents/{archived['id']}/archive")

    res = client.get("/api/documents/export")
    assert res.status_code == 200
    text = res.data.decode("utf-8-sig")
    assert "Название" in text and "Описание" in text
    assert "Действующий документ" in text
    assert "Описание файла" in text
    assert "Архивный документ" not in text
    assert active["id"] > 0


def test_archive_unknown_document_returns_404(client):
    login(client)
    res = client.post("/api/documents/999999/archive")
    assert res.status_code == 404
    assert res.get_json()["error"] == "not_found"
    res = client.post("/api/documents/999999/restore")
    assert res.status_code == 404

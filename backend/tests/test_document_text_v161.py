"""Поиск по содержимому вложений (release 1.6.1).

Проверяем:
  * извлечение текста из txt, docx, pptx, odt, xlsx, rtf, pdf и отказ от
    неподдерживаемых форматов (zip);
  * индексатор: статусы ok / empty / unsupported / error, обрезка текста по
    MAX_CHARS, повторный вызов обновляет запись, а не создаёт вторую;
  * список документов: scope=content находит документ по слову из содержимого
    и не находит по слову только из названия, scope=all находит и то и другое,
    видимость соблюдается;
  * состояние индекса (/api/documents/text-index): 403 без полномочия,
    200 с полномочием;
  * глобальный поиск находит файл по содержимому.
"""

import io
import zipfile
from xml.sax.saxutils import escape

from conftest import login, make_user

from app.extensions import db
from app.models import DocumentFile, DocumentText
from app.services import document_service
from app.services.document_text_index import index_document, normalize_for_index
from app.services.text_extract import MAX_CHARS, extract_text


# --- Подготовка содержимого файлов ---------------------------------------


def _txt_bytes(text="Текст документа"):
    return text.encode("utf-8")


def _docx_bytes(text="Текст документа"):
    """Минимальный docx: один абзац с текстом."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>" + escape(text) + "</w:t></w:r></w:p></w:body>"
        "</w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def _pptx_bytes(text="Текст слайда"):
    """Минимальный pptx: один слайд с текстом."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
        ' xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>" + escape(text)
        + "</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", xml)
    return buffer.getvalue()


def _odt_bytes(text="Текст документа"):
    """Минимальный odt: два абзаца."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content'
        ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        "<office:body><office:text><text:p>" + escape(text)
        + "</text:p><text:p>Второй абзац</text:p></office:text></office:body>"
        "</office:document-content>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("content.xml", xml)
    return buffer.getvalue()


def _xlsx_bytes():
    """Минимальный xlsx: одна таблица со значениями."""
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Договор", "Поставщик"])
    sheet.append(["Поставка", "ООО Ромашка"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _pdf_bytes(text="Hello PDF"):
    """Минимальный одностраничный PDF с текстом (с корректным xref)."""
    stream = f"BT /F1 18 Tf 30 100 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    header = b"%PDF-1.4\n"
    body = bytearray()
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(header) + len(body))
        body += str(number).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
    xref_offset = len(header) + len(body)
    size = len(objects) + 1
    xref = f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        xref += f"{offset:010d} 00000 n \n".encode()
    trailer = (f"trailer\n<< /Size {size} /Root 1 0 R >>\n"
               f"startxref\n{xref_offset}\n%%EOF\n").encode()
    return bytes(header) + bytes(body) + xref + trailer


def _zip_bytes():
    """Обычный zip — текст из него не извлекается."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("note.txt", "внутри архива")
    return buffer.getvalue()


# --- Извлечение текста ----------------------------------------------------


def test_extract_text_formats():
    text, extractor = extract_text("документ.txt", _txt_bytes("Привет, мир"))
    assert extractor == "txt"
    assert "Привет, мир" in text

    text, extractor = extract_text("документ.docx", _docx_bytes("Текст документа"))
    assert extractor == "docx"
    assert "Текст документа" in text

    text, extractor = extract_text("презентация.pptx", _pptx_bytes("Текст слайда"))
    assert extractor == "pptx"
    assert "Текст слайда" in text

    text, extractor = extract_text("документ.odt", _odt_bytes("Текст документа"))
    assert extractor == "odt"
    assert "Текст документа" in text
    assert "Второй абзац" in text

    text, extractor = extract_text("таблица.xlsx", _xlsx_bytes())
    assert extractor == "xlsx"
    assert "Поставка" in text and "ООО Ромашка" in text

    text, extractor = extract_text("договор.pdf", _pdf_bytes("Hello PDF"))
    assert extractor == "pdf"
    assert "Hello" in text

    text, extractor = extract_text("письмо.rtf", rb"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}"
                                             rb"\f0\fs24 Contract word here}")
    assert extractor == "rtf"
    assert "Contract word here" in text


def test_extract_text_unsupported_formats():
    # zip, картинки и неизвестные расширения текста не содержат
    assert extract_text("архив.zip", _zip_bytes()) == ("", "none")
    assert extract_text("картинка.png", b"\x89PNG\r\n") == ("", "none")
    assert extract_text("без_расширения", "просто текст".encode("utf-8")) == ("", "none")


def test_extract_text_txt_encodings():
    # cp1251 и utf-16 читаются без ошибок
    text, _ = extract_text("a.txt", "Привет".encode("cp1251"))
    assert "Привет" in text
    text, _ = extract_text("b.txt", "Привет".encode("utf-16"))
    assert "Привет" in text


def test_normalize_for_index():
    assert normalize_for_index("Ёлка  в  лесу") == "елка в лесу"


# --- Индексатор -----------------------------------------------------------


def _upload(client, *, title="Документ", filename="документ.txt",
            content="Содержимое документа", category="", description=""):
    """Загрузка документа через API (multipart)."""
    if isinstance(content, str):
        content = content.encode("utf-8")
    data = {
        "file": (io.BytesIO(content), filename),
        "title": title,
        "category": category,
        "description": description,
    }
    return client.post("/api/documents", data=data,
                       content_type="multipart/form-data")


def _record(app, file_id):
    with app.app_context():
        return DocumentText.query.filter_by(file_id=file_id).one()


def test_index_document_statuses(app, client):
    login(client)
    ok_doc = _upload(client, title="С текстом", filename="ok.txt",
                     content="В файле есть слово").get_json()
    empty_doc = _upload(client, title="Пустой", filename="empty.txt",
                        content="   ").get_json()
    zip_doc = _upload(client, title="Архив", filename="files.zip",
                      content=_zip_bytes()).get_json()
    broken_doc = _upload(client, title="Битый", filename="broken.pdf",
                         content="это не pdf".encode("utf-8")).get_json()

    ok = _record(app, ok_doc["id"])
    assert ok.status == "ok"
    assert ok.extractor == "txt"
    assert ok.char_count == len(ok.text_norm) > 0
    assert "слово" in ok.text_norm
    assert ok.error is None

    empty = _record(app, empty_doc["id"])
    assert empty.status == "empty"
    assert empty.text_norm == ""
    assert empty.char_count == 0

    unsupported = _record(app, zip_doc["id"])
    assert unsupported.status == "unsupported"
    assert unsupported.extractor == "none"
    assert unsupported.text_norm == ""

    broken = _record(app, broken_doc["id"])
    assert broken.status == "error"
    assert broken.text_norm == ""
    assert broken.error
    assert len(broken.error) <= 255


def test_index_document_truncates_long_text(app, client):
    login(client)
    doc = _upload(client, title="Длинный", filename="long.txt",
                  content="я" * (MAX_CHARS + 1000)).get_json()
    record = _record(app, doc["id"])
    assert record.status == "ok"
    assert record.char_count == MAX_CHARS
    assert len(record.text_norm) == MAX_CHARS


def test_index_document_updates_existing_record(app, client):
    login(client)
    doc = _upload(client, title="Документ", filename="doc.txt",
                  content="Содержимое").get_json()
    first = _record(app, doc["id"])

    with app.app_context():
        stored = db.session.get(DocumentFile, doc["id"])
        index_document(stored, force=True)
        db.session.commit()

    with app.app_context():
        rows = DocumentText.query.filter_by(file_id=doc["id"]).all()
        assert len(rows) == 1
        assert rows[0].id == first.id
        assert rows[0].text_norm == first.text_norm


def test_index_missing_reports_summary(app, client):
    login(client)
    _upload(client, title="Первый", filename="one.txt", content="Первый документ")
    _upload(client, title="Второй", filename="two.zip", content=_zip_bytes())

    from app.services import document_text_index

    with app.app_context():
        summary = document_text_index.index_missing(force=True)
        db.session.commit()
    assert summary["total"] == 2
    assert summary["indexed"] == 2
    assert summary["ok"] == 1
    assert summary["unsupported"] == 1
    assert summary["error"] == 0


def test_upload_survives_broken_content(client):
    """Сбой извлечения не должен ломать загрузку документа."""
    login(client)
    res = _upload(client, title="Битый pdf", filename="broken.pdf",
                  content="не pdf".encode("utf-8"))
    assert res.status_code == 201
    assert res.get_json()["id"] > 0


# --- API списка документов ------------------------------------------------


def _ids(client, **params):
    res = client.get("/api/documents", query_string=params)
    assert res.status_code == 200
    return [d["id"] for d in res.get_json()["items"]]


def test_documents_scope_content_and_all(client):
    login(client)
    doc = _upload(client, title="Регламент", filename="reglament.txt",
                  content="внутри файла встречается слово маркер").get_json()

    # поиск по названию (по умолчанию) — поведение прежнее
    assert _ids(client, q="Регламент") == [doc["id"]]
    assert _ids(client, scope="title", q="Регламент") == [doc["id"]]

    # поиск по содержимому: слово из файла находит, слово из названия — нет
    assert _ids(client, scope="content", q="маркер") == [doc["id"]]
    assert _ids(client, scope="content", q="Регламент") == []

    # поиск везде: и то и другое
    assert _ids(client, scope="all", q="маркер") == [doc["id"]]
    assert _ids(client, scope="all", q="Регламент") == [doc["id"]]


def test_documents_scope_content_returns_matched_in_and_snippet(client):
    login(client)
    _upload(client, title="Регламент", filename="reglament.txt",
            content="внутри файла встречается слово маркер и ещё текст")

    res = client.get("/api/documents", query_string={"scope": "content", "q": "маркер"})
    assert res.status_code == 200
    item = res.get_json()["items"][0]
    assert "content" in item["matchedIn"]
    assert item["snippet"]
    assert "маркер" in item["snippet"]

    res = client.get("/api/documents", query_string={"scope": "title", "q": "Регламент"})
    item = res.get_json()["items"][0]
    assert item["matchedIn"] == ["title"]
    assert item["snippet"] is None


def test_documents_scope_content_respects_visibility(app, client):
    """Файл чужой фокус-группы не попадает в выдачу по содержимому."""
    from app.models import Department, Employee, PolicyDocument

    with app.app_context():
        dept = Department(name="Секретный отдел")
        db.session.add(dept)
        db.session.flush()
        emp = Employee(full_name="Секретов С. С.", department_id=dept.id)
        db.session.add(emp)
        db.session.flush()
        policy = PolicyDocument(doc_type="Положение", title="Секретное положение",
                                focus_groups="Секретный отдел")
        db.session.add(policy)
        db.session.flush()
        make_user("outsider161")
        secret = document_service.save_document(
            title="Секретный файл", file_name="secret.txt",
            content="внутри файла встречается слово маркер".encode("utf-8"),
            policy_id=policy.id)
        db.session.commit()
        secret_id = secret.id

    login(client)
    assert secret_id in _ids(client, scope="content", q="маркер")

    login(client, "outsider161", "user123")
    assert _ids(client, scope="content", q="маркер") == []
    assert _ids(client, scope="all", q="маркер") == []


def test_text_index_status_requires_capability(app, client):
    with app.app_context():
        make_user("plain161")
        make_user("manager161", capabilities=["documents.manage"])

    login(client, "plain161", "user123")
    assert client.get("/api/documents/text-index").status_code == 403

    login(client, "manager161", "user123")
    res = client.get("/api/documents/text-index")
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["total"] >= 0
    assert payload["indexed"] >= 0
    assert set(payload["byStatus"]) == {"ok", "empty", "unsupported", "error"}


def test_text_index_status_counts_documents(app, client):
    login(client)
    _upload(client, title="Первый", filename="one.txt", content="Первый документ")
    _upload(client, title="Второй", filename="two.zip", content=_zip_bytes())

    res = client.get("/api/documents/text-index")
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["total"] == 2
    assert payload["indexed"] == 2
    assert payload["byStatus"]["ok"] == 1
    assert payload["byStatus"]["unsupported"] == 1
    assert payload["lastIndexedAt"]


# --- Глобальный поиск -----------------------------------------------------


def test_global_search_finds_file_by_content(client):
    login(client)
    doc = _upload(client, title="Регламент", filename="reglament.txt",
                  content="внутри файла встречается слово маркер").get_json()

    res = client.get("/api/search", query_string={"q": "маркер"})
    assert res.status_code == 200
    files = res.get_json()["files"]
    assert [f["id"] for f in files] == [doc["id"]]
    assert "content" in files[0]["matchedIn"]
    assert files[0]["snippet"]
    assert "маркер" in files[0]["snippet"]

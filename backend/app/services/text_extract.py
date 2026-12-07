"""Извлечение текста из вложений: чистые функции без Flask и без БД.

Задача модуля — превратить содержимое файла в обычный текст, по которому
ищет портал. Здесь нет ни запросов к базе, ни Flask: любой вызывающий код
(индексатор, скрипты, тесты) работает с этими функциями как с чёрным ящиком
«имя файла + байты → (текст, способ извлечения)».

Поддерживаемые форматы:
  * txt — декодирование utf-8 / cp1251 / utf-16;
  * docx, pptx, odt — это zip с XML: текст достаётся без сторонних библиотек
    (zipfile + xml.etree.ElementTree);
  * xlsx — openpyxl в режиме read_only, значения ячеек;
  * rtf — снятие управляющих слов и фигурных скобок;
  * pdf — pypdf;
  * doc, xls, ppt — конвертация LibreOffice в текст.

Остальные форматы (zip, картинки, неизвестное расширение) текста не содержат:
для них возвращается ("", "none") — индекс помечает такой документ как
«не индексируется».
"""

import codecs
import io
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

# Предел длины извлечённого текста: длинные документы обрезаются, в индекс
# попадает не больше MAX_CHARS символов.
MAX_CHARS = 400_000

# Таймаут конвертации LibreOffice — как в preview_service.
OFFICE_TIMEOUT_SECONDS = 90

# Запасные фильтры экспорта в текст: обычный «Text» годен только для
# текстовых документов — таблицы и презентации им не выгружаются.
OFFICE_TEXT_FILTERS = {
    "xls": "Text - txt - csv (StarCalc)",
    "ppt": "Text (encoded)",
}

# Экранированные символы RTF: \'hh (код в текущей кодировке) и \uN (unicode).
_RTF_HEX = re.compile(r"\\'([0-9a-fA-F]{2})")
_RTF_UNICODE = re.compile(r"\\u(-?\d+)\s?")
# Управляющие слова RTF: \word, \word-12, \word12 и один пробел после них.
_RTF_CONTROL = re.compile(r"\\[a-zA-Z]+-?\d* ?")
# Видимые экранированные символы: \{ \} \\
_RTF_ESCAPED = re.compile(r"\\([{}\\])")

# Номер слайда презентации — для правильного порядка слайдов.
_SLIDE_NUMBER = re.compile(r"slide(\d+)\.xml$")


def _ext(file_name: str) -> str:
    """Расширение файла в нижнем регистре (без точки)."""
    return file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""


def _decode_text(content: bytes) -> str:
    """Декодирование текстового файла: utf-8, cp1251, utf-16.

    Порядок пробуем по убыванию вероятности: сначала utf-8, затем
    однобайтовая cp1251 (в ней живёт большинство выгрузок), затем utf-16.
    Файл с BOM utf-16 читается сразу — без BOM однобайтовая кодировка
    «съела» бы его без ошибок.
    """
    if content.startswith(codecs.BOM_UTF16_LE) or content.startswith(codecs.BOM_UTF16_BE):
        try:
            return content.decode("utf-16").lstrip("\ufeff")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8", "cp1251"):
        try:
            return content.decode(encoding).lstrip("\ufeff")
        except UnicodeDecodeError:
            continue
    try:
        return content.decode("utf-16").lstrip("\ufeff")
    except UnicodeDecodeError:
        # последний вариант — не теряем ни одного байта
        return content.decode("utf-8", errors="ignore").lstrip("\ufeff")


def _local_name(tag: str) -> str:
    """Имя элемента XML без пространства имён ({ns}tag → tag)."""
    return tag.rsplit("}", 1)[-1]


def _walk_xml(elem, text_tags: set[str], block_tags: dict[str, str],
              parts: list[str]) -> None:
    """Собирает текст из XML: узлы text_tags дают текст, block_tags — перенос.

    Обход в порядке документа: сначала содержимое элемента, потом его
    собственный перенос строки — иначе абзац начинался бы с новой строки.
    """
    name = _local_name(elem.tag)
    if name in text_tags:
        parts.append(elem.text or "")
        return
    for child in elem:
        _walk_xml(child, text_tags, block_tags, parts)
    if name in block_tags:
        parts.append(block_tags[name])


def _extract_docx(content: bytes) -> str:
    """Текст документа Word: word/document.xml, абзацы — отдельными строками."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        data = archive.read("word/document.xml")
    root = ET.fromstring(data)
    parts: list[str] = []
    _walk_xml(root, {"t"}, {"p": "\n", "br": "\n", "cr": "\n", "tab": " "}, parts)
    return "".join(parts)


def _extract_pptx(content: bytes) -> str:
    """Текст презентации: текст всех слайдов по порядку номеров."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = sorted(
            (name for name in archive.namelist()
             if name.startswith("ppt/slides/slide") and name.endswith(".xml")),
            key=lambda name: int(_SLIDE_NUMBER.search(name).group(1))
            if _SLIDE_NUMBER.search(name) else 0,
        )
        chunks = []
        for name in names:
            root = ET.fromstring(archive.read(name))
            parts: list[str] = []
            _walk_xml(root, {"t"}, {"p": "\n", "br": "\n"}, parts)
            chunks.append("".join(parts))
    return "\n".join(chunks)


def _odt_text(elem) -> str:
    """Текст узла ODF: text:span и text:s (пробел) учитываются."""
    parts: list[str] = []
    if elem.text:
        parts.append(elem.text)
    for child in elem:
        name = _local_name(child.tag)
        if name in ("s", "tab"):
            parts.append(" ")
        elif name == "line-break":
            parts.append("\n")
        else:
            parts.append(_odt_text(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _extract_odt(content: bytes) -> str:
    """Текст документа OpenDocument: content.xml, абзацы и заголовки."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        data = archive.read("content.xml")
    root = ET.fromstring(data)
    lines = []
    for elem in root.iter():
        if _local_name(elem.tag) in ("p", "h"):
            chunk = _odt_text(elem).strip()
            if chunk:
                lines.append(chunk)
    return "\n".join(lines)


def _extract_xlsx(content: bytes) -> str:
    """Текст таблицы Excel: значения ячеек строки через запятую."""
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        rows = []
        for sheet in book.worksheets:
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if value is None else str(value) for value in row]
                if any(cells):
                    rows.append(", ".join(cells))
        return "\n".join(rows)
    finally:
        book.close()


def _extract_rtf(content: bytes) -> str:
    """Текст из RTF: снимаем управляющие слова, скобки и экранирование.

    Управляющие свойства форматирования текста не несут, поэтому остаётся
    только видимый текст. Простая реализация: подходит для поиска по
    содержимому, но не сохраняет исходное оформление.
    """
    text = content.decode("latin-1", errors="ignore")
    text = _RTF_HEX.sub(lambda match: chr(int(match.group(1), 16)), text)
    text = _RTF_UNICODE.sub(lambda match: chr(int(match.group(1)) % 65536), text)
    text = _RTF_ESCAPED.sub(r"\1", text)
    text = _RTF_CONTROL.sub(" ", text)
    # фигурные скобки — границы групп, текста не несут
    text = text.replace("{", " ").replace("}", " ")
    return text


def _extract_pdf(content: bytes) -> str:
    """Текст PDF: pypdf читает все страницы.

    Ошибки разбора не гасятся: их ловит индексатор и записывает в
    документ статус «error».
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    pages = []
    for page in reader.pages:
        pages.append(page.extract_text() or "")
    return "\n".join(pages)


def _extract_office(file_name: str, content: bytes) -> str:
    """Конвертация legacy-форматов (.doc/.xls/.ppt) в текст через LibreOffice.

    LibreOffice есть в образе бэкенда (см. preview_service). Конвертация
    идёт в текст, результат читается из временного каталога.
    """
    ext = _ext(file_name)
    with tempfile.TemporaryDirectory(prefix="text-extract-") as tmp:
        source = os.path.join(tmp, f"source.{ext}")
        with open(source, "wb") as fh:
            fh.write(content)
        # отдельный профиль LibreOffice: не мешает уже запущенному soffice
        profile = os.path.join(tmp, "lo-profile")
        result = os.path.join(tmp, "source.txt")
        filters = ["Text"]
        if ext in OFFICE_TEXT_FILTERS:
            filters.append(OFFICE_TEXT_FILTERS[ext])
        for text_filter in filters:
            if os.path.isfile(result):
                break
            try:
                subprocess.run(
                    ["soffice", "--headless", "--nologo", "--nolockcheck",
                     f"-env:UserInstallation=file://{profile}",
                     "--convert-to", f"txt:{text_filter}", "--outdir", tmp, source],
                    check=True, capture_output=True, timeout=OFFICE_TIMEOUT_SECONDS)
            except FileNotFoundError as exc:
                raise RuntimeError("LibreOffice недоступен на сервере") from exc
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(
                    f"Конвертация {file_name} не уложилась в {OFFICE_TIMEOUT_SECONDS} с"
                ) from exc
            except subprocess.CalledProcessError:
                # фильтр не подошёл — пробуем следующий
                continue
        if not os.path.isfile(result):
            raise RuntimeError(f"LibreOffice не создал текстовый файл для {file_name}")
        with open(result, "rb") as fh:
            data = fh.read()
    return _decode_text(data)


def extract_text(file_name: str, content: bytes) -> tuple[str, str]:
    """Текст содержимого файла и способ его извлечения.

    Возвращает пару (текст, extractor), где extractor — txt | docx | pptx |
    odt | xlsx | rtf | pdf | office | none. Для неподдерживаемых форматов
    (zip, картинки, неизвестное расширение) текст пустой, extractor = none.
    Ошибки разбора (битый pdf, не-zip вместо docx) поднимаются наружу —
    ловит их индексатор.
    """
    ext = _ext(file_name)
    if ext == "txt":
        return _decode_text(content)[:MAX_CHARS], "txt"
    if ext == "docx":
        return _extract_docx(content)[:MAX_CHARS], "docx"
    if ext == "pptx":
        return _extract_pptx(content)[:MAX_CHARS], "pptx"
    if ext == "odt":
        return _extract_odt(content)[:MAX_CHARS], "odt"
    if ext == "xlsx":
        return _extract_xlsx(content)[:MAX_CHARS], "xlsx"
    if ext == "rtf":
        return _extract_rtf(content)[:MAX_CHARS], "rtf"
    if ext == "pdf":
        return _extract_pdf(content)[:MAX_CHARS], "pdf"
    if ext in ("doc", "xls", "ppt"):
        return _extract_office(file_name, content)[:MAX_CHARS], "office"
    # zip, картинки и прочие форматы текста не содержат
    return "", "none"

"""Импорт журнала корреспонденции: сопоставление записей источника.

Регрессия: на старом портале под одним рег. номером зарегистрированы
разные письма (два запроса КТП от одного контрагента). Сопоставление
по (направление, рег. номер) схлопывало письма — часть журнала
терялась. Ключ идемпотентности — идентификатор элемента источника.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.import_correspondence import _match_existing, _source_rows  # noqa: E402


def _row(source_id, reg_number, correspondent, subject="тема", date="2026-01-15"):
    return (
        f"<z:row ows_ID='{source_id}' "
        f"ows_Title='{correspondent}' "
        f"ows__x0420__x0435__x0433__x002e__x21='{reg_number}.000000000000' "
        f"ows__x0414__x0430__x0442__x0430__x001='{date} 00:00:00' "
        f"ows__x0421__x043e__x0434__x0435__x04='{subject}' "
        f"ows__x0414__x0430__x0442__x0430__x000='{date} 00:00:00' />"
    )


def _xml(rows):
    return ("<?xml version=\"1.0\"?><root>" + "".join(rows) + "</root>")


def _write(tmp_path, name, rows):
    path = tmp_path / name
    path.write_text(_xml(rows), encoding="utf-8")
    return str(path)


class _Rec:
    """Запись портала (без БД) для проверки сопоставления."""

    def __init__(self, source_id, reg_number, correspondent, reg_date):
        self.source_id = source_id
        self.reg_number = reg_number
        self.correspondent = correspondent
        self.reg_date = reg_date


def test_duplicate_reg_number_keeps_both_letters(tmp_path):
    """Два разных письма с одним рег. номером — два разных сотрудника."""
    path = _write(tmp_path, "in.xml", [
        _row("101", "395", "АО «РЭП»", "О запросе ТКП"),
        _row("102", "395", "АО «РЭП»", "О запросе технико-коммерческого предложения"),
    ])
    source = _source_rows(path, "incoming")
    assert len(source) == 2
    assert {row["source_id"] for row in source} == {"101", "102"}

    # в портале уже лежит одно из этих писем (без source_id)
    existing = [_Rec(None, "395", "АО «РЭП»", source[0]["reg_date"])]
    matched = _match_existing(source, existing)
    assert len(matched) == 1, "оба письма должны найти пару"
    assert len(set(map(id, matched.values()))) == 1, "одна запись не должна достаться двум письмам"


def test_existing_with_source_id_matches_directly(tmp_path):
    path = _write(tmp_path, "in.xml", [_row("101", "395", "АО «РЭП»")])
    source = _source_rows(path, "incoming")
    existing = [_Rec("101", "395", "АО «РЭП»", source[0]["reg_date"])]
    matched = _match_existing(source, existing)
    assert matched["101"] is existing[0]


def test_unmatched_source_row_is_new(tmp_path):
    path = _write(tmp_path, "in.xml", [_row("101", "395", "АО «РЭП»")])
    source = _source_rows(path, "incoming")
    matched = _match_existing(source, [])
    assert matched == {}


def test_same_reg_number_different_correspondent(tmp_path):
    """Одинаковый номер у разных контрагентов — разные письма."""
    path = _write(tmp_path, "in.xml", [
        _row("101", "381", "Транснефть, ПАО"),
        _row("102", "381", "РусГидро, ПАО"),
    ])
    source = _source_rows(path, "incoming")
    existing = [_Rec(None, "381", "Транснефть, ПАО", source[0]["reg_date"])]
    matched = _match_existing(source, existing)
    assert len(matched) == 1
    assert matched["101"] is existing[0], "письмо с тем же контрагентом должно совпасть"


def test_row_without_reg_number_is_kept_as_bez_nomer(tmp_path):
    """Письмо без рег. номера не теряется — помечается «б/н»."""
    path = _write(tmp_path, "in.xml", [
        "<z:row ows_ID='1' ows_Title='Контрагент' "
        "ows__x0420__x0435__x0433__x002e__x21='0.000000000000' "
        "ows__x0414__x0430__x0442__x0430__x001='2026-01-15 00:00:00' />",
    ])
    source = _source_rows(path, "incoming")
    assert len(source) == 1
    assert source[0]["reg_number"] == "б/н"


def test_row_without_date_is_skipped(tmp_path):
    path = _write(tmp_path, "in.xml", [
        "<z:row ows_ID='1' ows_Title='Контрагент' "
        "ows__x0420__x0435__x0433__x002e__x21='7.000000000000' />",
    ])
    assert _source_rows(path, "incoming") == []


def test_names_are_normalized(tmp_path):
    """Имя с комбинируемым знаком ударения приводится к обычному виду."""
    path = tmp_path / "in.xml"
    path.write_text(
        "<?xml version=\"1.0\"?><root><z:row ows_ID='1' "
        "ows_Title='Иванов&#x030C; Иван' "
        "ows__x0420__x0435__x0433__x002e__x21='7.000000000000' "
        "ows__x0414__x0430__x0442__x0430__x001='2026-01-15 00:00:00' /></root>",
        encoding="utf-8")
    source = _source_rows(str(path), "incoming")
    assert source[0]["correspondent"] == "Иванов Иван"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

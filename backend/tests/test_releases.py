"""Разбор RELEASES.md в раздел «Что нового».

Регрессия: пункт релиза, разбитый на несколько строк, раньше обрезался
до первой строки — в окне «Что нового» половина предложений терялась.
"""

from app.portal.releases import parse_releases

SAMPLE = """# Что нового в корпоративном портале

## [1.3.0] — 2026-12-08

### Добавлено

- **Новая возможность.** Описание возможности разбито на две строки
  и продолжается здесь.
- Короткий пункт в одну строку.

### Исправлено

- **Поправка.** Первая строка поправки.
  Вторая строка поправки.
"""


def test_multiline_bullet_is_joined():
    releases = parse_releases(SAMPLE)
    assert len(releases) == 1
    release = releases[0]
    assert release["version"] == "1.3.0"
    assert release["date"] == "2026-12-08"

    added = release["sections"]["added"]
    assert len(added) == 2
    assert added[0]["lead"] == "Новая возможность."
    assert added[0]["text"] == "Описание возможности разбито на две строки и продолжается здесь."
    assert added[1]["lead"] == ""
    assert added[1]["text"] == "Короткий пункт в одну строку."


def test_fixed_section_keeps_both_lines():
    release = parse_releases(SAMPLE)[0]
    fixed = release["sections"]["fixed"]
    assert len(fixed) == 1
    assert fixed[0]["text"] == "Первая строка поправки. Вторая строка поправки."


def test_summary_is_lead_of_first_item():
    release = parse_releases(SAMPLE)[0]
    assert release["summary"] == "Новая возможность."


def test_blank_line_ends_paragraph():
    text = """## [2.0.0] — 2026-01-01

### Добавлено

- **Первый.** Строка один.

- **Второй.** Строка два.
"""
    release = parse_releases(text)[0]
    added = release["sections"]["added"]
    assert len(added) == 2
    assert added[0]["text"] == "Строка один."
    assert added[1]["text"] == "Строка два."


def test_unknown_section_label_is_ignored():
    text = """## [2.0.0] — 2026-01-01

### Какая-то секция

- Пункт в неизвестной секции.

### Добавлено

- Пункт в известной секции.
"""
    release = parse_releases(text)[0]
    assert "added" in release["sections"]
    assert len(release["sections"]["added"]) == 1
    assert len(release["sections"]) == 1


def test_real_releases_file_is_fully_parsed():
    """Все пункты RELEASES.md должны доходить до приложения целиком."""
    import os

    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "RELEASES.md")
    if not os.path.isfile(path):
        return
    text = open(path, encoding="utf-8").read()
    releases = parse_releases(text)
    assert releases, "релизы не распознались"
    items = [entry for release in releases for arr in release["sections"].values() for entry in arr]
    assert items, "пункты не распознались"
    # обрезанный пункт не должен заканчиваться «висячим» предлогом/запятой
    for entry in items:
        text_value = entry["text"].strip()
        lead_value = (entry.get("lead") or "").strip()
        # пункт может состоять только из выделенного зачина — это целый пункт
        assert text_value or lead_value, "пустой пункт"
        tail = text_value or lead_value
        assert not tail.endswith(","), f"пункт обрезан: {tail!r}"

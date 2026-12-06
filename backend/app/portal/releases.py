"""Раздел «Что нового»: релизы парсятся из RELEASES.md (Keep a Changelog).

Файл живёт рядом с кодом бэкенда и попадает в образ; правится при выпуске
версии — приложение показывает изменения релиз за релизом без БД.
"""

import datetime as dt
import re

from flask import current_app, jsonify

from app.auth.security import login_required
from app.portal import portal_bp

RELEASES_FILE = "RELEASES.md"

SECTION_LABELS = {
    "Добавлено": "added",
    "Изменено": "changed",
    "Исправлено": "fixed",
    "Удалено": "removed",
    "Безопасность": "security",
}
SECTION_ORDER = ["added", "changed", "fixed", "removed", "security"]
SECTION_TITLES = {"added": "Добавлено", "changed": "Изменено", "fixed": "Исправлено",
                  "removed": "Удалено", "security": "Безопасность"}

_VERSION = re.compile(r"^##\s+\[([^\]]+)\](?:\s+—\s*([\d-]+))?")
_BULLET = re.compile(r"^\s*-\s+(.*)$")


def parse_releases(text: str) -> list[dict]:
    releases: list[dict] = []
    current: dict | None = None
    section: str | None = None
    for line in text.splitlines():
        version = _VERSION.match(line)
        if version:
            current = {"version": version.group(1), "date": version.group(2) or "",
                       "sections": {}}
            releases.append(current)
            section = None
            continue
        if current is None:
            continue
        stripped = line.strip()
        if stripped.startswith("### "):
            label = stripped[4:].strip().rstrip(":")
            section = SECTION_LABELS.get(label)
            if section:
                current["sections"].setdefault(section, [])
            continue
        bullet = _BULLET.match(line)
        if bullet and section:
            # **жирные** заголовки превращаем в простой текст
            item = re.sub(r"\*\*(.+?)\*\*", r"\1", bullet.group(1).strip())
            current["sections"][section].append(item)
    return releases


@portal_bp.route("/releases", methods=["GET"])
@login_required
def releases():
    import os

    path = os.path.join(current_app.root_path, "..", RELEASES_FILE)
    if not os.path.isfile(path):
        path = os.path.join(current_app.root_path, RELEASES_FILE)
    text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
    items = parse_releases(text)
    return jsonify(
        items=items,
        latest=items[0]["version"] if items else None,
        generatedAt=dt.datetime.utcnow().isoformat(),
    )

"""Импорт вложений реестра положений (List17) со старого портала.

Вложения SharePoint живут в /Lists/List17/Attachments/<itemID>/<файл> —
SOAP их не отдаёт, поэтому файлы берутся WebDAV-обходом (read-only GET),
папки — PROPFIND. Сопоставление: itemID → «Номер» из items_list17, наш
PolicyDocument ищется по number, затем по нормализованному названию.

Запуск: docker exec -w /srv/app corp-portal-backend-1 \
  sh -c 'PYTHONPATH=/srv/app python scripts/import_policy_attachments.py'
Вложения предварительно скачаны в /mnt/research/l17_attachments/.
"""

import difflib
import json
import os
import re
import sys
import unicodedata

from app import create_app
from app.extensions import db
from app.models import PolicyDocument
from app.services import document_service

SRC_DIR = "/mnt/research/l17_attachments"
MANIFEST = "/mnt/research/l17_attachments/manifest.json"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", (s or "").lower()).replace("ё", "е")
    return re.sub(r"\s+", " ", s).strip()


def main() -> None:
    manifest = json.load(open(MANIFEST, encoding="utf-8"))  # [{itemId, number, title, files: [имена]}]
    app = create_app({"PHOTOS_DIR": "/srv/app/instance/photos",
                      "SESSION_TYPE": "filesystem",
                      "SESSION_FILE_DIR": "/tmp/enrich_sessions",
                      "SQLALCHEMY_DATABASE_URI": os.environ["DATABASE_URL"]})
    with app.app_context():
        policies = PolicyDocument.query.all()
        by_number = {(p.number or "").strip(): p for p in policies if p.number}
        by_title = {norm(p.title): p for p in policies}
        # ключ сопоставления — идентификатор элемента на источнике:
        # манифест обхода WebDAV указывает именно itemId
        by_source = {str(p.source_id): p for p in policies if p.source_id}

        def find_policy(item_id: str, number: str, title: str):
            """Сначала — по itemId элемента источника (точное совпадение),
            затем по номеру, названию, уникальному префиксу и нечётко."""
            policy = by_source.get(str(item_id or ""))
            if policy:
                return policy
            policy = by_number.get((number or "").strip())
            if policy:
                return policy
            key = norm(title or "")
            policy = by_title.get(key)
            if policy:
                return policy
            if len(key) >= 10:
                matches = [p for t, p in by_title.items() if t.startswith(key)]
                if len(matches) == 1:
                    return matches[0]
            # нечётко: LinkTitle источника с опечатками и обрезкой
            if len(key) >= 10:
                scored = sorted(((difflib.SequenceMatcher(
                    None, key, t).ratio(), p) for t, p in by_title.items()),
                    key=lambda kv: -kv[0])
                if scored and scored[0][0] >= 0.6 and (len(scored) == 1 or scored[0][0] - scored[1][0] > 0.1):
                    return scored[0][1]
            return None

        imported = skipped = 0
        for entry in manifest:
            policy = find_policy(entry.get("itemId") or "",
                                 entry.get("number") or "",
                                 entry.get("title") or "")
            if policy is None:
                print(f"  ? item {entry['itemId']}: положение не найдено "
                      f"(№ {entry.get('number')}, «{entry.get('title', '')[:50]}»)")
                skipped += len(entry.get("files", []))
                continue
            for name in entry.get("files", []):
                path = os.path.join(SRC_DIR, str(entry["itemId"]), name)
                if not os.path.isfile(path):
                    print(f"  ? нет файла {path}")
                    skipped += 1
                    continue
                from app.models import DocumentFile
                existing = DocumentFile.query.filter_by(
                    policy_id=policy.id, file_name=name).first() is not None
                if existing:
                    skipped += 1
                    continue
                with open(path, "rb") as fh:
                    content = fh.read()
                try:
                    document_service.save_document(
                        title=os.path.splitext(name)[0], file_name=name,
                        content=content, category="Положение (вложение)",
                        policy_id=policy.id, uploaded_by="import:bps-dc")
                    imported += 1
                    print(f"  ✓ {policy.number or '—'} ← {name}")
                except Exception as exc:  # noqa: BLE001
                    print(f"  ✗ {name}: {exc}")
                    skipped += 1
        db.session.commit()
        print(f"Итог: импортировано {imported}, пропущено {skipped}")
        sys.exit(0)


if __name__ == "__main__":
    main()

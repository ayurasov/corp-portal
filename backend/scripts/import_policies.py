#!/usr/bin/env python3
"""Импорт свода положений внутренней политики (List17) со старого портала.

Источник — локальная SOAP-выгрузка GetListItems (файл берётся с диска,
обращений к старому порталу скрипт не делает).

Ключ идемпотентности — идентификатор элемента SharePoint (source_id):
номера документов на источнике повторяются, а названия приходят
обрезанными (LinkTitle обрезан примерно до 50 символов).

Поля источника (столбцы SharePoint закодированы в именах):
  «Номер»            → number
  «ТИП ДП»           → doc_type
  «ОКУ»              → section
  «Название»         → title
  «Описание»         → description (HTML → текст)
  «СТАТУС ДЕЙСТВИЯ»  → action_status + approval_status (через «|»)
  «Ответственный»    → responsible

Ранее заполненные вручную значения (responsible, version, фокус-группа)
не затираются: заполняются только пустые поля.

    python scripts/import_policies.py --source instance/list17.xml
"""

import argparse
import difflib
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import PolicyDocument  # noqa: E402
from app.text_utils import normalize_text  # noqa: E402

F_ID = "ows_ID"
F_TITLE = "ows_Title"
F_LINK = "ows_LinkTitle"
F_NUMBER = "ows__x041d__x043e__x043c__x0435__x04"       # Номер
F_TYPE = "ows__x0422__x0418__x041f__x0020__x04"          # ТИП ДП
F_SECTION = "ows__x0414__x041e__x041a__x0423__x04"       # ОКУ
F_DESC = "ows__x041e__x043f__x0438__x0441__x04"          # Описание
F_STATUS = "ows__x0421__x0422__x0410__x0422__x04"        # СТАТУС ДЕЙСТВИЯ
F_RESP = "ows__x0424__x043e__x043a__x0443__x04"          # Ответственный

ACTION_STATUSES = ("ДЕЙСТВУЕТ", "НЕ ДЕЙСТВУЕТ")
APPROVAL_STATUSES = ("УТВЕРЖДЕН", "НА УТВЕРЖДЕНИИ", "ГОТОВИТСЯ",
                     "ТРЕБУЕТ ОБНОВЛЕНИЯ", "ОТМЕНЕН", "КОНСТАТАЦИЯ ПОТРЕБНОСТИ")

# типы документов приводим к единому виду: «ПРАВИЛО» → «Правило»
DOC_TYPES = {
    "ПРАВИЛО": "Правило",
    "ПРИКАЗ": "Приказ",
    "РЕГЛАМЕНТ": "Регламент",
    "ПРОЦЕДУРА": "Процедура",
    "Учетная политика": "Учетная политика",
    "Положение": "Положение",
    "ИНФОРМАЦИОННАЯ ЗАПИСКА": "Информационная записка",
    "ИНФОРМ.ЗАПИСЬ": "Информационная записка",
}

_TAG = re.compile(r"<[^>]+>")
_FILE_LINK = re.compile(r"(file://[^<\"]*)")


def rows_from_xml(path: str) -> list[dict]:
    xml = Path(path).read_text(encoding="utf-8", errors="replace")
    out = []
    for raw in re.findall(r"<z:row ([^>]+)/>", xml):
        rec = {}
        for m in re.finditer(r"(ows_[A-Za-z_0-9]+)='([^']*)'", raw):
            rec[m.group(1)] = html.unescape(m.group(2))
        out.append(rec)
    return out


def field(rec: dict, name: str) -> str:
    """Значение поля SharePoint.

    Числовые поля приходят как «173.000000000000», ссылочные — как
    «;#ГК "АЛМИ";#». Приводим к читаемому виду.
    """
    value = (rec.get(name) or "").strip()
    if value.startswith(";#") or value.endswith(";#"):
        parts = [p.strip() for p in value.split(";#") if p.strip()]
        value = parts[-1] if parts else ""
    if re.fullmatch(r"-?\d+\.0+", value):
        value = value.split(".")[0]
    return normalize_text(value)


def description_to_text(value: str) -> str:
    """HTML описания → читаемый текст.

    Ссылки на внутренний SharePoint (file://bps-dc/...) пользователю
    ничего не дают — вырезаем их вместе с разметкой, содержательный
    текст положения сохраняем.
    """
    if not value:
        return ""
    text = value
    # содержимое ссылок на файлы SharePoint — служебные пути, не текст
    text = re.sub(r"<a\b[^>]*>.*?</a>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<(br|/p|/div|/li|/tr)\s*/?>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def split_status(value: str) -> tuple[str, str]:
    """«ДЕЙСТВУЕТ | УТВЕРЖДЕН» → («ДЕЙСТВУЕТ», «УТВЕРЖДЕН»)."""
    parts = [p.strip() for p in value.split("|") if p.strip()]
    action = next((p for p in parts if p in ACTION_STATUSES), "НЕ ДЕЙСТВУЕТ")
    approval = next((p for p in parts if p in APPROVAL_STATUSES), "ГОТОВИТСЯ")
    return action, approval


def norm_type(value: str) -> str:
    if not value:
        return "Положение"
    return DOC_TYPES.get(value, DOC_TYPES.get(value.upper(), value.title()))


def title_key(value: str) -> str:
    """Ключ для сравнения названий: без регистра, хвостов и пунктуации."""
    text = (value or "").lower().replace("ё", "е")
    text = re.sub(r"[«»\"'()\[\],.;:!?,]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def match_by_title(manual, title: str, threshold: float = 0.8):
    """Ищет среди ручных записей ту, что описывает тот же документ.

    Номера на старом портале и в своде List17 расходятся (один и тот же
    документ значится под №23 вручную и под №167 в своде), поэтому
    последний шаг сопоставления — сравнение названий. Порог высокий,
    чтобы не слить разные документы.
    """
    key = title_key(title)
    if not key:
        return None
    best = None
    best_score = 0.0
    for candidate in manual:
        if candidate.source_id is not None:
            continue
        score = difflib.SequenceMatcher(None, key, title_key(candidate.title)).ratio()
        if score > best_score:
            best, best_score = candidate, score
    if best is not None and best_score >= threshold:
        return best
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        rows = rows_from_xml(args.source)
        by_source = {p.source_id: p for p in PolicyDocument.query.filter(
            PolicyDocument.source_id.isnot(None)).all()}
        # записи, залитые вручную (без source_id) — сопоставляем по номеру
        manual = PolicyDocument.query.filter(PolicyDocument.source_id.is_(None)).all()
        by_number = {}
        for policy in manual:
            by_number.setdefault(normalize_text(policy.number or "").lower(), []).append(policy)

        created = updated = 0
        manual_matched = 0
        for rec in rows:
            source_id = (rec.get(F_ID) or "").strip()
            title = normalize_text(rec.get(F_TITLE) or rec.get(F_LINK))
            if not source_id or not title:
                continue
            number = field(rec, F_NUMBER)
            action, approval = split_status(field(rec, F_STATUS))
            values = dict(
                number=number[:32] or None,
                doc_type=norm_type(field(rec, F_TYPE))[:48],
                section=field(rec, F_SECTION)[:160] or None,
                title=title[:250],
                description=description_to_text(rec.get(F_DESC) or ""),
                action_status=action,
                approval_status=approval,
                responsible=field(rec, F_RESP)[:160] or None,
            )

            policy = by_source.get(source_id)
            if policy is None:
                # сопоставление с ранее залитыми вручную записями:
                # сначала по номеру, затем по названию (нумерация источника
                # и ручная нумерация расходятся)
                candidates = by_number.get(number.lower(), [])
                for candidate in candidates:
                    if candidate.source_id is None:
                        policy = candidate
                        break
                if policy is None:
                    policy = match_by_title(manual, title)
                if policy is not None:
                    manual_matched += 1
            if policy is None:
                policy = PolicyDocument(
                    focus_groups="Вся компания", **values)
                policy.source_id = source_id
                db.session.add(policy)
                created += 1
            else:
                policy.source_id = source_id
                for key, value in values.items():
                    # ручные значения не затираем: заполняем только пустые
                    if key in ("responsible", "section") and getattr(policy, key):
                        continue
                    setattr(policy, key, value)
                if not policy.focus_groups:
                    policy.focus_groups = "Вся компания"
                updated += 1
        db.session.commit()
        print(f"положений: создано {created}, обновлено {updated} "
              f"(из них сопоставлено с ручными {manual_matched}), "
              f"всего в базе {PolicyDocument.query.count()}")


if __name__ == "__main__":
    main()

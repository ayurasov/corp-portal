#!/usr/bin/env python3
"""Миграции при старте контейнера (паттерн migrate_on_start todo-planner).

- ждёт доступности БД (DB_MIGRATION_CONNECT_ATTEMPTS по 1 с);
- PostgreSQL: advisory-lock, чтобы параллельные реплики не мигрировали вместе;
- существующая схема без alembic_version → stamp head (бутстрап стенда);
- alembic upgrade head + демо-сид на пустой базе.
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command  # noqa: E402
from alembic.config import Config as AlembicConfig  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

MIGRATION_LOCK_KEY = 724_001


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "sqlite:///corp_portal.db")


def wait_for_db(url: str, attempts: int = 60):
    engine = create_engine(url)
    for i in range(attempts):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except Exception as e:  # noqa: BLE001
            if i == attempts - 1:
                raise RuntimeError(f"БД недоступна: {e}") from e
            time.sleep(1)
    return engine


def run() -> None:
    url = database_url()
    print(f"[migrate] ждём БД…", flush=True)
    engine = wait_for_db(url)
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = AlembicConfig(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", url)

    with engine.connect() as conn:
        lock = conn if url.startswith("sqlite") else None
        if url.startswith("postgresql"):
            conn.execute(text(f"SELECT pg_advisory_lock({MIGRATION_LOCK_KEY})"))
            conn.commit()
        try:
            if tables and "alembic_version" not in tables:
                print("[migrate] существующая схема без alembic_version — stamp head", flush=True)
                command.stamp(cfg, "head")
            print("[migrate] alembic upgrade head…", flush=True)
            command.upgrade(cfg, "head")
        finally:
            if url.startswith("postgresql"):
                conn.execute(text(f"SELECT pg_advisory_unlock({MIGRATION_LOCK_KEY})"))
                conn.commit()

    from app import create_app

    app = create_app()
    with app.app_context():
        from app.seed import seed_if_empty

        seed_if_empty()
    print("[migrate] готово", flush=True)


if __name__ == "__main__":
    run()

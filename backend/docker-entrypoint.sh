#!/bin/sh
# Автоматические миграции при старте (отключается AUTO_MIGRATE=false).
set -e

if [ "${AUTO_MIGRATE:-true}" = "true" ]; then
  python scripts/migrate_on_start.py
fi

exec "$@"

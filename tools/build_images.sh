#!/usr/bin/env bash
# Сборка образов стенда с ограничением CPU.
#
# Сборка идёт на том же хосте, что и стенд, поэтому контейнеру сборки
# выдаётся квота: по умолчанию половина ядра (50000 мкс на период 100000 мкс).
# Сборка дольше, зато не мешает остальным сервисам.
#
# Использование:
#   tools/build_images.sh              # оба образа
#   tools/build_images.sh frontend     # только фронтенд
#   tools/build_images.sh backend      # только бэкенд
#   CP_QUOTA=25000 tools/build_images.sh
set -euo pipefail

cd "$(dirname "$0")/.."

QUOTA="${CP_QUOTA:-50000}"
TARGET="${1:-all}"

build_frontend() {
  echo "[build_images] фронтенд, квота CPU ${QUOTA} мкс/100000 мкс" >&2
  docker build --resource "cpu-quota=${QUOTA}" \
    --build-arg VITE_ORG_NAME="" \
    -t corp-portal-frontend:latest .
}

build_backend() {
  echo "[build_images] бэкенд, квота CPU ${QUOTA} мкс/100000 мкс" >&2
  docker build --resource "cpu-quota=${QUOTA}" \
    -t corp-portal-backend:latest ./backend
}

case "$TARGET" in
  frontend) build_frontend ;;
  backend) build_backend ;;
  all) build_backend; build_frontend ;;
  *)
    echo "usage: tools/build_images.sh [frontend|backend|all]" >&2
    exit 2
    ;;
esac

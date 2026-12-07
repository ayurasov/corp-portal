#!/usr/bin/env bash
# Запуск проверки с ограничением ресурсов.
#
# Стенд работает на этом же хосте, поэтому сборка, тесты и браузерные проверки
# конкурируют с чужими сервисами. Обёртка отдаёт прогону одно ядро, понижает
# приоритет и ограничивает потоки внутри библиотек — прогон идёт заметно
# медленнее, зато не подвешивает сервер и не мешает остальным задачам.
#
# Использование:
#   tools/ui/run_limited.sh node tools/ui/review_ui.mjs
#   tools/ui/run_limited.sh npm run build
#   CP_CPUS=2 CP_NICE=10 tools/ui/run_limited.sh npx vitest run
#
# Переменные:
#   CP_CPUS  — сколько ядер отдать прогону (по умолчанию 1)
#   CP_NICE  — приоритет nice (по умолчанию 15; 19 — самый вежливый)
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "usage: tools/ui/run_limited.sh <команда> [аргументы…]" >&2
  exit 2
fi

CPUS="${CP_CPUS:-1}"
NICE="${CP_NICE:-15}"
CORES="$(nproc)"

if [ "$CPUS" -gt "$CORES" ]; then
  CPUS="$CORES"
fi
CPU_LIST="0-$((CPUS - 1))"

# Библиотеки не должны распараллеливаться шире выданных ядер: иначе один
# процесс раздаёт потоки на все ядра и ограничение не работает.
export OMP_NUM_THREADS="$CPUS"
export MKL_NUM_THREADS="$CPUS"
export OPENBLAS_NUM_THREADS="$CPUS"
export NUMEXPR_NUM_THREADS="$CPUS"
export UV_THREADPOOL_SIZE="$CPUS"

echo "[run_limited] ядер: ${CPUS} (${CPU_LIST}), nice ${NICE}: $*" >&2

if command -v taskset >/dev/null 2>&1; then
  exec nice -n "$NICE" taskset -c "$CPU_LIST" "$@"
fi

# Без taskset остаётся только приоритет — лучше, чем ничего.
exec nice -n "$NICE" "$@"

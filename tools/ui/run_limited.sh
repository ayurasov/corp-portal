#!/usr/bin/env bash
# Запуск проверки с ограничением ресурсов.
#
# Стенд работает на этом же хосте, поэтому сборка, тесты и браузерные проверки
# конкурируют с чужими сервисами. Обёртка отдаёт прогону одно ядро, понижает
# приоритет, ограничивает потоки внутри библиотек и дополнительно режет
# потребление CPU квотой cgroup — прогон идёт заметно медленнее, зато не
# подвешивает сервер и не мешает остальным задачам.
#
# Использование:
#   tools/ui/run_limited.sh node tools/ui/review_ui.mjs
#   tools/ui/run_limited.sh npm run build
#   CP_CPUS=2 CP_NICE=10 CP_QUOTA=100 tools/ui/run_limited.sh npx vitest run
#
# Переменные:
#   CP_CPUS   — сколько ядер отдать прогону (по умолчанию 1)
#   CP_NICE   — приоритет nice (по умолчанию 19; 19 — самый вежливый)
#   CP_QUOTA  — квота CPU в процентах от одного ядра (по умолчанию 50,
#               то есть половина ядра; 0 — без квоты)
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "usage: tools/ui/run_limited.sh <команда> [аргументы…]" >&2
  exit 2
fi

CPUS="${CP_CPUS:-1}"
NICE="${CP_NICE:-19}"
QUOTA="${CP_QUOTA:-50}"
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

echo "[run_limited] ядер: ${CPUS} (${CPU_LIST}), nice ${NICE}, квота CPU: ${QUOTA}%: $*" >&2

RUN=(exec nice -n "$NICE")
if command -v taskset >/dev/null 2>&1; then
  RUN=(exec nice -n "$NICE" taskset -c "$CPU_LIST")
fi

# Квота cgroup режет процесс не только по ядрам, но и по времени: при
# CP_QUOTA=50 прогон получает половину ядра. Без systemd-run остаётся
# привязка к ядру и приоритет.
if [ "$QUOTA" -gt 0 ] \
  && command -v systemd-run >/dev/null 2>&1 \
  && systemd-run --user --scope --quiet -p "CPUQuota=${QUOTA}%" -- true >/dev/null 2>&1; then
  exec systemd-run --user --scope --quiet -p "CPUQuota=${QUOTA}%" -- "${RUN[@]:1}" "$@"
fi

"${RUN[@]}" "$@"

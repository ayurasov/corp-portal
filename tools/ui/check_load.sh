#!/usr/bin/env bash
# Проверка нагрузки на стенд перед прогонами проверок.
#
# Стенд работает на этом же хосте, поэтому сборка, тесты и браузерные проверки
# конкурируют с чужими сервисами (Elasticsearch, Quarkus и др.). Скрипт отвечает
# на вопрос «можно ли сейчас запускать тяжёлый прогон».
#
# Использование:
#   tools/ui/check_load.sh            # порог по умолчанию: 1.0 на ядро
#   tools/ui/check_load.sh 1.5        # свой порог (на ядро)
#
# Код возврата: 0 — можно запускать, 1 — нагрузка выше порога.
set -euo pipefail

LIMIT_PER_CORE="${1:-1.0}"
CORES="$(nproc)"
LOAD1="$(cut -d' ' -f1 /proc/loadavg)"
LOAD5="$(cut -d' ' -f2 /proc/loadavg)"
LIMIT="$(awk -v l="$LIMIT_PER_CORE" -v c="$CORES" 'BEGIN { printf "%.2f", l * c }')"

echo "ядер: ${CORES} · load: ${LOAD1} (1 мин) / ${LOAD5} (5 мин) · порог: ${LIMIT}"

# Кто сейчас занимает процессор — по убыванию.
echo "топ процессов:"
ps -eo pcpu,pmem,comm --sort=-pcpu | head -4 | tail -3 | sed 's/^/  /'

if awk -v a="$LOAD1" -v b="$LIMIT" 'BEGIN { exit !(a > b) }'; then
  echo "ЗАНЯТО: нагрузка выше порога, тяжёлый прогон лучше отложить"
  exit 1
fi

echo "СВОБОДНО: можно запускать проверки"
exit 0

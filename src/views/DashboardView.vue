<script setup>
/** Дашборд руководителя (фаза 13, v0.10.0): агрегаты портала на картах и графиках ECharts. */
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
// Выборочный импорт ECharts: портал использует только столбчатую и кольцевую
// диаграммы — полный импорт тянул в чанк дашборда больше мегабайта.
import * as echarts from 'echarts/core'
import { BarChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import { repo } from '../repositories'
import { useUiStore } from '../stores/uiStore'

echarts.use([BarChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const ui = useUiStore()
const data = ref(null)
const error = ref('')
const loading = ref(true)

const charts = []
const THEME_TEXT = () => (ui.theme === 'dark' ? '#8b94a7' : '#5d6779')
const THEME_SPLIT = () => (ui.theme === 'dark' ? 'rgba(255,255,255,.07)' : 'rgba(20,24,40,.07)')

function baseOption() {
  return {
    animationDuration: 300,
    textStyle: { fontFamily: 'Inter, system-ui, sans-serif', fontSize: 12, color: THEME_TEXT() },
    grid: { left: 8, right: 12, top: 24, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis' },
  }
}

function axisStyle() {
  return {
    axisLine: { lineStyle: { color: THEME_SPLIT() } },
    axisLabel: { color: THEME_TEXT() },
    splitLine: { lineStyle: { color: THEME_SPLIT() } },
  }
}

async function render() {
  await nextTick()
  const d = data.value
  if (!d) return

  // 1. Сотрудники по службам — горизонтальные полосы
  const deptEntries = Object.entries(d.people.byDepartment).sort((a, b) => b[1] - a[1])
  chart('dept').setOption({
    ...baseOption(),
    tooltip: { trigger: 'item' },
    grid: { left: 8, right: 24, top: 8, bottom: 4, containLabel: true },
    xAxis: { type: 'value', minInterval: 1, ...axisStyle() },
    yAxis: { type: 'category', inverse: true, data: deptEntries.map(([name]) => name), ...axisStyle(), splitLine: { show: false } },
    series: [{
      type: 'bar',
      data: deptEntries.map(([, v]) => v),
      itemStyle: { color: '#4f7cff', borderRadius: [0, 4, 4, 0] },
      barMaxWidth: 18,
    }],
  })

  // 2. Режимы работы — кольцевая
  const modeEntries = Object.entries(d.people.workModes).sort((a, b) => b[1] - a[1])
  chart('modes').setOption({
    ...baseOption(),
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, textStyle: { color: THEME_TEXT(), fontSize: 12 } },
    series: [{
      type: 'pie',
      radius: ['48%', '72%'],
      center: ['50%', '44%'],
      itemStyle: { borderColor: ui.theme === 'dark' ? '#1a2130' : '#fff', borderWidth: 2 },
      label: { show: false },
      data: modeEntries.map(([name, value]) => ({ name, value })),
      color: ['#4f7cff', '#22b07d', '#f2a33c', '#e0586e', '#8b5cf6', '#38b6c9'],
    }],
  })

  // 3. Корреспонденция — входящая/исходящая по месяцам
  const months = d.correspondence.months
  const label = (m) => {
    const [y, mm] = m.split('-')
    return `${mm}.${y.slice(2)}`
  }
  chart('corr').setOption({
    ...baseOption(),
    legend: { top: 0, textStyle: { color: THEME_TEXT(), fontSize: 12 } },
    xAxis: { type: 'category', data: months.map(label), ...axisStyle() },
    yAxis: { type: 'value', minInterval: 1, ...axisStyle() },
    series: [
      { name: 'Входящая', type: 'bar', stack: 'x', data: months.map((m) => d.correspondence.series[m].incoming), itemStyle: { color: '#4f7cff' }, barMaxWidth: 22 },
      { name: 'Исходящая', type: 'bar', stack: 'x', data: months.map((m) => d.correspondence.series[m].outgoing), itemStyle: { color: '#22b07d', borderRadius: [3, 3, 0, 0] }, barMaxWidth: 22 },
    ],
  })
}

function chart(ref) {
  const existing = charts.find((c) => c.ref === ref)
  if (existing) return existing.instance
  const el = document.querySelector(`[data-chart="${ref}"]`)
  const instance = echarts.init(el)
  charts.push({ ref, instance })
  return instance
}

function resizeAll() {
  charts.forEach((c) => c.instance.resize())
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await repo.dashboard()
    await render()
  } catch (e) {
    console.error('[analytics]', e)
    error.value = e.payload?.message || 'Не удалось загрузить аналитику'
  } finally {
    loading.value = false
  }
}

// высота графика служб подстраивается под число категорий (13 служб — не влезают в 300px)
const deptChartHeight = () => {
  const n = data.value ? Object.keys(data.value.people.byDepartment).length : 0
  return Math.max(240, n * 34 + 40)
}

const activePolicies = () => {
  if (!data.value) return 0
  return Object.values(data.value.documents)
    .reduce((sum, byStatus) => sum + (byStatus['ДЕЙСТВУЕТ'] || 0), 0)
}

onMounted(async () => {
  window.addEventListener('resize', resizeAll)
  await load()
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeAll)
  charts.forEach((c) => c.instance.dispose())
  charts.length = 0
})
</script>

<template>
  <div class="view">
    <div class="view-header">
      <div>
        <h1 class="view-title">Аналитика</h1>
        <div class="view-subtitle">Сводка по людям, документам и корреспонденции</div>
      </div>
      <a class="btn" href="/api/dashboard/export" download style="text-decoration: none">
        <AppIcon name="download" :size="14" /> CSV
      </a>
    </div>

    <EmptyState v-if="error" icon="grid" title="Аналитика недоступна" :hint="error" />

    <template v-else-if="data">
      <div class="kpi-grid">
        <div class="card kpi">
          <AppIcon name="users" :size="18" />
          <div>
            <div class="kpi-value">{{ data.people.total }}</div>
            <div class="kpi-label">сотрудников</div>
          </div>
        </div>
        <div class="card kpi">
          <AppIcon name="calendar" :size="18" />
          <div>
            <div class="kpi-value">{{ data.calendar.vacationsNext30 }}</div>
            <div class="kpi-label">отпусков в 30 дней</div>
          </div>
        </div>
        <div class="card kpi">
          <AppIcon name="clipboard" :size="18" />
          <div>
            <div class="kpi-value">{{ activePolicies() }}</div>
            <div class="kpi-label">действующих положений</div>
          </div>
        </div>
        <div class="card kpi">
          <AppIcon name="newspaper" :size="18" />
          <div>
            <div class="kpi-value">{{ data.announcements30d }}</div>
            <div class="kpi-label">извещений за 30 дней</div>
          </div>
        </div>
      </div>

      <div class="dashboard-grid">
        <div class="card chart-card span-2">
          <div class="chart-title">Сотрудники по службам</div>
          <div data-chart="dept" class="chart-box" :style="{ height: deptChartHeight + 'px' }"></div>
        </div>
        <div class="card chart-card">
          <div class="chart-title">Формат работы</div>
          <div data-chart="modes" class="chart-box" style="height: 260px"></div>
        </div>
        <div class="card chart-card span-3">
          <div class="chart-title">Корреспонденция за 12 месяцев</div>
          <div data-chart="corr" class="chart-box" style="height: 240px"></div>
        </div>
        <div class="card chart-card span-3">
          <div class="chart-title">География</div>
          <div v-if="Object.keys(data.people.locations).length" class="location-list">
            <div v-for="(count, city) in data.people.locations" :key="city" class="location-row">
              <span class="location-name">{{ city }}</span>
              <span class="badge">{{ count }}</span>
            </div>
          </div>
          <EmptyState v-else icon="building" title="Города не заполнены" hint="Заполните город в карточках сотрудников" />
        </div>
      </div>
    </template>

    <EmptyState v-else-if="!loading" icon="grid" title="Нет данных" />
  </div>
</template>

<style scoped>
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.kpi { display: flex; align-items: center; gap: 12px; padding: 14px 16px; }
.kpi-value { font-size: 24px; font-weight: 700; line-height: 1.1; }
.kpi-label { font-size: 12px; color: var(--color-text-muted); }
.dashboard-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.span-2 { grid-column: span 2; }
.span-3 { grid-column: 1 / -1; }
.chart-card { padding: 14px 16px; min-width: 0; }
.chart-title { font-size: 13px; font-weight: 600; margin-bottom: 10px; }
.chart-box { width: 100%; height: 260px; }
.location-list { display: flex; flex-direction: column; gap: 8px; max-height: 260px; overflow-y: auto; }
.location-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.location-name { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 1000px) {
  .dashboard-grid { grid-template-columns: 1fr; }
  .span-2, .span-3 { grid-column: auto; }
}
</style>

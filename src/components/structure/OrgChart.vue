<script setup>
/**
 * Холст оргсхемы: лес узлов карточками с линиями подчинения, сверху вниз или
 * слева направо, масштаб, перетаскивание холста мышью, «вписать в экран» и
 * прокрутка к выбранному узлу.
 *
 * Схема рисуется вложенными списками с линиями на CSS — без библиотек и canvas
 * (подход эталона todo-planner, ADR-0046). Карточку узла рисует родитель через
 * слот: холст ничего не знает про подразделения и людей.
 *
 * Отличия от эталона: идентификаторы узлов в портале числовые (поэтому в
 * атрибутах и селекторах они приводятся к строке), цвета линий и фона берутся
 * из переменных портала — схема одинаково выглядит в светлой и тёмной теме,
 * а границы масштаба единые для кнопок и колеса мыши.
 */
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

import { clampZoom } from '../../utils/structureViews'
import OrgChartBranch from './OrgChartBranch.vue'

const ZOOM_STEP = 0.1

const props = defineProps({
  forest: { type: Array, required: true },
  expanded: { type: Object, required: true },
  path: { type: Object, default: () => new Set() },
  orientation: { type: String, default: 'vertical' },
  zoom: { type: Number, default: 1 },
  focusId: { type: [String, Number], default: null },
  stackLeaves: { type: Boolean, default: true },
  /** Плотная раскладка: меньше расстояния между узлами и отступы холста. */
  compact: { type: Boolean, default: false },
})
const emit = defineEmits(['update:zoom'])

const viewport = ref(null)
const canvas = ref(null)
const scaled = computed(() => ({ transform: `scale(${props.zoom})` }))
const spacer = ref({ width: 0, height: 0 })

/** Размер прокручиваемой области = размер холста с учётом масштаба. */
let observer = null
function measure() {
  if (!canvas.value) return
  spacer.value = {
    width: canvas.value.offsetWidth * props.zoom,
    height: canvas.value.offsetHeight * props.zoom,
  }
}
watch(canvas, (el) => {
  observer?.disconnect()
  if (el && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure)
    observer.observe(el)
  }
  measure()
}, { flush: 'post' })
watch(() => props.zoom, () => nextTick(measure))
onBeforeUnmount(() => observer?.disconnect())

/** Вписать схему в окно просмотра: не увеличиваем, только уменьшаем. */
function fit() {
  if (!viewport.value || !canvas.value) return
  const width = canvas.value.offsetWidth || 1
  const height = canvas.value.offsetHeight || 1
  const scale = Math.min(1,
    (viewport.value.clientWidth - 24) / width,
    Math.max(0.35, (viewport.value.clientHeight - 24) / height))
  emit('update:zoom', clampZoom(Math.round(scale * 100) / 100))
  nextTick(() => {
    if (!viewport.value) return
    viewport.value.scrollLeft = 0
    viewport.value.scrollTop = 0
  })
}

/** Прокрутить к узлу и показать его в верхней трети окна. */
async function scrollTo(id) {
  await nextTick()
  if (!viewport.value || id === null || id === undefined) return
  const el = viewport.value.querySelector(`#org-node-${CSS.escape(String(id))}`)
  if (!el) return
  const box = el.getBoundingClientRect()
  const view = viewport.value.getBoundingClientRect()
  viewport.value.scrollTo({
    left: viewport.value.scrollLeft + box.left - view.left - view.width / 2 + box.width / 2,
    top: viewport.value.scrollTop + box.top - view.top - view.height / 3,
    behavior: 'smooth',
  })
}
watch(() => props.focusId, (id) => { if (id !== null && id !== undefined) scrollTo(id) })

// Перетаскивание холста: зажать фон и тянуть. Карточки и кнопки не трогаем.
let drag = null
function onPointerDown(event) {
  if (event.button !== 0 || !viewport.value) return
  if (event.target.closest('button, a, input, .oc-card-slot')) return
  drag = {
    x: event.clientX,
    y: event.clientY,
    left: viewport.value.scrollLeft,
    top: viewport.value.scrollTop,
  }
  viewport.value.setPointerCapture?.(event.pointerId)
  viewport.value.classList.add('oc-viewport--drag')
}
function onPointerMove(event) {
  if (!drag || !viewport.value) return
  viewport.value.scrollLeft = drag.left - (event.clientX - drag.x)
  viewport.value.scrollTop = drag.top - (event.clientY - drag.y)
}
function onPointerUp() {
  drag = null
  viewport.value?.classList.remove('oc-viewport--drag')
}
function onWheel(event) {
  if (!event.ctrlKey && !event.metaKey) return
  event.preventDefault()
  emit('update:zoom', clampZoom(Math.round((props.zoom - Math.sign(event.deltaY) * ZOOM_STEP) * 10) / 10))
}

defineExpose({ fit, scrollTo })
</script>

<template>
  <div
    ref="viewport"
    class="oc-viewport"
    tabindex="0"
    aria-label="Оргсхема: прокрутка, перетаскивание мышью, Ctrl+колесо — масштаб"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointercancel="onPointerUp"
    @wheel="onWheel"
  >
    <div class="oc-spacer" :style="{ width: `${spacer.width}px`, height: `${spacer.height}px` }">
      <div
        ref="canvas"
        class="oc-canvas"
        :class="[`oc--${orientation}`, { 'oc--compact': compact }]"
        :style="scaled"
      >
        <ul class="oc-level oc-root">
          <OrgChartBranch
            v-for="node in forest"
            :key="node.id"
            :node="node"
            :expanded="expanded"
            :path="path"
            :stack-leaves="stackLeaves && orientation === 'vertical'"
          >
            <template #default="slotProps"><slot v-bind="slotProps" /></template>
          </OrgChartBranch>
        </ul>
      </div>
    </div>
  </div>
</template>

<style>
.oc-viewport {
  --oc-line: var(--color-border);
  --oc-path: var(--color-primary);
  --oc-gap: 26px;
  position: relative;
  overflow: auto;
  cursor: grab;
  background:
    radial-gradient(circle, var(--color-border) 1px, transparent 1px) 0 0 / 22px 22px,
    var(--color-bg);
  border-radius: var(--radius-md);
  border: 1px solid var(--color-border);
}
.oc-viewport:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.oc-viewport--drag { cursor: grabbing; user-select: none; }
.oc-spacer { position: relative; min-width: 100%; }
.oc-canvas { position: absolute; top: 0; left: 0; transform-origin: 0 0; padding: 24px; width: max-content; }
.oc-level { display: flex; margin: 0; padding: var(--oc-gap) 0 0; position: relative; list-style: none; }
.oc-root { padding-top: 0; }
.oc-node { list-style: none; position: relative; display: flex; flex-direction: column; align-items: center; padding: var(--oc-gap) 9px 0; }
.oc-card-slot { position: relative; z-index: 1; cursor: default; }

/* Сверху вниз */
.oc--vertical .oc-node::before, .oc--vertical .oc-node::after { content: ''; position: absolute; top: 0; right: 50%; width: 50%; height: var(--oc-gap); border-top: 1.5px solid var(--oc-line); }
.oc--vertical .oc-node::after { right: auto; left: 50%; border-left: 1.5px solid var(--oc-line); }
.oc--vertical .oc-node:only-child::before, .oc--vertical .oc-node:only-child::after { border-top: 0; }
.oc--vertical .oc-node:first-child::before, .oc--vertical .oc-node:last-child::after { border: 0; }
.oc--vertical .oc-node:last-child::before { border-right: 1.5px solid var(--oc-line); border-radius: 0 10px 0 0; }
.oc--vertical .oc-node:first-child::after { border-radius: 10px 0 0 0; }
.oc--vertical .oc-level .oc-level::before { content: ''; position: absolute; top: 0; left: 50%; height: var(--oc-gap); border-left: 1.5px solid var(--oc-line); }
.oc--vertical .oc-root > .oc-node { padding-top: 0; }
.oc--vertical .oc-root > .oc-node::before, .oc--vertical .oc-root > .oc-node::after { display: none; }
.oc--vertical .oc-node--path::after, .oc--vertical .oc-node--path::before { border-color: var(--oc-path) !important; }
.oc--vertical .oc-level--path::before { border-color: var(--oc-path) !important; }
/* Листья столбиком: сетка «пусто | ствол | карточки» — ствол ровно под центром родителя */
.oc--vertical .oc-level--stack { display: grid; grid-template-columns: 1fr 28px 1fr; align-items: start; }
.oc--vertical .oc-level--stack > .oc-node { grid-column: 3; padding: 10px 0 0; align-items: flex-start; }
.oc--vertical .oc-level--stack > .oc-node:first-child { padding-top: 0; }
.oc--vertical .oc-level--stack > .oc-node::before { top: -10px; right: auto; left: -14px; width: 14px; height: calc(50% + 10px); border: 0; border-left: 1.5px solid var(--oc-line); border-bottom: 1.5px solid var(--oc-line); border-radius: 0 0 0 8px; }
.oc--vertical .oc-level--stack > .oc-node:first-child::before { top: 0; height: 50%; }
.oc--vertical .oc-level--stack > .oc-node::after { display: none; }
.oc--vertical .oc-level--stack > .oc-node--path::before { border-color: var(--oc-path) !important; }

/* Смешанный уровень: ветви в ряд, листья столбиком — схема растёт вниз, а не в ширину */
.oc--vertical .oc-level--mixed { align-items: flex-start; }
/* У обёртки нет карточки: уровень начинается сразу от шины, вертикаль рисует он сам */
.oc--vertical .oc-node--group { padding-top: 0; }
.oc--vertical .oc-node--group::after { border-left: 0; }
/* Столбик листьев в обёртке: без пустой колонки слева, ствол сразу от шины */
.oc--vertical .oc-node--group-leaves::after { display: none; }
.oc--vertical .oc-node--group-leaves::before { right: auto; left: 0; width: 14px; }
.oc--vertical .oc-node--group-leaves > .oc-level--stack { grid-template-columns: 0 28px auto; }
.oc--vertical .oc-node--group-leaves > .oc-level--stack::before { display: none; }

/* Плотная раскладка: меньше расстояния между уровнями и отступы холста */
.oc-canvas.oc--compact { --oc-gap: 18px; padding: 16px; }
.oc--compact .oc-node { padding-left: 5px; padding-right: 5px; }
.oc--compact.oc--vertical .oc-level--stack { grid-template-columns: 1fr 24px 1fr; }
.oc--compact.oc--vertical .oc-level--stack > .oc-node::before { left: -12px; width: 12px; }
.oc--compact.oc--vertical .oc-node--group-leaves::before { width: 12px; }
.oc--compact.oc--vertical .oc-node--group-leaves > .oc-level--stack { grid-template-columns: 0 24px auto; }

/* Функциональное подчинение — пунктир */
.oc--vertical .oc-node--functional::after { border-left-style: dashed; }
.oc--vertical .oc-level--stack > .oc-node--functional::before, .oc--horizontal .oc-node--functional::before { border-bottom-style: dashed; }

/* Слева направо */
.oc--horizontal .oc-level { flex-direction: column; padding: 0 0 0 var(--oc-gap); justify-content: center; }
.oc--horizontal .oc-root { padding-left: 0; }
.oc--horizontal .oc-node { flex-direction: row; align-items: center; padding: 6px 0 6px var(--oc-gap); }
.oc--horizontal .oc-node::before { content: ''; position: absolute; left: 0; top: 0; width: var(--oc-gap); height: 50%; border-left: 1.5px solid var(--oc-line); border-bottom: 1.5px solid var(--oc-line); }
.oc--horizontal .oc-node::after { content: ''; position: absolute; left: 0; bottom: 0; height: 50%; border-left: 1.5px solid var(--oc-line); }
.oc--horizontal .oc-node:first-child::before { border-left: 0; }
.oc--horizontal .oc-node:last-child::after { border: 0; }
.oc--horizontal .oc-node:last-child::before { border-bottom-left-radius: 10px; }
.oc--horizontal .oc-node:first-child:not(:only-child)::after { border-top-left-radius: 10px; border-top: 1.5px solid var(--oc-line); height: calc(50% + 0.75px); }
.oc--horizontal .oc-node:first-child:not(:only-child)::before { border-bottom: 0; }
.oc--horizontal .oc-level .oc-level::before { content: ''; position: absolute; left: 0; top: 50%; width: var(--oc-gap); border-top: 1.5px solid var(--oc-line); }
.oc--horizontal .oc-root > .oc-node { padding-left: 0; }
.oc--horizontal .oc-root > .oc-node::before, .oc--horizontal .oc-root > .oc-node::after { display: none; }
.oc--horizontal .oc-node--path::before, .oc--horizontal .oc-node--path::after { border-color: var(--oc-path) !important; }
.oc--horizontal .oc-level--path::before { border-color: var(--oc-path) !important; }
</style>

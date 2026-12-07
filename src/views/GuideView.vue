<script setup>
/** Онлайн-руководство пользователя: та же статья, что в PDF и DOCX
 * (docs/manuals/guide.md), с поиском по разделам, оглавлением и переходом
 * по якорям. Внутренние ссылки ведут в разделы портала без перезагрузки
 * (перехват кликов по data-spa-link), рисунок открывается на весь экран. */
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import Lightbox from '../components/common/Lightbox.vue'
import { guide } from '../docs/guide'
import { guideDocxName, guideDocxUrl, guidePdfName, guidePdfUrl } from '../docs/guidePdf'

const route = useRoute()
const router = useRouter()
const doc = guide()
const articleEl = ref(null)
const query = ref('')
const activeId = ref(doc.headings[0]?.id || '')
const zoomedShot = ref(null)
// Текст каждого раздела — для поиска не только по заголовкам
const sectionText = ref({})

// Ключи разделов старой ссылки ?section=… — на заголовки статьи
const SECTION_TITLES = {
  start: 'Начало работы',
  search: 'Поиск по порталу',
  employees: 'Сотрудники',
  structure: 'Структура компании',
  announcements: 'Извещения',
  documents: 'Документы и положения',
  correspondence: 'Корреспонденция',
  calendar: 'Календарь',
  analytics: 'Аналитика',
  duties: 'Обязанности',
  rights: 'Права и роли',
  products: 'Продукты линейки и вход',
  administration: 'Администрирование',
}

const tocHeadings = computed(() => doc.headings.filter((heading) => heading.level <= 2))
const tocItems = computed(() => {
  const needle = query.value.trim().toLowerCase()
  if (!needle) return tocHeadings.value
  return doc.headings
    .filter((heading) => heading.level <= 3 && (
      heading.text.toLowerCase().includes(needle) || (sectionText.value[heading.id] || '').includes(needle)
    ))
    .map((heading) => ({ ...heading, match: heading.text.toLowerCase().includes(needle) }))
})
const subtitle = computed(() => [doc.meta.subtitle, doc.meta.date].filter(Boolean).join(' · '))

function headingElements() {
  return [...(articleEl.value?.querySelectorAll('h1, h2, h3') || [])]
}

function collectSectionText() {
  const texts = {}
  for (const heading of headingElements()) {
    let text = ''
    for (let node = heading.nextElementSibling; node && !/^H[1-3]$/.test(node.tagName); node = node.nextElementSibling) text += ` ${node.textContent}`
    texts[heading.id] = text.toLowerCase()
  }
  sectionText.value = texts
}

// Иллюстрации загружаются по мере прокрутки и сдвигают текст: после перехода
// к разделу его положение поправляется при загрузке картинок.
const PIN_MS = 4000
let pinned = null

function resolveSection(key) {
  if (!key) return ''
  const byId = doc.headings.find((heading) => heading.id === key)
  if (byId) return byId.id
  const title = SECTION_TITLES[key]
  if (!title) return ''
  const byTitle = doc.headings.find((heading) => heading.text === title)
  return byTitle ? byTitle.id : ''
}

function sectionKeyFor(id) {
  const heading = doc.headings.find((item) => item.id === id)
  if (!heading) return ''
  const entry = Object.entries(SECTION_TITLES).find(([, title]) => title === heading.text)
  return entry ? entry[0] : ''
}

function go(id) {
  const target = document.getElementById(id)
  if (!target) return
  target.scrollIntoView({ block: 'start' })
  pinned = { id, until: Date.now() + PIN_MS }
  activeId.value = id
  const params = { ...route.query }
  const key = sectionKeyFor(id)
  if (key) params.section = key
  else delete params.section
  router.replace({ query: params, hash: `#${id}` })
}

function onImageLoad(event) {
  if (event.target.tagName !== 'IMG' || !pinned) return
  if (Date.now() > pinned.until) { pinned = null; return }
  document.getElementById(pinned.id)?.scrollIntoView({ block: 'start' })
}

function unpin() { pinned = null }

// Ссылки статьи: разделы портала — переход по SPA без перезагрузки;
// ссылки на разделы руководства (?section=…) — переход к якорю;
// рисунок — полноэкранный просмотр.
function onArticleClick(event) {
  const link = event.target.closest('a[data-spa-link]')
  if (link) {
    event.preventDefault()
    const href = link.getAttribute('href') || ''
    if (href.startsWith('/guide')) {
      const match = href.match(/[?&]section=([^&#]+)/)
      const id = resolveSection(match ? decodeURIComponent(match[1]) : '')
      if (id) { go(id); return }
    }
    router.push(href)
    return
  }
  const anchor = event.target.closest('a[href^="#"]')
  if (anchor) {
    event.preventDefault()
    go(decodeURIComponent(anchor.getAttribute('href').slice(1)))
    return
  }
  const img = event.target.closest('figure.rt-figure img')
  if (img) {
    const src = img.getAttribute('src') || ''
    zoomedShot.value = {
      src,
      title: img.getAttribute('alt') || 'Скриншот',
      name: src.split('/').pop() || '',
    }
  }
}

function onKeydown(event) {
  if (['PageUp', 'PageDown', 'ArrowUp', 'ArrowDown', 'Home', 'End', ' '].includes(event.key)) unpin()
}

let observer = null
onMounted(async () => {
  await nextTick()
  collectSectionText()
  const section = typeof route.query.section === 'string' ? route.query.section : ''
  const id = resolveSection(section) || (route.hash ? decodeURIComponent(route.hash.slice(1)) : '')
  if (id) go(id)
  window.addEventListener('keydown', onKeydown)
  if (typeof IntersectionObserver === 'undefined') return
  // Текущий раздел — последний заголовок, поднявшийся в верхнюю треть экрана
  observer = new IntersectionObserver((entries) => {
    const visible = entries.filter((entry) => entry.isIntersecting).map((entry) => entry.target.id)
    if (visible.length) activeId.value = visible[0]
  }, { rootMargin: '0px 0px -70% 0px' })
  for (const heading of headingElements()) observer.observe(heading)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  window.removeEventListener('keydown', onKeydown)
})

const activeTocId = computed(() => {
  // Подсвечивается раздел оглавления, в который входит текущий подраздел
  const index = doc.headings.findIndex((heading) => heading.id === activeId.value)
  for (let i = index; i >= 0; i--) if (doc.headings[i].level <= 2) return doc.headings[i].id
  return ''
})
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Руководство пользователя</h2>
      <div v-if="subtitle" class="view-subtitle">{{ subtitle }}</div>
    </div>
    <div class="guide-actions">
      <a class="btn btn-sm" :href="guidePdfUrl" target="_blank" rel="noopener"><AppIcon name="external" :size="13" />Открыть PDF</a>
      <a class="btn btn-sm btn-primary" :href="guidePdfUrl" :download="guidePdfName"><AppIcon name="download" :size="13" />Скачать PDF</a>
      <a class="btn btn-sm" :href="guideDocxUrl" :download="guideDocxName"><AppIcon name="download" :size="13" />Скачать DOCX</a>
    </div>
  </div>

  <div class="guide-layout">
    <nav class="card guide-nav" aria-label="Разделы руководства">
      <label class="guide-search">
        <AppIcon name="search" :size="13" />
        <input v-model="query" type="search" placeholder="Найти в руководстве" aria-label="Найти в руководстве" />
      </label>
      <p v-if="query && !tocItems.length" class="guide-nav-empty">Ничего не найдено</p>
      <ul class="guide-nav-list">
        <li v-for="heading in tocItems" :key="heading.id">
          <a
            class="guide-nav-item"
            :class="[{ active: !query && heading.id === activeTocId, match: query && heading.match }, `guide-nav-level-${heading.level}`]"
            :href="`#${heading.id}`"
            @click.prevent="go(heading.id)"
          >{{ heading.text }}</a>
        </li>
      </ul>
    </nav>

    <article class="card guide-article" @wheel.passive="unpin" @touchmove.passive="unpin">
      <select class="guide-select" :value="activeTocId" aria-label="Перейти к разделу" @change="go($event.target.value)">
        <option v-for="heading in tocHeadings" :key="heading.id" :value="heading.id">{{ heading.level === 2 ? '— ' : '' }}{{ heading.text }}</option>
      </select>
      <!-- Содержимое — собственный документ портала, текст экранирован (utils/markdown) -->
      <!-- eslint-disable-next-line vue/no-v-html -->
      <div ref="articleEl" class="guide-body" @click="onArticleClick" @load.capture="onImageLoad" v-html="doc.html" />
    </article>
  </div>

  <Lightbox
    v-if="zoomedShot"
    :src="zoomedShot.src"
    :title="zoomedShot.title"
    :download-name="zoomedShot.name"
    @close="zoomedShot = null"
  />
</template>

<style scoped>
.guide-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.guide-actions .btn { text-decoration: none; }

.guide-layout {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
.guide-nav { padding: 8px; position: sticky; top: 12px; max-height: calc(100vh - 120px); overflow-y: auto; }
.guide-search {
  display: flex; align-items: center; gap: 6px;
  padding: 6px 8px; margin-bottom: 8px;
  border: 1px solid var(--color-border); border-radius: var(--radius-sm);
  color: var(--color-text-muted);
}
.guide-search input {
  border: 0; outline: none; background: transparent; font: inherit; font-size: 12.5px;
  width: 100%; color: var(--color-text); padding: 0;
}
.guide-search:focus-within { border-color: var(--color-primary); }
.guide-nav-list { list-style: none; margin: 0; padding: 0; }
.guide-nav-item {
  display: block; padding: 6px 8px; border-radius: var(--radius-sm);
  color: var(--color-text); text-decoration: none; font-size: 12.5px; line-height: 1.35;
}
.guide-nav-item:hover { background: #f0f2f8; }
html[data-theme='dark'] .guide-nav-item:hover { background: #232b37; }
.guide-nav-level-1 { font-weight: 600; margin-top: 4px; }
.guide-nav-level-2 { padding-left: 18px; color: var(--color-text-muted); }
.guide-nav-level-3 { padding-left: 28px; color: var(--color-text-muted); font-size: 12px; }
.guide-nav-item.active { background: var(--color-primary); color: #fff; }
.guide-nav-item.match { background: #eaf0ff; color: #3456c8; font-weight: 600; }
html[data-theme='dark'] .guide-nav-item.match { background: #24304a; color: #8aa9ff; }
.guide-nav-empty { margin: 6px 8px; font-size: 12.5px; color: var(--color-text-muted); }
.guide-article { padding: 18px 22px; }
.guide-select { display: none; }

/* отрендеренный markdown статьи */
.guide-body { font-size: 13.5px; line-height: 1.7; }
.guide-body :deep(h1) {
  font-size: 19px; margin: 28px 0 10px; padding-top: 18px;
  border-top: 1px solid var(--color-border); scroll-margin-top: 12px;
}
.guide-body :deep(h1:first-child) { border-top: 0; padding-top: 0; margin-top: 0; }
.guide-body :deep(h2) { font-size: 16px; margin: 20px 0 8px; scroll-margin-top: 12px; }
.guide-body :deep(h3) { font-size: 14px; margin: 16px 0 6px; scroll-margin-top: 12px; }
.guide-body :deep(h4) { font-size: 13.5px; margin: 16px 0 6px; scroll-margin-top: 12px; }
.guide-body :deep(p) { margin: 0 0 10px; }
.guide-body :deep(ul), .guide-body :deep(ol) { margin: 0 0 12px; padding-left: 22px; }
.guide-body :deep(li) { margin-bottom: 4px; }
.guide-body :deep(a) { color: var(--color-primary); text-decoration: none; }
.guide-body :deep(a:hover) { text-decoration: underline; }
.guide-body :deep(code) { background: #f0f2f8; border-radius: 4px; padding: 1px 5px; font-size: 12.5px; }
.guide-body :deep(blockquote) {
  margin: 12px 0; padding: 10px 14px; border-left: 3px solid var(--color-primary);
  background: #f3f6ff; border-radius: 0 8px 8px 0;
}
.guide-body :deep(hr) { border: 0; border-top: 1px solid var(--color-border); margin: 20px 0; }

/* таблицы: ширина не ломает вёрстку на телефоне */
.guide-body :deep(.md-table) { overflow-x: auto; margin: 0 0 14px; }
.guide-body :deep(table) { border-collapse: collapse; width: 100%; font-size: 12.5px; }
.guide-body :deep(th), .guide-body :deep(td) {
  border: 1px solid var(--color-border); padding: 6px 10px; text-align: left; vertical-align: top;
}
.guide-body :deep(th) { background: #f4f6fb; font-weight: 600; }
html[data-theme='dark'] .guide-body :deep(th) { background: #202734; }
html[data-theme='dark'] .guide-body :deep(code) { background: #202734; }
html[data-theme='dark'] .guide-body :deep(blockquote) { background: #1c2432; }

/* скриншоты: рамка, подпись, клик — полный размер */
.guide-body :deep(figure.rt-figure) {
  margin: 14px 0 18px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  overflow: hidden;
  background: var(--color-surface);
}
.guide-body :deep(figure.rt-figure img) {
  display: block;
  width: 100%;
  cursor: zoom-in;
}
.guide-body :deep(figure.rt-figure figcaption) {
  padding: 7px 12px;
  font-size: 12px;
  color: var(--color-text-muted);
  border-top: 1px solid var(--color-border);
}

@media (max-width: 900px) {
  .guide-layout { grid-template-columns: minmax(0, 1fr); }
  .guide-nav { display: none; }
  .guide-select {
    display: block; width: 100%; margin-bottom: 12px; padding: 8px 10px;
    border: 1px solid var(--color-border); border-radius: var(--radius-sm);
    background: var(--color-surface); color: var(--color-text); font: inherit; font-size: 13px;
  }
  .guide-article { padding: 12px 14px; }
  .guide-actions { width: 100%; }
  .guide-actions .btn { flex: 1; justify-content: center; }
}
</style>

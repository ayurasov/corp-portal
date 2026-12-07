import { createRouter, createWebHistory } from 'vue-router'

import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'

// Последний рабочий раздел пользователя: корень приложения открывает его
// (паттерн todo-planner). Публичные экраны не запоминаем.
const LAST_ROUTE_KEY = 'cp.lastRoute'

const routes = [
  // Корень ведёт на последний рабочий раздел (запоминается в afterEach),
  // а не всегда на «Главную»
  { path: '/', redirect: (to) => rootRedirect(to) },
  { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { public: true } },
  // Мастер первого запуска (фаза 14): пустая база → организация и администратор
  { path: '/setup', name: 'setup', component: () => import('../views/SetupView.vue'), meta: { public: true } },
  {
    path: '/home',
    name: 'home',
    component: () => import('../views/HomeView.vue'),
    meta: { title: 'Главная' },
  },
  {
    path: '/employees',
    name: 'employees',
    component: () => import('../views/EmployeesView.vue'),
    meta: { title: 'Сотрудники' },
  },
  {
    path: '/policies',
    name: 'policies',
    component: () => import('../views/PoliciesView.vue'),
    meta: { title: 'Внутренняя политика' },
  },
  {
    path: '/duties',
    name: 'duties',
    component: () => import('../views/DutiesView.vue'),
    meta: { title: 'Функциональные обязанности' },
  },
  // Корпоративные реестры компании (v1.5.0)
  {
    path: '/counterparties',
    name: 'counterparties',
    component: () => import('../views/CounterpartiesView.vue'),
    meta: { title: 'Контрагенты' },
  },
  {
    path: '/software',
    name: 'software',
    component: () => import('../views/SoftwareView.vue'),
    meta: { title: 'Программное обеспечение' },
  },
  {
    path: '/infrastructure',
    name: 'infrastructure',
    component: () => import('../views/InfrastructureView.vue'),
    meta: {
      title: 'Инфраструктура',
      // Реестр серверов открыт только с отдельным полномочием
      requiresCapability: ['infra.view'],
    },
  },
  {
    path: '/media',
    name: 'media',
    component: () => import('../views/MediaView.vue'),
    meta: { title: 'Контроль СМИ' },
  },
  {
    path: '/stands',
    name: 'stands',
    component: () => import('../views/StandsView.vue'),
    meta: { title: 'Демо-стенды' },
  },
  {
    path: '/documents',
    name: 'documents',
    component: () => import('../views/DocumentsView.vue'),
    meta: { title: 'Документы' },
  },
  {
    path: '/announcements',
    name: 'announcements',
    component: () => import('../views/AnnouncementsView.vue'),
    meta: { title: 'Извещения' },
  },
  {
    path: '/correspondence',
    name: 'correspondence',
    component: () => import('../views/CorrespondenceView.vue'),
    meta: { title: 'Корреспонденция' },
  },
  {
    path: '/calendar',
    name: 'calendar',
    component: () => import('../views/CalendarView.vue'),
    meta: { title: 'Календарь' },
  },
  {
    path: '/products',
    name: 'products',
    component: () => import('../views/ProductsView.vue'),
    meta: { title: 'Продукты' },
  },
  {
    path: '/guide',
    name: 'guide',
    component: () => import('../views/GuideView.vue'),
    meta: { title: 'Руководство' },
  },
  {
    path: '/structure',
    name: 'structure',
    component: () => import('../views/StructureView.vue'),
    meta: { title: 'Структура компании' },
  },
  {
    path: '/analytics',
    name: 'analytics',
    component: () => import('../views/DashboardView.vue'),
    meta: { title: 'Аналитика' },
  },
  {
    path: '/admin',
    name: 'admin',
    component: () => import('../views/AdminView.vue'),
    meta: {
      title: 'Администрирование',
      // Раздел открыт владельцу любого полномочия, которое даёт доступ к его
      // вкладкам: раньше вход был только по роли администратора, и сотрудник
      // с правом смотреть аудит не мог попасть в раздел.
      requiresCapability: ['users.manage', 'org.manage', 'settings.manage',
        'integrations.manage', 'audit.view'],
    },
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('../views/SettingsView.vue'),
    meta: { title: 'Настройки' },
  },
  // Печатные формы (v1.6.1): открываются без оболочки портала — только лист.
  {
    path: '/print/employee/:id',
    name: 'print-employee',
    component: () => import('../views/PrintEmployeeView.vue'),
    meta: { title: 'Карточка сотрудника', print: true },
  },
  {
    path: '/print/registry/:name',
    name: 'print-registry',
    component: () => import('../views/PrintRegistryView.vue'),
    meta: { title: 'Печать реестра', print: true },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

/** Известный маршрут (не заглушка «/:pathMatch(.*)*») */
function isKnownPath(path) {
  const resolved = router.resolve(path)
  return resolved.matched.length > 0 && Boolean(resolved.name)
}

/**
 * Куда ведёт корень: на последний рабочий раздел пользователя.
 * Параметры адреса (глубокие ссылки ?employee=, ?department=, ?manager=)
 * переносятся на восстановленный раздел.
 */
function rootRedirect(to) {
  const saved = localStorage.getItem(LAST_ROUTE_KEY) || ''
  const path = saved.split('?')[0]
  const target = path && path !== '/' && isKnownPath(path) ? path : '/home'
  return { path: target, query: to.query, hash: to.hash }
}

// Последняя не-публичная страница: после входа и открытия корня приложение
// возвращается на неё, а не всегда на «Главную»
router.afterEach((to) => {
  if (!to.meta?.public && to.path !== '/') localStorage.setItem(LAST_ROUTE_KEY, to.path)
})

// Состояние первого запуска спрашиваем один раз за сессию: после настройки
// мастер закрывается на сервере, флаг кэшируется до перезагрузки страницы
let setupState = null
async function loadSetupState() {
  if (setupState === null) {
    try {
      setupState = await repo.setupStatus()
    } catch {
      setupState = { configured: true } // портал недоступен — обычный порядок входа
    }
  }
  return setupState
}

/** Понятное локальное сообщение о закрытом разделе */
function notifyAccessDenied(sectionTitle, requirement) {
  useToastStore().push(
    requirement
      ? `Раздел «${sectionTitle}» недоступен: нужно полномочие «${requirement}»`
      : `Раздел «${sectionTitle}» доступен только пользователям с ролью «Администратор»`,
    'error',
    6000,
  )
}

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  const setup = await loadSetupState()
  if (!setup.configured && to.name !== 'setup') return { name: 'setup' }
  if (setup.configured && to.name === 'setup') return { name: 'login' }
  if (!auth.loaded) await auth.bootstrap()
  // Публичные экраны (вход, мастер настройки) не требуют сессии
  const isPublic = to.meta?.public === true
  if (!isPublic && !auth.isAuthenticated) {
    return { name: 'login', query: to.fullPath !== '/' ? { redirect: to.fullPath } : {} }
  }
  if (isPublic && auth.isAuthenticated && to.name === 'login') return { name: 'home' }
  const sectionTitle = to.meta?.title || to.name || to.path
  if (to.meta?.requiresAdmin && !auth.isAdmin) {
    notifyAccessDenied(sectionTitle)
    return { name: 'home' }
  }
  // Раздел, открытый владельцу полномочия (users.manage, org.manage и т. п.)
  const required = to.meta?.requiresCapability
  if (required) {
    const capabilities = Array.isArray(required) ? required : [required]
    if (!capabilities.some((capability) => auth.can(capability))) {
      notifyAccessDenied(sectionTitle, capabilities.join('» или «'))
      return { name: 'home' }
    }
  }
  document.title = to.meta.title ? `${to.meta.title} — Корпоративный портал` : 'Корпоративный портал'
})

export default router

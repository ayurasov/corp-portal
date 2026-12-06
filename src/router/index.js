import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '../stores/authStore'

const routes = [
  { path: '/login', name: 'login', component: () => import('../views/LoginView.vue') },
  {
    path: '/',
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
    path: '/analytics',
    name: 'analytics',
    component: () => import('../views/DashboardView.vue'),
    meta: { title: 'Аналитика' },
  },
  {
    path: '/admin',
    name: 'admin',
    component: () => import('../views/AdminView.vue'),
    meta: { title: 'Администрирование', requiresAdmin: true },
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) await auth.bootstrap()
  if (to.name !== 'login' && !auth.isAuthenticated) {
    return { name: 'login', query: to.fullPath !== '/' ? { redirect: to.fullPath } : {} }
  }
  if (to.name === 'login' && auth.isAuthenticated) return { name: 'home' }
  if (to.meta.requiresAdmin && !auth.isAdmin) return { name: 'home' }
  document.title = to.meta.title ? `${to.meta.title} — Корпоративный портал` : 'Корпоративный портал'
})

export default router

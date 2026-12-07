# Handoff: корпоративный портал «По Делу» → MiniMax M4

Дата: 2026-12-07. Версия на момент передачи: **v1.2.0** (коммит 9f5f5c6).
Этот документ — единственная точка входа для новой сессии: прочитай его целиком,
прежде чем что-либо менять. Первый промпт для сессии — `docs/PROMPT-m4.md`.

---

## 1. Контекст: что это и зачем

Продуктовая линейка «По Делу»: **todo-planner** (задачи, эталон дизайна и паттернов),
**vacation-planner** (отпуска, NestJS), **corp-portal** (этот репозиторий —
корпоративный портал: сотрудники, структура, документы, корреспонденция,
календарь, аналитика). corp-portal — поставщик орг-данных для линейки
(API `/api/integrations/v1/org-structure|employees|announcements|documents`).

Портал собран переносом данных со старого портала (SharePoint 2007, хост `bps-dc`,
доступ **строго read-only** через WireGuard) и доведением UI до ДНК todo-planner.

**Цель передачи M4:** перепроверить источник данных и качество собранного
приложения, привести портал в соответствие семейству todo-planner по всем
аспектам: «Что нового», единая работа со структурой компании и сотрудниками,
вылизанность визуала, максимально элегантные руководства.

## 2. Репозитории, стенды, доступы

| Что | Где |
| --- | --- |
| Репозиторий | `/home/ayurasov/corp-portal` (git: `gitea` = http://localhost:3000/ayurasov/corp-portal.git, `origin` = https://github.com/ayurasov/corp-portal.git; пушить в оба) |
| Стенд портала | http://192.168.2.129:4090 (docker compose на этой машине; логин тест-админа `admin` / `admin123`) |
| Эталон | `/home/ayurasov/todo-planner` (стенд :39665) — дизайн-система, паттерны, «Что нового», руководство |
| vacation-planner | `/home/ayurasov/vacation-planner` — **стенд остановлен пользователем, НЕ перезапускать без явного одобрения**. Нужен только его `node_modules/playwright` (см. §6) |
| Старый портал | `bps-dc`, доступ read-only (WireGuard). Креды и скрипты — в `~/corp-portal-research/scripts/*.sh`; секреты интеграций — в `~/.secrets/corp-portal-integration-keys.env`. **Секреты не копировать в репозиторий и в промпты** |
| Сырьё выгрузок | `~/corp-portal-research` (SOAP/GET выгрузки List13/List17/List37/List66/DocLib2/DocLib3, манифест вложений) — в git не попадает |

## 3. Стек и сборка

- **Бэкенд:** Flask (factory + blueprints), SQLAlchemy, Alembic с `AUTO_MIGRATE`
  на старте контейнера, Flask-Session (cookies), CSRF `X-CSRF-Token`, Flask-Limiter.
  Postgres 16 (`corp-portal-db-1`), схема через миграции `backend/migrations/`
  (последняя — 0010). LibreOffice headless в образе — конвертация Office→PDF
  (`app/services/preview_service.py`, кэш `instance/preview_cache` по sha256).
- **Фронт:** Vue 3 + Pinia + vue-router, vite-сборка. ECharts 6 (аналитика),
  Capacitor 7 (Android, `android/`, `capacitor.config.ts`, пакет `ru.podelu.corpportal`).
- **Контейнеры:** `docker compose up -d --build backend frontend`
  (db стартует сама; `backup-1` — ежедневный pg_dump). nginx во фронт-контейнере
  отдаёт статику и проксирует `/api`.

Команды:

```bash
cd /home/ayurasov/corp-portal
npm run build                      # сборка фронта (упадёт тихо только на очевидных ошибках — смотри warnings!)
docker compose up -d --build frontend   # деплой фронта
docker compose up -d --build backend    # деплой бэка (читает backend/RELEASES.md из образа)
# тесты бэка (venv пересоздать, если /tmp/cp_venv удалён):
cd backend && python3 -m venv /tmp/cp_venv && /tmp/cp_venv/bin/pip install -e .[dev] -q
/tmp/cp_venv/bin/python -m pytest tests/ -q     # на v1.2.0: 32 passed
```

Логи: `docker logs corp-portal-backend-1 --since 10m`. Live-проверка см. §6.

## 4. Что уже сделано (краткая история, детали — в git log и RELEASES.md)

- v0.2.0 — дизайн-система из todo-planner (токены, AppIcon, ModalBase, сайдбар+топбар), карточка сотрудника, каталог, обогащение данных с bps-dc.
- v0.3.0 — файловое хранилище (чанки+sha256), документы, внутренняя политика, извещения, админка, полномочия, настройки, интеграционные ключи, открытое API v1.
- v0.4.x — Alembic, тесты, keyset-пагинация.
- v1.0.0 — мастер первого запуска, backup-sidecar.
- v1.1.0 — CRUD сотрудников (+фото, скрытие), сортировки во всех реестрах (`useTableSort`/`SortTh`), вложения корреспонденции и положений, расширенный глобальный поиск, структура компании (дерево), руководство, «Что нового», Capacitor-приложение, комплект реестра ПО (`docs/registry/*.md` + `tools/docs/build_registry.mjs`).
- v1.2.0 — fullscreen у всех модалок (кнопка + клавиша F), «Что нового» кнопкой внизу сайдбара (модалка с «героем» релиза), общий `FilePreviewModal` (pdf/картинки/Office→PDF с blob-URL), руководство 2.0 (markdown-рендер, скриншоты `public/guide/*.png`, SPA-переходы), фикс nginx-редиректа (см. §7).

Релизная политика: изменения фиксируются в `backend/RELEASES.md` (Keep a Changelog),
парсится бэком (`app/portal/releases.py`), фронт берёт `/api/releases`.
Бейдж «новое» гаснет по `localStorage.cp.seenRelease`.

## 5. Источник данных bps-dc — что перенесено и чем проверять

Обогатители лежат в `backend/scripts/` (enrich_missing_positions.py,
enrich_duties.py, import_policy_attachments.py). Ожидаемые объёмы:

| Данные | Откуда | Объём |
| --- | --- | --- |
| Сотрудники | DocLib3 | 115 активных, у **всех** есть должность и фото |
| Должности | DocLib3/List37 | справочник positions |
| Режимы работы | List66 | 118 записей → work_format office/hybrid/remote |
| Обязанности | List13 | 176 записей с описаниями |
| Положения | List17 | реестр PolicyDocument |
| Файлы политики | DocLib2 | 52 файла |
| Вложения положений | List17 Attachments | 15 файлов (манифест `~/corp-portal-research/l17_attachments/manifest.json`) |

Перепроверка источника (задача M4): свериться со старым порталом (read-only!)
по счётчикам и выборочно по содержимому; проверить, что ничего не потерялось
и в портале нет дубликатов/битых имён. Все скрипты обращений к bps-dc —
только GET/PROPFIND/SOAP GetListItems.

## 6. Живая проверка UI (обязательная часть Definition of Done)

Chromium playwright живёт в vacation-planner (см. §2), executablePath обязателен:

```bash
node tools/ui/review_ui.mjs        # 32 проверки: страницы, модалки, что нового, руководство, предпросмотры
node tools/ui/shoot_guide.mjs      # пересъёмка скриншотов руководства в public/guide/ (после изменений UI!)
node tools/ui/check_modal_geom.mjs # геометрия: прижатие кнопок, рост предпросмотра по высоте
```

Скрипты логинятся `admin/admin123` на :4090. Скриншоты руководства — часть
продукта: после каждого заметного изменения разделов пересними и пересобери фронт.

## 7. Грабли, на которые уже наступили (не повторять)

1. **Vite пропускает необъявленные идентификаторы** (забытый `import { computed }`) —
   сборка зелёная, в рантайме пустая страница. Перед каждым деплоем:
   `grep -rn "computed\|ref(" src --include="*.vue" | head` не спасёт — спасает
   `node tools/ui/review_ui.mjs` (ловит pageerror).
2. **`.dockerignore` критичен**: без него `COPY . .` затирает `node_modules`
   в образе → рантайм-краши ECharts (`getOptionCategoryInterval is not defined`).
3. **Pinia: два блока `actions:` в одном store** — второй молча затирает первый
   (было в authStore — шесть пустых страниц).
4. **Модалки без `v-if`** на ModalBase — постоянный невидимый overlay поверх страницы.
5. **nginx за прокси с внешним портом**: появление каталога `/guide/` в статике
   включало 301 `absolute_redirect` **без порта** → браузер уходил на чужой
   сервис :80. Уже чинится (`absolute_redirect off`, `try_files $uri /index.html`),
   но любое новое имя каталога в `public/` = риск. Правило: SPA-роуты не должны
   совпадать по имени с каталогами статики.
6. **SQLite-манеры не работают в Postgres**: `lower()` по-кириллице — сравнения
   делаем на стороне Python; имена с комбинируемым ударением U+030C —
   `unicodedata.normalize('NFC')`.
7. **iframe и спиннер**: если прятать iframe за `v-if`, пока «грузится» — событие
   `load` не наступит никогда (было в FilePreviewModal). Показывай overlay поверх
   или грузи через fetch→blob (как сейчас).
8. **GitHub DNS флапает** — пуш с retry-циклом (см. git log сессии).
9. **Playwright headless не рендерит встроенный PDF-вьюер** (iframe с pdf —
   тёмная область). Это не баг портала; проверяй наличие iframe, не картинку.
10. **Свёрнутое/развёрнутое состояние сайдбара** хранится в localStorage
    (`cp.*`) — при проверках сбрасывай `localStorage` перед reload.

## 8. Карта фронтенда (что где искать)

```
src/
  components/
    AppSidebar.vue            # меню; внизу «Что нового» (кнопка → WhatsNewModal)
    common/
      ModalBase.vue           # все модалки: Esc, фон, fullscreen (кнопка+F), fill-режим, wide
      FilePreviewModal.vue    # единый предпросмотр: pdf/картинки/Office (blob-URL)
      WhatsNewModal.vue       # «Что нового»: герой релиза + сворачиваемые версии
      Lightbox.vue  AppIcon.vue  SortTh.vue  SearchMultiSelect.vue  EmptyState.vue
    policies/PolicyDetailPanel.vue  EmployeeEditModal (в employees/)
    admin/* (UsersTab, AuditTab, IntegrationsTab, SettingsTab…)
  views/
    HomeView  EmployeesView (группировка/фильтры/CRUD)  StructureView (дерево)
    PoliciesView  DutiesView  DocumentsView  CorrespondenceView  CalendarView
    DashboardView (аналитика, ECharts)  GuideView (руководство)  AdminView  LoginView  SetupView
  stores/ (authStore, portalStore, appData, uiStore, toastStore, settingsStore)
  utils/ (richText.js — markdown-рендер с h/links/images; tableSort.js; avatar.js)
  repositories/http/apiClient.js   # cookie+CSRF, ApiError; repo.* в repositories/index
```

Бэк: `app/portal/routes.py` (основные API + search + structure),
`app/documents/`, `app/correspondence/`, `app/policies/`, `app/admin/`,
`app/auth/`, `app/integrations/`; `services/` (document_service — ACL
фокус-групп, preview_service, permission_service — CAPABILITIES);
`app/models.py` (Department.parent_id — дерево, DocumentFile — чанки-хранилище).

## 9. Эталон todo-planner — точки сверки для M4

| Аспект | В todo-planner | В corp-portal сейчас |
| --- | --- | --- |
| «Что нового» | `src/components/common/ReleaseNotesModal.vue`, парсит `docs/versions.md?raw` на фронте; релиз-ноуты в `docs/release-notes/vX.Y.Z.md` | `WhatsNewModal.vue` + бэк-парсер `backend/RELEASES.md` → `/api/releases`. Сверить UX: группировка, анимации, свёрнутость версий, бейдж |
| Руководство | `src/views/GuideView.vue` + `docs/manuals/` | `GuideView.vue`, контент в коде, скриншоты `public/guide/` |
| Структура/сотрудники | `OrgView.vue`, `DepartmentsView.vue`, `UsersView.vue`, `OrgImportView.vue` | `StructureView.vue` + CRUD в EmployeesView. Проверить единообразие: те же жесты, те же таблицы, тот же язык UI |
| Дизайн-токены | `src/style.css` | перенесены; сверить свежие правки todo-planner (мог добавиться новый токен/компонент) |
| Общие компоненты | `common/` (см. список в §8; есть ContextMenu, EntityHistoryModal, PresenceDot — у нас их нет) | заимствовать по мере надобности |

Принцип заимствования: **адаптировать, не копировать слепо** — убирать лишнее,
переименовывать под портал.

## 10. Задача M4: чеклист аудита и доведения

Приоритет 1 — **аудит (без изменений)**: пройти весь портал руками/скриптом,
сверить с todo-planner, составить отчёт расхождений с приоритетами.

Приоритет 2 — источник: перепроверить переносы §5 (счётчики + выборочная сверка).

Приоритет 3 — доведение (после аудита, релиз v1.3.0):
- визуал: выровнять отступы/типографику/состояния до уровня todo-planner,
  пройтись по тёмной теме и мобильной вёрстке (off-canvas меню, модалки);
- «Что нового»: привести к паттерну todo-planner (сравнить модалки бок о бок);
- структура+сотрудники: единая работа (переходы, названия, поведение таблиц
  и деревьев одинаковы); CRUD-консистентность (все сущности создаются/
  правятся/скрываются по единой схеме);
- руководство: полнота статей под все разделы, аккуратные скриншоты,
  рабочие переходы; руководство администратора (`docs/registry/` уже близко);
- качество: DashboardView-чанк 1.1 МБ (echarts) — code-split/manualChunks;
  дубли кода fmtSize/fmtDate по_views → utils; eslint-проход.

DoD каждого изменения: `npm run build` чистый (без новых warnings) →
`docker compose up -d --build` → `node tools/ui/review_ui.mjs` зелёный →
pytest 32+ passed → запись в RELEASES.md (новая версия) → при изменении видов
разделов — пересъёмка скриншотов руководства → коммит+пуш в gitea и origin
(retry при DNS) → короткий отчёт пользователю.

## 11. Открытые хвосты (известно, не сделано)

- У части записей корреспонденции нет сканов (данные, не баг) — можно
  подсветить в UI колонкой «вложение».
- Android-сборка Capacitor не пересобиралась после v1.2.0.
- Глобальный поиск не ищет по продуктам и структуре (расширение — по желанию).
- Нет vitest-тестов на новые компоненты (richText, tableSort покрыты косвенно).
- `docs/registry/*.md` версии 1.1.0 — при v1.3.0 обновить версии и
  перегенерировать (`node tools/docs/build_registry.mjs`).

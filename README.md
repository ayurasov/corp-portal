# Корпоративный портал — corp-portal v0.3.0

Корпоративный портал — продукт линейки «По Делу» (todo-planner). Название организации — настраиваемый параметр `VITE_ORG_NAME` (по умолчанию «Компания»): продукт не привязан к конкретной компании.
Стек и подходы переиспользованы из todo-planner: **Vue 3 + Pinia + Vue Router + Vite**
на фронтенде, **Flask + SQLAlchemy** на бэкенде, cookie-сессии с CSRF-защитой,
SQLite для разработки / PostgreSQL для стенда, Docker Compose.

Информационная модель воспроизводит действующий портал на bps-dc (SharePoint 2007):
справочник организации (сотрудники/отделы/должности/внутренние номера), реестры
внутренней политики (положения с жизненным циклом статусов) и функциональных
обязанностей, извещения. Исследование источника — `docs/research/SUMMARY.md`.

## Разделы MVP

- **Главная** — извещения, быстрый доступ к разделам;
- **Сотрудники** — каталог с фильтром по отделу и поиском, фото из карточек (раздаются только аутентифицированным);
- **Внутренняя политика** — реестр положений: тип, номер, статус действия/утверждения, фокус-группы, ответственный, версия;
- **Функциональные обязанности** — реестр по отделам и ответственным должностям.

## Локальная разработка

```bash
# backend (SQLite, http://127.0.0.1:5001)
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python wsgi.py

# frontend (http://localhost:5174, /api -> 5001)
npm install
npm run dev

# автономная UI-разработка без backend
VITE_API_MODE=mock npm run dev
```

Демо-учётки стенда: `admin / admin123`, `demo / demo123` (сменить после первого входа).

## Стенд в Docker

```bash
docker compose up -d --build
# портал: http://127.0.0.1:4090 — порт открыт на 0.0.0.0, доступен из локальной сети
# (с рабочей станции: http://<ip-сервера>:4090)
```

## Импорт справочника сотрудников из SharePoint

Выгрузка со старого портала (SOAP `GetListItems`, только чтение) и фото кладутся в
`backend/instance/` (каталог данных, вне git), затем локальный импорт:

```bash
cp parsed_employees_full.json backend/instance/import_employees.json
cp *.jpg backend/instance/photos/
docker compose exec backend python scripts/import_employees.py \
  --source instance/import_employees.json [--wipe-demo]
```

Фото (ПДн) раздаются только аутентифицированным: `GET /api/photos/<id>.jpg`.

## Тесты

```bash
cd backend && pytest          # API: аутентификация, разделы, фильтры
npm test                      # vitest: mock-репозитории
```

## Дорожная карта

- аутентификация через домен bps (AD/LDAP) — поле `User.auth_source` уже предусмотрено;
- импорт данных со старого портала (SOAP `Lists.asmx` — наработки в исследовании);
- файлы положений (аналог DocLib1/DocLib2), журнал корреспонденции, календарь;
- интеграции продуктов линейки (todo-planner ↔ corp-portal) по образцу «Пульса Проекта».

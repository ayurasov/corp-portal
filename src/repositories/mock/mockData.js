// Демо-данные mock-режима (автономная UI-разработка без backend) —
// соответствует backend/app/seed.py.

/**
 * Дерево структуры компании для mock-режима (v1.8.0): подразделения с
 * вложенностью, типами уровней, счётчиками и назначениями руководителей.
 * Порядок в списке — как у сервера: по (sortOrder, name) на каждом уровне.
 */
export const mockStructure = {
  version: 12,
  fingerprint: 'mock-структура-12',
  depth: 3,
  maxDepth: 10,
  departments: [
    {
      id: 1, name: 'Администрация', description: 'Аппарат управления компании',
      kind: 'department', sortOrder: 100, parentId: null, reportsToNone: true,
      directCount: 2, totalCount: 116, directReports: 0, staffWithoutLead: 0,
    },
    {
      id: 2, name: 'Служба персонала', description: 'Кадровое обеспечение и адаптация',
      kind: 'служба', sortOrder: 200, parentId: 1, reportsToNone: false,
      directCount: 9, totalCount: 9, directReports: 3, staffWithoutLead: 0,
    },
    {
      id: 3, name: 'ФинСлужба', description: 'Бухгалтерия, бюджет и отчётность',
      kind: 'служба', sortOrder: 300, parentId: null, reportsToNone: false,
      directCount: 12, totalCount: 12, directReports: 4, staffWithoutLead: 1,
    },
    {
      id: 4, name: 'ЮрСлужба', description: 'Правовая поддержка и договорная работа',
      kind: 'служба', sortOrder: 400, parentId: null, reportsToNone: false,
      directCount: 7, totalCount: 7, directReports: 2, staffWithoutLead: 0,
    },
    {
      id: 5, name: 'PR-служба', description: 'Внутренние и внешние коммуникации',
      kind: 'служба', sortOrder: 500, parentId: 1, reportsToNone: false,
      directCount: 5, totalCount: 5, directReports: 0, staffWithoutLead: 2,
    },
    {
      id: 6, name: 'ТехСлужба', description: 'ИТ-поддержка и эксплуатация систем',
      kind: 'служба', sortOrder: 600, parentId: null, reportsToNone: false,
      directCount: 15, totalCount: 15, directReports: 5, staffWithoutLead: 1,
    },
    {
      id: 7, name: 'AlterSoft (разработка)', description: 'Разработка и сопровождение продуктов',
      kind: 'отдел', sortOrder: 100, parentId: 6, reportsToNone: false,
      directCount: 11, totalCount: 11, directReports: 3, staffWithoutLead: 0,
    },
  ],
  /** Назначения руководителей: основной — с признаком isPrimary. */
  leads: [
    { id: 1, departmentId: 1, employeeId: 1, fullName: 'Александров Пётр Николаевич', position: 'Генеральный директор', isPrimary: true },
    { id: 2, departmentId: 2, employeeId: 2, fullName: 'Каменских Ирина Львовна', position: 'Специалист по кадрам', isPrimary: true },
    { id: 3, departmentId: 3, employeeId: 3, fullName: 'Соловьёва Мария Петровна', position: 'Бухгалтер', isPrimary: true },
    { id: 4, departmentId: 4, employeeId: 4, fullName: 'Гурьева Наталья Андреевна', position: 'Юрист', isPrimary: true },
    { id: 5, departmentId: 7, employeeId: 5, fullName: 'Юрасов Александр В. (демо)', position: 'Руководитель отдела разработки', isPrimary: true },
    { id: 6, departmentId: 7, employeeId: 6, fullName: 'Лебедев Максим Игоревич', position: 'Разработчик', isPrimary: false },
  ],
}

/**
 * Полный путь подразделения от корня: «Администрация / Служба персонала».
 * Путь нужен как подпись подразделения (сервер отдаёт его в поле path).
 */
export function mockDepartmentPath(departments, department) {
  const byId = new Map(departments.map((d) => [d.id, d]))
  const parts = []
  let current = department
  while (current) {
    parts.unshift(current.name)
    const parentId = current.parentId
    current = parentId === undefined || parentId === null ? null : byId.get(parentId)
  }
  return parts.join(' / ')
}

export const mockDirectories = {
  // Отделы берём из дерева структуры — чтобы список и дерево совпадали.
  departments: mockStructure.departments.map((d) => ({
    id: d.id, name: d.name, description: d.description, parentId: d.parentId,
    kind: d.kind, sortOrder: d.sortOrder, reportsToNone: d.reportsToNone,
    path: mockDepartmentPath(mockStructure.departments, d),
  })),
  positions: [
    'Генеральный директор', 'Специалист по кадрам', 'Бухгалтер', 'Юрист',
    'Системный администратор', 'Разработчик', 'Руководитель отдела разработки',
  ].map((name, i) => ({ id: i + 1, name })),
}

export const mockEmployees = [
  ['Александров Пётр Николаевич', 'Администрация', 1, 'Генеральный директор', '100'],
  ['Каменских Ирина Львовна', 'Служба персонала', 2, 'Специалист по кадрам', '210'],
  ['Соловьёва Мария Петровна', 'ФинСлужба', 3, 'Бухгалтер', '310'],
  ['Гурьева Наталья Андреевна', 'ЮрСлужба', 4, 'Юрист', '410'],
  ['Юрасов Александр В. (демо)', 'AlterSoft (разработка)', 7, 'Руководитель отдела разработки', '710'],
  ['Лебедев Максим Игоревич', 'AlterSoft (разработка)', 7, 'Разработчик', '711'],
].map(([fullName, department, departmentId, position, phoneExt], i) => ({
  id: i + 1,
  fullName,
  department,
  departmentId,
  position,
  phoneExt,
  email: `${fullName.split()[0].toLowerCase()}@demo.local`,
  workMode: 'Пн–Пт 9:00–18:00',
  location: 'Головной офис',
  photoUrl: null,
}))

/**
 * Линии функционального подчинения (демо-данные): сотрудник → руководитель.
 * Период задаёт срок действия; незаданная граница — бессрочная сторона.
 * Есть и действующие линии, и завершённые — карточка показывает обе.
 */
export const mockReportingLines = [
  {
    id: 1, employeeId: 6, employeeName: 'Лебедев Максим Игоревич',
    managerId: 5, managerName: 'Юрасов Александр В. (демо)', kind: 'functional',
    startsAt: '2025-01-10', endsAt: '2025-01-20',
    comment: 'Ведение релиза до возвращения руководителя из отпуска',
    createdAt: '2025-01-05T09:00:00',
  },
  {
    id: 2, employeeId: 5, employeeName: 'Юрасов Александр В. (демо)',
    managerId: 1, managerName: 'Александров Пётр Николаевич', kind: 'functional',
    startsAt: '2024-01-01', endsAt: null,
    comment: 'Оперативное управление разработкой',
    createdAt: '2024-01-01T10:00:00',
  },
  {
    id: 3, employeeId: 2, employeeName: 'Каменских Ирина Львовна',
    managerId: 1, managerName: 'Александров Пётр Николаевич', kind: 'functional',
    startsAt: null, endsAt: '2024-12-31',
    comment: 'Совместное руководство кадровыми вопросами',
    createdAt: '2024-06-01T10:00:00',
  },
]

/**
 * Замещения (демо-данные): кто замещает кого и в какой период.
 * Период с открытым концом — действующее замещение.
 */
export const mockActing = [
  {
    id: 1, actingEmployeeId: 4, actingName: 'Гурьева Наталья Андреевна',
    forEmployeeId: 5, forName: 'Юрасов Александр В. (демо)',
    startsAt: '2025-11-02', endsAt: '2025-11-16',
    comment: 'Замещение на время отпуска',
    createdAt: '2025-10-28T09:00:00',
  },
  {
    id: 2, actingEmployeeId: 2, actingName: 'Каменских Ирина Львовна',
    forEmployeeId: 3, forName: 'Соловьёва Мария Петровна',
    startsAt: '2024-09-01', endsAt: null,
    comment: 'Замещение на период отчётности',
    createdAt: '2024-08-25T09:00:00',
  },
]

export const mockPolicies = [
  ['173', 'Положение', 'ПОЛОЖЕНИЕ о корпоративном стиле компании', 'ДЕЙСТВУЕТ', 'УТВЕРЖДЕН', 'PR-служба'],
  ['45', 'Положение', 'ПОЛОЖЕНИЕ О КОММУНИКАЦИИ СОТРУДНИКОВ', 'ДЕЙСТВУЕТ', 'УТВЕРЖДЕН', 'Служба персонала'],
  ['12', 'Регламент', 'Регламент 1С УТ', 'ДЕЙСТВУЕТ', 'УТВЕРЖДЕН', 'ФинСлужба'],
  ['91', 'Регламент', 'Регламент постановки, приема и исполнения персональных задач на Корпоративном портале', 'НЕ ДЕЙСТВУЕТ', 'НА УТВЕРЖДЕНИИ', 'Служба персонала'],
  ['70', 'Положение', 'Положение об условиях оплаты и премирования труда работников финансовой службы', 'НЕ ДЕЙСТВУЕТ', 'ГОТОВИТСЯ', 'ФинСлужба'],
  ['1', 'Положение', 'Положение о защите персональных данных', 'НЕ ДЕЙСТВУЕТ', 'ГОТОВИТСЯ', 'ЮрСлужба'],
].map(([number, docType, title, actionStatus, approvalStatus, responsible], i) => ({
  id: i + 1,
  number,
  docType,
  section: 'Общие правила работы ГК',
  title,
  actionStatus,
  approvalStatus,
  focusGroups: ['Вся компания'],
  responsible,
  version: 'G2',
  updatedAt: '2026-12-01T10:00:00',
}))

export const mockDuties = [
  ['Разработка и внедрение кадровых процедур', 'Служба персонала', 2, 'Специалист по кадрам', 'ДЕЙСТВУЕТ'],
  ['Договорная работа', 'ЮрСлужба', 4, 'Юрист', 'ДЕЙСТВУЕТ'],
  ['Электронный документооборот', 'ФинСлужба', 3, 'Бухгалтер', 'ДЕЙСТВУЕТ'],
  ['Государственная регистрация', 'ЮрСлужба', 4, 'Юрист', 'НЕ ДЕЙСТВУЕТ'],
].map(([title, department, departmentId, responsiblePosition, status], i) => ({
  id: i + 1,
  title,
  department,
  departmentId,
  responsiblePosition,
  status,
  version: 'G2',
}))

export const mockAnnouncements = [
  {
    id: 1,
    title: 'Открыт новый корпоративный портал (MVP)',
    body: 'Запущена первая версия нового корпоративного портала.',
    isImportant: true,
    authorName: 'Администрация',
    publishedAt: '2026-12-05T09:00:00',
  },
  {
    id: 2,
    title: 'Регламент персональных задач направлен на утверждение',
    body: 'Проект регламента передан на согласование.',
    isImportant: false,
    authorName: 'Администрация',
    publishedAt: '2026-12-01T12:00:00',
  },
]

export const mockUser = {
  id: 1,
  login: 'mock',
  displayName: 'Демо-пользователь (mock)',
  email: 'mock@demo.local',
  role: 'user',
  authSource: 'local',
}

export const mockDocuments = [
  ['ПОЛОЖЕНИЕ О РАБОТЕ ФИНАНСОВОЙ СЛУЖБЫ.docx', 'BackOffice', 148000],
  ['Приказ о назначении финансового руководителя.zip', 'BackOffice', 96000],
  ['Соглашение о неразглашении коммерческой тайны (проект).doc', 'Документы по трудовой деятельности', 87000],
  ['Регламент работы с корпоративной почтой.pdf', 'Общие. По всей компании', 240000],
].map(([fileName, category, size], i) => ({
  id: i + 1,
  title: fileName.replace(/\.[^.]+$/, ''),
  fileName,
  category,
  mimeType: fileName.endsWith('.pdf') ? 'application/pdf' : 'application/octet-stream',
  size,
  policyId: null,
  uploadedBy: 'import:doclib2',
  createdAt: '2026-11-20T10:00:00',
  inline: fileName.endsWith('.pdf'),
  contentUrl: null,
}))

/* Реестры компании (v1.5.0): контрагенты, ПО, инфраструктура, СМИ, стенды. */

// Контрагенты — база партнёров, у части записей нет контактов
export const mockCounterparties = [
  {
    id: 1, sourceId: 'List12:101',
    name: 'ООО «Альфа-Строй»',
    contactPerson: 'Смирнова Ольга Ивановна',
    phone: '+7 495 123-45-67',
    email: 'o.smirnova@alfastroi.ru',
    createdAt: '2026-10-02T09:15:00',
  },
  {
    id: 2, sourceId: 'List12:102',
    name: 'АО «Техномаркет»',
    contactPerson: 'Ковалёв Артём Сергеевич',
    phone: '+7 812 555-10-20',
    email: 'a.kovalev@technomarket.ru',
    createdAt: '2026-10-14T11:40:00',
  },
  {
    id: 3, sourceId: 'List12:103',
    name: 'ИП Григорьев В. П.',
    contactPerson: '',
    phone: '',
    email: 'grigoriev@example.ru',
    createdAt: '2026-11-03T16:05:00',
  },
  {
    id: 4, sourceId: 'List12:104',
    name: 'ООО «Северный Логистик»',
    contactPerson: 'Дорохова Елена Николаевна',
    phone: '',
    email: '',
    createdAt: '2026-11-21T08:30:00',
  },
  {
    id: 5, sourceId: 'List12:105',
    name: 'ПАО «Страховые решения»',
    contactPerson: 'Белов Игорь Дмитриевич',
    phone: '+7 499 700-30-50',
    email: 'belov@srinsurance.ru',
    createdAt: '2026-12-01T13:20:00',
  },
]

// Совместимое программное обеспечение
export const mockSoftware = [
  {
    id: 1, sourceId: 'List2:11',
    name: 'Microsoft Windows 11',
    category: 'Операционные системы',
    status: 'Используется',
    technology: 'x64',
    links: 'https://www.microsoft.com/software/windows-11, https://learn.microsoft.com/',
    notes: 'Стандарт для рабочих мест сотрудников.',
    variant: 'PRO',
    version: '23H2',
    title: 'Клиентские ОС',
    createdAt: '2026-09-10T09:00:00',
  },
  {
    id: 2, sourceId: 'List2:12',
    name: 'PostgreSQL 16',
    category: 'СУБД',
    status: 'Используется',
    technology: 'Linux',
    links: 'https://www.postgresql.org/',
    notes: 'Основная СУБД продуктовых сервисов.',
    variant: 'Стандартная',
    version: '16.3',
    title: 'Хранилище данных',
    createdAt: '2026-09-12T10:10:00',
  },
  {
    id: 3, sourceId: 'List2:13',
    name: '1С:Предприятие 8.3',
    category: 'Прикладное ПО',
    status: 'Используется',
    technology: 'Windows',
    links: 'https://v8.1c.ru/',
    notes: 'Учётная система, регламентные обновления — по графику ИТ-службы.',
    variant: 'ПРОФ',
    version: '8.3.24',
    title: 'Учётные системы',
    createdAt: '2026-09-20T12:00:00',
  },
  {
    id: 4, sourceId: 'List2:14',
    name: 'Kaspersky Endpoint Security',
    category: 'Антивирусная защита',
    status: 'Планируется',
    technology: 'Windows',
    links: 'https://www.kaspersky.ru/business-small-office',
    notes: 'Переход с бесплатного решения на платный тариф.',
    variant: 'KES Cloud',
    version: '',
    title: 'Защита рабочих мест',
    createdAt: '2026-11-05T15:45:00',
  },
  {
    id: 5, sourceId: 'List2:15',
    name: 'Microsoft Office 2021',
    category: 'Офисное ПО',
    status: 'Не используется',
    technology: 'Windows',
    links: 'https://www.microsoft.com/microsoft-365',
    notes: 'Замена на облачный Microsoft 365.',
    variant: '',
    version: '',
    title: 'Офисные приложения',
    createdAt: '2026-11-28T08:00:00',
  },
]

// Серверная инфраструктура
export const mockInfrastructure = [
  {
    id: 1, sourceId: 'List42:21',
    internalIp: '10.10.0.11',
    externalIp: '203.0.113.11',
    platform: 'Linux',
    config: '2U, 2× Xeon Silver 4310, 64 ГБ ECC',
    cpu: 6, ram: 96, ssd: 2120, hdd: 0,
    raidConfig: 'RAID 1 (зеркало)',
    purpose: 'Сервер приложений',
    vms: 'portal-api, portal-web',
    project: 'Корпоративный портал',
    comment: 'Основной production-контур.',
    checkNote: 'Проверен 2026-11-20',
    createdAt: '2026-08-01T09:00:00',
  },
  {
    id: 2, sourceId: 'List42:22',
    internalIp: '10.10.0.12',
    externalIp: '',
    platform: 'Linux',
    config: '1U, 2× Xeon E-2324G, 32 ГБ',
    cpu: 8, ram: 32, ssd: 960, hdd: 0,
    raidConfig: 'RAID 0',
    purpose: 'Файловое хранилище',
    vms: 'file-share',
    project: 'Общие ресурсы',
    comment: 'Хранение документов и дистрибутивов.',
    checkNote: '',
    createdAt: '2026-08-01T09:20:00',
  },
  {
    id: 3, sourceId: 'List42:23',
    internalIp: '10.10.0.31',
    externalIp: '203.0.113.31',
    platform: 'Windows Server',
    config: '2U, 2× Xeon Gold 6248, 128 ГБ',
    cpu: 40, ram: 128, ssd: 3840, hdd: 8000,
    raidConfig: 'RAID 5',
    purpose: '1С и файловый сервер',
    vms: '1c-server, exchange',
    project: 'Учётная система',
    comment: 'Резервные копии — на отдельный сервер.',
    checkNote: 'Требует замены дисков',
    createdAt: '2026-08-05T11:00:00',
  },
  {
    id: 4, sourceId: 'List42:24',
    internalIp: '10.10.0.41',
    externalIp: '',
    platform: 'Linux',
    config: '1U, 1× Xeon E-2288G, 16 ГБ',
    cpu: 4, ram: 16, ssd: 480, hdd: 0,
    raidConfig: 'Без RAID',
    purpose: 'Тестовый стенд',
    vms: 'ci-runner',
    project: 'Разработка',
    comment: 'Сборочные流水线-agents.',
    checkNote: '',
    createdAt: '2026-09-15T14:30:00',
  },
]

// Контроль СМИ — упоминания в публикациях
export const mockMedia = [
  {
    id: 1, sourceId: 'List7:31',
    url: 'https://example.ru/news/company-digital-2026',
    title: 'Компания перешла на цифровые реестры',
    source: 'Деловой Петербург',
    publishedAt: '2026-12-03T08:00:00',
    comment: 'Позитивный отклик, репост в профиле компании.',
    createdAt: '2026-12-03T09:10:00',
  },
  {
    id: 2, sourceId: 'List7:32',
    url: 'https://example.ru/press/it-2026',
    title: 'ИТ-служба компании модернизировала инфраструктуру',
    source: 'ИТ-Эксперт',
    publishedAt: '2026-11-27T11:30:00',
    comment: 'Упоминаются стенды и серверная инфраструктура.',
    createdAt: '2026-11-27T12:00:00',
  },
  {
    id: 3, sourceId: 'List7:33',
    url: 'https://example.ru/blog/partners-2026',
    title: 'Партнёры компании получили корпоративные сервисы',
    source: 'Корпоративный блог',
    publishedAt: '2026-10-19T13:15:00',
    comment: '',
    createdAt: '2026-10-19T14:00:00',
  },
  {
    id: 4, sourceId: 'List7:34',
    url: 'https://example.ru/news/education',
    title: 'Компания поддержала программу цифровой грамотности',
    source: 'Ведомости',
    publishedAt: '2026-09-08T10:00:00',
    comment: 'Нейтральное упоминание.',
    createdAt: '2026-09-08T10:30:00',
  },
]

// Демо-стенды продуктовой линейки
export const mockStands = [
  {
    id: 1, sourceId: 'List67:41',
    product: 'Корпоративный портал',
    url: 'https://demo.example.local/portal',
    status: 'Свободен',
    contact: 'Лебедев Максим',
    reservedUntil: '',
    createdAt: '2026-07-01T10:00:00',
  },
  {
    id: 2, sourceId: 'List67:42',
    product: 'Задачи и поручения',
    url: 'https://demo.example.local/tasks',
    status: 'Занят',
    contact: 'Юрасов Александр',
    reservedUntil: '2026-12-20',
    createdAt: '2026-07-01T10:05:00',
  },
  {
    id: 3, sourceId: 'List67:43',
    product: 'Календарь отпусков',
    url: 'https://demo.example.local/vacations',
    status: 'Занят',
    contact: 'Каменских Ирина',
    reservedUntil: '2026-12-31',
    createdAt: '2026-07-01T10:10:00',
  },
  {
    id: 4, sourceId: 'List67:44',
    product: 'Электронный документооборот',
    url: 'https://demo.example.local/edm',
    status: 'Свободен',
    contact: '',
    reservedUntil: '',
    createdAt: '2026-07-01T10:15:00',
  },
]

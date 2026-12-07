// Сборка руководства пользователя портала: docs/manuals/guide.md → PDF и DOCX.
// Использование: node tools/docs/build_guide.mjs
// Зависимости: pandoc в PATH; Chromium в ~/.cache/ms-playwright (или PW_CHROMIUM_PATH).
// Подход тот же, что в build_registry.mjs: pandoc → html → chromium → pdf, pandoc → docx.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..')
const MD_PATH = join(ROOT, 'docs/manuals/guide.md')
const OUT_DIR = join(ROOT, 'public/guide')
const CSS = readFileSync(new URL('./manual.css', import.meta.url), 'utf8')

// Обложка и страница содержания — в дополнение к общей печатной вёрстке manual.css
const COVER_CSS = `
.cover { page-break-after: always; min-height: 235mm; display: flex; flex-direction: column; justify-content: center; }
.cover-brand { font-family: "Inter", "PT Sans", Arial, sans-serif; font-size: 12pt; letter-spacing: 3pt;
  text-transform: uppercase; color: #4f7cff; margin-bottom: 8pt; }
.cover-title { font-family: "Inter", "PT Sans", Arial, sans-serif; font-size: 30pt; line-height: 1.2;
  margin: 0 0 10pt; border: 0; padding: 0; }
.cover-subtitle { font-family: "Inter", "PT Sans", Arial, sans-serif; font-size: 14pt; color: #2f4fd1; margin: 0 0 6pt; }
.cover-date { font-size: 11.5pt; color: #6b7385; margin: 0; }
.cover-foot { margin-top: 40pt; padding-top: 10pt; border-top: 0.6pt solid #d8dde8;
  font-size: 10pt; color: #6b7385; }
.toc-page { page-break-after: always; }
.toc-page h1 { margin-bottom: 10pt; }
#TOC { background: #f6f7fb; border: 0.6pt solid #d8dde8; border-radius: 4pt;
  padding: 10pt 14pt; margin-bottom: 14pt; font-size: 10pt; }
#TOC ul { margin: 4pt 0; list-style: none; }
#TOC a { text-decoration: none; color: #1c2330; }
#TOC > ul > li > a { font-weight: 600; }
#TOC ul ul { margin-left: 14pt; }
#TOC ul ul a { color: #4a5468; }
#TOC a:hover { text-decoration: underline; }
`

function chromiumPath() {
  if (process.env.PW_CHROMIUM_PATH) return process.env.PW_CHROMIUM_PATH
  const cache = join(homedir(), '.cache/ms-playwright')
  for (const entry of readdirSync(cache)) {
    if (!entry.startsWith('chromium-')) continue
    for (const sub of ['chrome-linux64/chrome', 'chrome-linux/chrome']) {
      try {
        const p = join(cache, entry, sub)
        readFileSync(p) // существует и читается
        return p
      } catch { /* следующий */ }
    }
  }
  throw new Error('Chromium не найден: установите PW_CHROMIUM_PATH')
}

function parseMeta(md) {
  const meta = {}
  const m = md.match(/^---\n([\s\S]*?)\n---/)
  if (m) {
    for (const line of m[1].split('\n')) {
      const kv = line.match(/^(\w+):\s*"?(.*?)"?$/)
      if (kv) meta[kv[1]] = kv[2]
    }
  }
  return meta
}

// Скриншоты лежат в public/guide — для pandoc это должны быть реальные файлы,
// поэтому путь /guide/xxx.png заменяем абсолютным путём на диске.
function localizeImages(md) {
  return md.replace(/\]\((\/guide\/[^)\s]+)\)/g, (match, p) => `](${join(OUT_DIR, basename(p))})`)
}

async function loadPlaywright() {
  try {
    return await import('playwright')
  } catch {
    return await import('/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs')
  }
}

async function build() {
  const md = readFileSync(MD_PATH, 'utf8')
  const meta = parseMeta(md)
  const title = meta.title || 'Руководство пользователя'
  const version = (meta.subtitle || '').match(/[\d.]+/)?.[0] || ''
  const footer = `По Делу ${version} · Руководство пользователя`

  const tmp = mkdtempSync(join(tmpdir(), 'cpguide-'))
  const mdPath = join(tmp, 'guide.md')
  writeFileSync(mdPath, localizeImages(md))

  // DOCX напрямую из markdown
  const docxPath = join(OUT_DIR, 'guide.docx')
  execFileSync('pandoc', [mdPath, '-o', docxPath,
    '--metadata', `title=${title}`, '--toc', '--toc-depth=2'], { stdio: 'inherit' })

  // PDF: markdown → html (с содержанием) → chromium
  const pageHtml = execFileSync('pandoc', [mdPath, '-t', 'html5', '--standalone',
    '--toc', '--toc-depth=2'], { encoding: 'utf8' })
  const bodyMatch = pageHtml.match(/<body[^>]*>([\s\S]*)<\/body>/)
  let bodyHtml = bodyMatch ? bodyMatch[1] : pageHtml
  // титульный блок pandoc не нужен — обложка своя
  bodyHtml = bodyHtml.replace(/<header id="title-block-header">[\s\S]*?<\/header>/, '')
  // содержание — на отдельную страницу
  const tocMatch = bodyHtml.match(/<nav id="TOC"[\s\S]*?<\/nav>/)
  const tocHtml = tocMatch ? tocMatch[0] : ''
  if (tocMatch) bodyHtml = bodyHtml.replace(tocMatch[0], '')

  const cover = `<section class="cover">
  <div class="cover-brand">По Делу</div>
  <h1 class="cover-title">${title}</h1>
  <p class="cover-subtitle">${meta.subtitle || ''}</p>
  <p class="cover-date">${meta.date || ''}</p>
  <div class="cover-foot">Корпоративный портал · внутреннее руководство</div>
</section>`
  const tocPage = `<section class="toc-page"><h1>Содержание</h1>${tocHtml}</section>`

  const styled = `<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>${title}</title><style>${CSS}${COVER_CSS}</style></head>
<body><main>${cover}${tocPage}${bodyHtml}</main></body></html>`
  const htmlPath = join(tmp, 'guide.html')
  writeFileSync(htmlPath, styled)

  const { chromium } = await loadPlaywright()
  const browser = await chromium.launch({ executablePath: chromiumPath(), args: ['--no-sandbox'] })
  const page = await browser.newPage()
  await page.goto(`file://${htmlPath}`, { waitUntil: 'load' })
  const pdfPath = join(OUT_DIR, 'guide.pdf')
  await page.pdf({
    path: pdfPath,
    format: 'A4',
    margin: { top: '20mm', bottom: '18mm', left: '16mm', right: '14mm' },
    printBackground: true,
    displayHeaderFooter: true,
    headerTemplate: '<div></div>',
    footerTemplate: `<div style="width:100%;font-size:8.5px;color:#666;display:flex;justify-content:space-between;padding:0 14mm;font-family:Arial,sans-serif">
      <span>${footer}</span>
      <span>стр. <span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`,
  })
  await browser.close()
  if (process.env.KEEP_HTML) console.log('HTML:', htmlPath)
  else rmSync(tmp, { recursive: true, force: true })

  const kb = (path) => Math.round(statSync(path).size / 1024)
  console.log(`✓ guide.pdf (${kb(pdfPath)} КБ) + guide.docx (${kb(docxPath)} КБ) → public/guide`)
  console.log(`  колонтитул: «${footer}» · стр. N / M`)
}

await build()

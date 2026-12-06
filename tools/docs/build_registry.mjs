// Сборка комплекта реестра: md → docx (pandoc) и pdf (pandoc html + chromium).
// Использование: node tools/docs/build_registry.mjs [документ…]
// Зависимости: pandoc в PATH; Chromium в ~/.cache/ms-playwright (или PW_CHROMIUM_PATH).
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { basename, join } from 'node:path'
import { homedir, tmpdir } from 'node:os'
import { readdirSync } from 'node:fs'

const DOCS_DIR = new URL('../../docs/registry', import.meta.url).pathname
const CSS = readFileSync(new URL('./manual.css', import.meta.url), 'utf8')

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

async function build(mdPath) {
  const name = basename(mdPath, '.md')
  const md = readFileSync(mdPath, 'utf8')
  const meta = parseMeta(md)
  const title = meta.title || name

  // DOCX напрямую из markdown
  execFileSync('pandoc', [mdPath, '-o', join(DOCS_DIR, `${name}.docx`),
    '--metadata', `title=${title}`, '--toc', '--toc-depth=2'], { stdio: 'inherit' })

  // PDF: markdown → html → chromium
  const html = execFileSync('pandoc', [mdPath, '-t', 'html5', '--standalone',
    '--metadata', `title=${title}`]).toString()
  const styled = `<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>${title}</title><style>${CSS}</style></head>
<body><main>${html.replace(/^.*?<body[^>]*>/s, '').replace(/<\/body>.*$/s, '')}</main></body></html>`
  const tmp = mkdtempSync(join(tmpdir(), 'cpdoc-'))
  const htmlPath = join(tmp, 'doc.html')
  writeFileSync(htmlPath, styled)

  const { chromium } = await import('/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs')
  const browser = await chromium.launch({ executablePath: chromiumPath(), args: ['--no-sandbox'] })
  const page = await browser.newPage()
  await page.goto(`file://${htmlPath}`, { waitUntil: 'load' })
  await page.pdf({
    path: join(DOCS_DIR, `${name}.pdf`),
    format: 'A4',
    margin: { top: '20mm', bottom: '18mm', left: '16mm', right: '14mm' },
    printBackground: true,
    displayHeaderFooter: true,
    headerTemplate: '<div></div>',
    footerTemplate: `<div style="font-size:9px;width:100%;text-align:center;color:#666">
      ${title} — ${meta.subtitle || ''} · стр. <span class="pageNumber"></span> из <span class="totalPages"></span></div>`,
  })
  await browser.close()
  rmSync(tmp, { recursive: true, force: true })
  console.log(`✓ ${name}.docx + ${name}.pdf`)
}

const targets = process.argv.slice(2).length
  ? process.argv.slice(2).map((a) => (a.endsWith('.md') || a.includes('/') ? a : `${a}.md`))
  : readdirSync(DOCS_DIR).filter((f) => f.endsWith('.md'))
for (const t of targets) {
  await build(t.includes('/') ? t : join(DOCS_DIR, t))
}

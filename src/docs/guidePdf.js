import packageJson from '../../package.json'
import pdfUrl from '/guide/guide.pdf?url'
import docxUrl from '/guide/guide.docx?url'

/**
 * PDF и DOCX руководства собираются в приложение вместе с текущей версией
 * (tools/docs/build_guide.mjs) — скачивается всегда руководство к работающей
 * версии портала.
 */
export const guidePdfUrl = pdfUrl
export const guideDocxUrl = docxUrl
// Имя файла латиницей: кириллицу в имени скачиваемого файла принимают не все браузеры и WebView
export const guidePdfName = `po-delu-${packageJson.version}-rukovodstvo.pdf`
export const guideDocxName = `po-delu-${packageJson.version}-rukovodstvo.docx`

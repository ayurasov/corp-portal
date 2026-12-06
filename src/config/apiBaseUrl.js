// Базовый URL API: в dev vite проксирует /api на Flask (5001),
// в проде nginx отдаёт фронт и проксирует /api на backend — всегда same-origin.
export function resolveApiBaseUrl() {
  return import.meta.env.VITE_API_BASE_URL || ''
}

export function buildApiUrl(base, path) {
  return `${base.replace(/\/$/, '')}/api${path}`
}

// Базовый URL API: в dev vite проксирует /api на Flask (5001),
// в проде nginx отдаёт фронт и проксирует /api на backend — same-origin.
// В Android-обёртке (Capacitor) страница открыта из ассетов приложения,
// поэтому обязателен абсолютный VITE_API_BASE_URL — как в «По Делу».
const ANDROID_PLATFORM = 'android'

export function isAndroidRuntime(capacitor = globalThis.Capacitor) {
  if (!capacitor) return false
  if (typeof capacitor.getPlatform === 'function') {
    return capacitor.getPlatform() === ANDROID_PLATFORM
  }
  return capacitor.platform === ANDROID_PLATFORM
}

export function resolveApiBaseUrl(env = import.meta.env) {
  const value = String(env.VITE_API_BASE_URL || '').trim()
  if (!value) return ''
  if (isAndroidRuntime() && !/^https?:\/\//.test(value)) {
    throw new Error('VITE_API_BASE_URL обязателен для Android-сборки (абсолютный URL портала)')
  }
  return value.replace(/\/$/, '')
}

export function buildApiUrl(base, path) {
  return `${base}/api${path}`
}

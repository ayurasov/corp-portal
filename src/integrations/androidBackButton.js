const DISMISSIBLE_SELECTORS = [
  '.confirm-overlay',
  '.panel-overlay',
  '.ctx-menu',
  '.modal-overlay',
  '.sidebar-backdrop',
]

function createEscapeEvent() {
  const init = { key: 'Escape', code: 'Escape', bubbles: true, cancelable: true }
  if (typeof KeyboardEvent === 'function') return new KeyboardEvent('keydown', init)
  // Test/SSR environments without a DOM keep the same observable shape.
  return { type: 'keydown', ...init }
}

function dispatchEscape(root) {
  const target = root.activeElement || root.body || root
  target.dispatchEvent(createEscapeEvent())
}

export function dismissTopOverlay(root = document) {
  if (!root?.querySelector) return false
  if (!DISMISSIBLE_SELECTORS.some((selector) => root.querySelector(selector))) return false
  dispatchEscape(root)
  return true
}

export async function installAndroidBackButton({
  router,
  root = document,
  capacitor = globalThis.Capacitor,
  appPlugin = capacitor?.Plugins?.App,
} = {}) {
  if (!router || !capacitor || capacitor.getPlatform?.() !== 'android' || !appPlugin) {
    return () => {}
  }

  const listener = await appPlugin.addListener('backButton', ({ canGoBack } = {}) => {
    if (dismissTopOverlay(root)) return

    const route = router.currentRoute?.value
    const hasRouterHistory = Number(route?.meta?.position ?? window.history.state?.position ?? 0) > 0
    if (canGoBack || hasRouterHistory) router.back()
  })

  return () => listener.remove()
}

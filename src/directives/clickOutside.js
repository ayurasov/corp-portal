/** v-click-outside="handler" — вызов handler при клике вне элемента. */
const STATE = Symbol('clickOutside')

export const clickOutside = {
  mounted(el, binding) {
    const state = { handler: binding.value }
    state.onUp = (event) => {
      if (!(el === event.target || el.contains(event.target))) {
        if (typeof state.handler === 'function') state.handler(event)
      }
    }
    document.addEventListener('pointerup', state.onUp)
    el[STATE] = state
  },
  updated(el, binding) {
    if (el[STATE]) el[STATE].handler = binding.value
  },
  beforeUnmount(el) {
    const state = el[STATE]
    if (!state) return
    document.removeEventListener('pointerup', state.onUp)
    delete el[STATE]
  },
}

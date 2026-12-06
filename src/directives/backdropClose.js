/**
 * v-backdrop-close="handler" — закрытие окна кликом по затемнённому фону.
 * Окно закрывается, только если и нажатие, и отпускание произошли на самом фоне
 * (перенесено из todo-planner/src/directives/backdropClose.js).
 */
const STATE = Symbol('backdropClose')

export const backdropClose = {
  mounted(el, binding) {
    const state = { handler: binding.value, downOnBackdrop: false }
    state.onDown = (event) => { state.downOnBackdrop = event.target === el }
    state.onClick = (event) => {
      const fromBackdrop = state.downOnBackdrop && event.target === el
      state.downOnBackdrop = false
      if (fromBackdrop && typeof state.handler === 'function') state.handler(event)
    }
    el.addEventListener('pointerdown', state.onDown)
    el.addEventListener('click', state.onClick)
    el[STATE] = state
  },
  updated(el, binding) {
    if (el[STATE]) el[STATE].handler = binding.value
  },
  beforeUnmount(el) {
    const state = el[STATE]
    if (!state) return
    el.removeEventListener('pointerdown', state.onDown)
    el.removeEventListener('click', state.onClick)
    delete el[STATE]
  },
}

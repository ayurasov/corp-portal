import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import { installAndroidBackButton } from './integrations/androidBackButton'
import { backdropClose } from './directives/backdropClose'
import { clickOutside } from './directives/clickOutside'
import router from './router'
import { useUiStore } from './stores/uiStore'
import './style.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.directive('backdrop-close', backdropClose)
app.directive('click-outside', clickOutside)

// тема применяется до монтирования, чтобы не было вспышки светлой
document.documentElement.dataset.theme = localStorage.getItem('cp.theme') === 'dark' ? 'dark' : 'light'

app.mount('#app')

// Android: системная кнопка «Назад» закрывает модалки/меню, затем ведёт по истории
installAndroidBackButton({ router })

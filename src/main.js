import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import { backdropClose } from './directives/backdropClose'
import { clickOutside } from './directives/clickOutside'
import router from './router'
import './style.css'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.directive('backdrop-close', backdropClose)
app.directive('click-outside', clickOutside)
app.mount('#app')

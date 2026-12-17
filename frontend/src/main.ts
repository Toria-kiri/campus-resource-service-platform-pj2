import { createApp } from 'vue'
import App from './App.vue'
import { logout, session } from './session'
import './style.css'

function mount(account = '') {
  const app = createApp(App)
  app.provide('course-account', account)
  app.mount('#app')
  return app
}

async function start() {
  let app:ReturnType<typeof mount>
  if (import.meta.env.DEV) {
    const { readClock, clock } = await import('./demo')
    await readClock().catch(() => {}) // Ordinary servers expose no demo controls.
    if (clock.value) {
      window.addEventListener('demo-open', e => {
        const {account, route} = (e as CustomEvent).detail
        if (session.value?.account === account) {
          location.hash = route
          return
        }
        app.unmount()
        void logout()
        location.hash = route
        app = mount(account)
      })
      const host = document.createElement('div')
      document.body.prepend(host)
      createApp((await import('./DemoPanel.vue')).default).mount(host)
    }
  }
  app = mount()
}
void start()

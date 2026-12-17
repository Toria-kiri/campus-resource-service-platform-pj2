import { createApp } from 'vue'
import App from './App.vue'
import './style.css'

async function start() {
  if (import.meta.env.DEV) {
    const { readClock, clock } = await import('./demo')
    await readClock().catch(() => {}) // 普通环境没有演示入口。
    if (clock.value) {
      const host = document.createElement('div')
      document.body.prepend(host)
      createApp((await import('./DemoPanel.vue')).default).mount(host)
    }
  }
  createApp(App).mount('#app')
}
void start()

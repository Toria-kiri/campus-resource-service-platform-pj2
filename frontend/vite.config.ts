import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'CAMPUS_')
  return {
    plugins: [vue()],
    server: {
      proxy: {
        '/api/v1/m1': env.CAMPUS_M1_URL || 'http://127.0.0.1:8001',
        '/api/v1/m2': env.CAMPUS_M2_URL || 'http://127.0.0.1:8002',
        '/api/v1/m3': env.CAMPUS_M3_URL || 'http://127.0.0.1:8000',
        '/api/v1/d': env.CAMPUS_D_URL || 'http://127.0.0.1:8001',
      },
    },
  }
})

import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

const server = {
  host: '127.0.0.1',
  port: 5178,
  strictPort: true,
  proxy: { '/api': 'http://127.0.0.1:8088' },
}
export default defineConfig({
  plugins: [react()],
  server,
  preview: server,
  test: { include: ['tests/*.test.ts'] },
})

/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// GitHub Pages publica em https://felipebarboza1990.github.io/smart-stock/.
// No Docker (nginx na raiz) o build usa VITE_BASE=/.
export default defineConfig({
  base: process.env.VITE_BASE ?? '/smart-stock/',
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
})

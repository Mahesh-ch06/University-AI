import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Only the programme labels are public in the application preview. Never ship calculator slabs.
const { programs } = JSON.parse(readFileSync(new URL('./src/data/feeConfig.json', import.meta.url), 'utf8'))
const labels = programs.map(({ id, name, level }: Record<string, string>) => ({ id, name, level }))
export default defineConfig({
  define: { __PROGRAMME_LABELS__: JSON.stringify(labels) },
  plugins: [react()],
  build: {
    sourcemap: false,
    rollupOptions: {
      output: {
        entryFileNames: 'assets/[hash].js',
        chunkFileNames: 'assets/[hash].js',
        assetFileNames: 'assets/[hash].[ext]',
      },
    },
  },
})

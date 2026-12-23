import { readFileSync, writeFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Only the programme labels are public in the application preview. Never ship calculator slabs.
const { programs } = JSON.parse(readFileSync(new URL('./src/data/feeConfig.json', import.meta.url), 'utf8'))
const labels = programs.map(({ id, name, level }: Record<string, string>) => ({ id, name, level }))
// widget.js is served from public/ and does not pass through Vite's import.meta.env replacement.
let analyticsApi = ""
let analyticsEnabled = true

export default defineConfig({
  define: { __PROGRAMME_LABELS__: JSON.stringify(labels) },
  plugins: [react(), {
    name: "sru-widget-api",
    apply: "build",
    configResolved(config) {
      analyticsApi = (config.env.VITE_API_BASE_URL || "").replace(/\/+$/, "")
      analyticsEnabled = config.env.VITE_CRM_TRACKING !== "false"
    },
    writeBundle(options) {
      const file = (options.dir || "dist") + "/widget.js"
      const script = readFileSync(file, "utf8")
        .replace('"__SRU_ANALYTICS_API__"', () => JSON.stringify(analyticsApi))
        .replace('"__SRU_ANALYTICS_ENABLED__"', JSON.stringify(String(analyticsEnabled)))
      writeFileSync(file, script)
    },
  }],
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

import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'
export default defineConfig({
  plugins: [tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./boardui', import.meta.url)) } },
  build: {
    outDir: '../static',
    emptyOutDir: false,
    rollupOptions: {
      input: 'main.tsx',
      output: { entryFileNames: 'main.js', assetFileNames: 'style[extname]' },
    },
  },
})

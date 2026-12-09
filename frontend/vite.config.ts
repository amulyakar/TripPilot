// From vitest/config, not vite: it extends the config type with `test`.
import path from 'node:path';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const API_TARGET = process.env.VITE_API_TARGET ?? 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  resolve: {
    // `@/` is the src folder. Mirrored in tsconfig.json `paths`.
    alias: { '@': path.resolve(__dirname, 'src') },
  },
  build: {
    rollupOptions: {
      output: {
        // Heavy, page-specific libraries get their own chunks so the first paint
        // stays small: the map only loads on a trip page, the charts only on Insights.
        manualChunks(id: string) {
          // Rollup's CommonJS interop helper is needed by the shell. Left alone it lands in
          // whichever chunk asks first (the charts), and the shell then preloads all of
          // recharts just to reach it. Pinned to the React chunk it costs nothing.
          if (id.includes('commonjsHelpers')) return 'react';
          // Small helpers the shell shares with recharts (clsx is one): same reason.
          if (/node_modules\/(clsx|tailwind-merge|class-variance-authority)\//.test(id)) return 'react';
          if (/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(id)) return 'react';
          if (/node_modules\/(@tanstack\/(react-)?query[^/]*|axios)\//.test(id)) return 'query';
          if (/node_modules\/(motion|framer-motion|motion-dom|motion-utils)\//.test(id)) return 'motion';
          if (/node_modules\/(leaflet|react-leaflet|@react-leaflet)\//.test(id)) return 'map';
          if (/node_modules\/(recharts|d3-[^/]+|victory-vendor|recharts-scale|decimal\.js-light)\//.test(id)) return 'charts';
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    // Proxying rather than calling http://127.0.0.1:8000 directly makes the
    // browser see one origin. No CORS preflight, and the httpOnly refresh
    // cookie is a plain same-origin cookie.
    // Overridable so the end-to-end suite can point at its own backend.
    proxy: {
      '/api': { target: API_TARGET, changeOrigin: true },
      '/health': { target: API_TARGET, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts', './src/test/server.ts'],
    css: false,
    exclude: ['node_modules', 'dist', 'e2e'],
  },
});

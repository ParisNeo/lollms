import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'
import { fileURLToPath } from 'url'

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PINIA_ESM = path.resolve(__dirname, './node_modules/pinia/dist/pinia.mjs');

// The bundle must contain EXACTLY ONE pinia runtime: each copy owns its own
// `activePinia` variable and `piniaSymbol`, so `useStore()` from copy B reads
// an unset active pinia and throws
// "Cannot read properties of undefined (reading '_s')".
// The `pinia` alias covers the bare specifier; this plugin redirects ANY
// resolved pinia entry (cjs/mjs sub-entries, deep imports) to the ESM file.
function singlePinia() {
  return {
    name: 'single-pinia',
    enforce: 'pre',
    resolveId(source, importer) {
      const normalised = source.replace(/\\/g, '/');
      const isPiniaEntry =
        source === 'pinia' ||
        /(^|\/)node_modules\/pinia\/(dist\/pinia\.(mjs|cjs|prod\.cjs)|index\.cjs)$/.test(normalised);
      if (!isPiniaEntry) return null;
      // Only redirect when we're actually inside the pinia package, so bare
      // `pinia` specifiers from app code keep Vite's normal resolution flow.
      if (source !== 'pinia' && !normalised.includes('/pinia/')) return null;
      return PINIA_ESM;
    },
  };
}

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [singlePinia(), vue(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
      pinia: PINIA_ESM,
    },
  },
  server: {
    port: 5173,
    proxy: {
      // Self-hosted CDN (cdn/server.mjs) — Pyodide and any other heavy asset
      // resolved through `window.__LOLLMS_CDN__` (= page origin).
      '/pyodide': {
        target: 'http://127.0.0.1:9777',
        changeOrigin: true,
      },
      '/npm': {
        target: 'http://127.0.0.1:9777',
        changeOrigin: true,
      },
      '/api': {
        target: 'http://127.0.0.1:9642',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:9642',
        ws: true,
      },
      '/user_assets': {
        target: 'http://127.0.0.1:9642',
        changeOrigin: true,
      },
    },
  },
  build: {
    // The backend serves the SPA from `frontend/dist` (see STATIC_DIR in
    // `backend/routers/ui.py`). Vite's default (`frontend/webui/dist`) is NOT
    // served, so builds previously landed in an untracked folder and the
    // browser kept loading a stale bundle. Emit straight into the served dir.
    outDir: path.resolve(__dirname, '../dist'),
    emptyOutDir: true,
    chunkSizeWarningLimit: 1200,
    rollupOptions: {
      onwarn(warning, warn) {
        // Suppress known eval() warning from exceljs (third-party, webpack-compat code)
        if (warning.code === 'EVAL' && warning.id && warning.id.includes('exceljs')) return;
        warn(warning);
      },
      output: {
        // Stable (non-hashed) filenames so `git pull` overwrites the same
        // files instead of piling up a new `*-<hash>.js` chunk per release.
        // The trade-off (a stale browser cache after an upgrade) is handled
        // by the `no-cache` Cache-Control middleware in `backend/routers/ui.py`.
        entryFileNames: 'assets/[name].js',
        chunkFileNames: 'assets/[name].js',
        assetFileNames: 'assets/[name].[ext]',
        // Advanced manual chunking to isolate heavy libraries
        manualChunks(id) {
          if (id.includes('node_modules')) {
            if (id.includes('highlight.js')) return 'vendor-highlight';
            if (id.includes('pyodide')) return 'vendor-python';
            if (id.includes('canvg') || id.includes('pdfjs-dist')) return 'vendor-viz';

            // Standard vendor chunk for smaller libs
            return 'vendor';
          }
          // DO NOT separately chunk src/stores/ — it causes circular chunk references
          // with vendor chunks. Let Rollup inline stores naturally.
        }
      }
    }
  }
})
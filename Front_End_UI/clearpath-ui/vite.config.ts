import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Backend API target for dev proxy (avoids CORS issues with AWS backend)
// Production: 'https://api.clarionlabs.ai'
// Local Docker: 'http://localhost:8000'
const API_TARGET = 'http://localhost:8000'

const proxyConfig = {
  target: API_TARGET,
  changeOrigin: true,
  secure: false,
}

// WebSocket proxy — needs ws: true for upgrade handling
const wsProxyConfig = {
  target: API_TARGET,
  changeOrigin: true,
  secure: false,
  ws: true,
}

// Routes that share a prefix with SPA pages need a bypass so browser
// navigation (Accept: text/html) still serves the React app.
const spaProxyConfig = {
  ...proxyConfig,
  bypass(req: { headers: { accept?: string } }) {
    if (req.headers.accept?.includes('text/html')) {
      return '/index.html'
    }
  },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // --- Routes that DON'T conflict with SPA pages ---
      '/auth': proxyConfig,
      '/analytics': proxyConfig,
      '/llm': proxyConfig,
      '/analyst': proxyConfig,
      '/conversations': proxyConfig,
      '/projects': proxyConfig,
      '/notifications': proxyConfig,
      '/call-analysis': proxyConfig,
      '/messaging': proxyConfig,
      '/manual-actions': proxyConfig,
      '/change-history': proxyConfig,
      '/websites': proxyConfig,
      '/visual-patterns': proxyConfig,
      '/outbound-calling': proxyConfig,
      '/power-dialer-leads': proxyConfig,
      '/media': spaProxyConfig,
      '/health': proxyConfig,
      '/legal': proxyConfig,
      '/message-templates': proxyConfig,
      '/fb-messenger': proxyConfig,
      '/device': proxyConfig,
      '/activity': spaProxyConfig,
      '/token-usage': proxyConfig,
      '/job-status': proxyConfig,
      // Shares a prefix with the SPA page /synth-report, so browser
      // navigation (Accept: text/html) must fall back to index.html.
      // Sub-paths like /synth-report/kpis return JSON and proxy through
      // to the backend normally.
      '/synth-report': spaProxyConfig,
      '/live-coach': spaProxyConfig,
      '/command-center': proxyConfig,
      // B Notes — frontend uses /api/b-notes (prod nginx strips /api).
      // Vite rewrites it here in dev so the path reaches the backend cleanly.
      '/api/b-notes': {
        ...proxyConfig,
        rewrite: (path: string) => path.replace(/^\/api/, ''),
      },

      // --- Routes that share a prefix with SPA pages ---
      // Bypass returns index.html for browser navigation (text/html)
      '/messenger': spaProxyConfig,
      '/database': spaProxyConfig,
      '/blogpost': spaProxyConfig,
      '/googleads': spaProxyConfig,
      '/google-ads-dashboard': spaProxyConfig,
      '/tasks': spaProxyConfig,
      '/prospector': spaProxyConfig,
      '/recommendations': spaProxyConfig,
      '/ben': spaProxyConfig,
      '/auto-dialer': spaProxyConfig,
      '/schedule': spaProxyConfig,
      // WebSocket routes — must use wsProxyConfig for upgrade handling
      '/rep': wsProxyConfig,
      '/admin/ws': wsProxyConfig,
      '/crm': spaProxyConfig,
      '/meta': spaProxyConfig,
      '/saas': spaProxyConfig,
      '/admin': spaProxyConfig,
      '/ctm-dashboard': spaProxyConfig,
    },
  },
  build: {
    // Main app chunk was 4.6 MB on 2026-04-15 — caused slow first-paint and
    // pushed us over CloudFront's small-object cache tier. Split out the
    // heavy libs so the main chunk drops to ~1.5 MB and the rest lazy-loads.
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      output: {
        // Force new filenames on every build by adding timestamp
        entryFileNames: `assets/[name]-[hash]-${Date.now()}.js`,
        chunkFileNames: `assets/[name]-[hash]-${Date.now()}.js`,
        assetFileNames: `assets/[name]-[hash]-${Date.now()}.[ext]`,
        manualChunks: {
          // Core React runtime — shared across all routes
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
          // Charting libs — only loaded on pages that use charts
          'charts': ['recharts'],
          // PDF / image export libs — used only on report-export flows
          'pdf-export': ['jspdf', 'html2canvas'],
          // Rich text / markdown — only on note-taking flows
          'markdown': ['react-markdown', 'rehype-raw', 'remark-gfm'],
        },
      }
    }
  },
  esbuild: {
    // Strip console.log and console.debug in production builds
    // Keeps console.warn and console.error for debugging production issues
    drop: process.env.NODE_ENV === 'production' ? ['debugger'] : [],
    pure: process.env.NODE_ENV === 'production' ? ['console.log', 'console.debug', 'console.info'] : []
  }
})

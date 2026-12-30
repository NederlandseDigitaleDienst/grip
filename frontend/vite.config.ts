import vue from '@vitejs/plugin-vue';
import { defineConfig } from 'vitest/config';

const backendPort = process.env.GRIP_BACKEND_PORT ?? '8610';

export default defineConfig({
  plugins: [
    vue({ template: { compilerOptions: { isCustomElement: (tag) => tag.startsWith('nldd-') } } }),
  ],
  // No inline script, so the page works under a strict Content Security Policy.
  build: { modulePreload: { polyfill: false } },
  server: {
    host: '127.0.0.1',
    port: Number(process.env.GRIP_FRONTEND_PORT ?? '5610'),
    strictPort: true,
    proxy: { '/api': `http://127.0.0.1:${backendPort}` },
  },
  test: { environment: 'jsdom', setupFiles: 'src/signalHarness.ts' },
});

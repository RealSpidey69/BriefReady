import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    allowedHosts: ['.preview.chatgpt.site'],
    proxy: {
      '/health': 'http://127.0.0.1:8004',
      '/transcribe': 'http://127.0.0.1:8004',
      '/sessions': 'http://127.0.0.1:8004',
      '/answer': 'http://127.0.0.1:8004',
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
    clearMocks: true,
  },
});

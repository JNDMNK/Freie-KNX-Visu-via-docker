import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const backend = 'http://127.0.0.1:3004';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': { target: backend, ws: true }, '/panel': { target: backend, ws: true } },
  },
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
  },
});

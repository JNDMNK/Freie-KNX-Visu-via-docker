import { readdirSync, readFileSync } from 'node:fs';
import react from '@vitejs/plugin-react';
import { defineConfig, type Plugin } from 'vitest/config';

const backend = 'http://127.0.0.1:3004';

/** Fonts and decoders that pdf.js loads only for the PDF files that need them. */
function pdfFiles(): Plugin {
  const source = new URL('./node_modules/pdfjs-dist/', import.meta.url);
  return {
    name: 'pdf-files',
    apply: 'build',
    generateBundle() {
      for (const folder of ['cmaps', 'standard_fonts', 'wasm']) {
        for (const name of readdirSync(new URL(`${folder}/`, source))) {
          if (/quickjs|qcms/i.test(name)) continue; // scripts in PDF files never run here
          this.emitFile({
            type: 'asset',
            fileName: `pdfjs/${folder}/${name}`,
            source: readFileSync(new URL(`${folder}/${name}`, source)),
          });
        }
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), pdfFiles()],
  server: {
    proxy: { '/api': { target: backend, ws: true }, '/panel': { target: backend, ws: true } },
  },
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
  },
});

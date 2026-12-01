import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import { type Plugin } from 'vite';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const editorPath = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', 'challenge-generator.html');

function proposalToolPlugin(): Plugin {
  const serveEditor = (server: { middlewares: { use: (handler: (req: { url?: string }, res: { setHeader: (key: string, value: string) => void; end: (data: string) => void }, next: () => void) => void) => void } }) => {
    server.middlewares.use((req, res, next) => {
      if (req.url?.split('?')[0] !== '/proposal-tool.html') {
        next();
        return;
      }
      res.setHeader('Content-Type', 'text/html; charset=utf-8');
      res.end(readFileSync(editorPath, 'utf8'));
    });
  };

  return {
    name: 'proposal-tool-bridge',
    configureServer: serveEditor,
    configurePreviewServer: serveEditor,
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'proposal-tool.html',
        source: readFileSync(editorPath),
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), proposalToolPlugin()],
  server: { port: 3000, strictPort: true },
  preview: { port: 4173, strictPort: true },
  test: {
    environment: 'jsdom',
    setupFiles: './tests/setup.ts',
  },
});

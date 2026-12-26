import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import adapter from '@sveltejs/adapter-static';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [
    tailwindcss(),
    sveltekit({
      alias: {
        '$lib': 'src/lib'
      },
      adapter: adapter({
        pages: 'build',
        assets: 'build',
        fallback: 'index.html',
        precompress: false,
        strict: false
      })
    })
  ],
  server: {
    port: 5173,
    host: true,
    // DEV_ALLOWED_HOST=my-mac.example: reach the dev server from a phone by that name
    allowedHosts: process.env.DEV_ALLOWED_HOST ? [process.env.DEV_ALLOWED_HOST] : [],
    proxy: {
      // The dev server forwards /v2 to the API (no CORS needed). Default: the live Rust v2 API.
      // Local Python API instead:  API_TARGET=http://127.0.0.1:8787 npm run dev
      '/v2': {
        target: process.env.API_TARGET || 'https://api.nyiregyhazimetodista.hu',
        changeOrigin: true,
        secure: true
      }
    }
  }
});

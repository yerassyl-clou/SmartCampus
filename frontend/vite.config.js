import { defineConfig } from 'vite'

const revision = process.env.VERCEL_GIT_COMMIT_SHA ?? ''

export default defineConfig({
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8000' } },
  plugins: [{
    name: 'build-revision',
    transformIndexHtml() {
      if (/^[0-9a-f]{40}$/.test(revision)) {
        return [{ tag: 'meta', attrs: { name: 'smartcampus-revision', content: revision } }]
      }
    },
  }],
})

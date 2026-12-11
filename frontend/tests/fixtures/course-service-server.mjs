import { createServer } from 'vite'

const upstream = new URL(process.env.WORKSPACE_BROWSER_API_TARGET)
if (upstream.protocol !== 'http:' || upstream.hostname !== '127.0.0.1' ||
    upstream.href !== upstream.origin + '/') throw new Error('Use a loopback candidate origin')

const server = await createServer({
  configFile: false,
  plugins: [{
    name: 'local-course-service-fixture',
    configureServer(vite) {
      vite.middlewares.use((request, _response, next) => {
        if (request.url.startsWith('/app/')) request.url = '/tests/fixtures/course-service.html'
        next()
      })
    },
  }],
  server: { host: '127.0.0.1', port: 5191, strictPort: true, proxy: { '/api/v2': upstream.origin } },
})
await server.listen()

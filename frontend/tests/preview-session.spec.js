import { once } from 'node:events'
import { readFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { expect, test } from '@playwright/test'

test('workspace session and follow-up reads keep the preview cookie on the frontend origin only', async ({ page, context }) => {
  const modules = new Map()
  for (const name of ['workspaceApi', 'verifiedWorkspace', 'config']) {
    const path = name + '.js'
    modules.set('/' + path, await readFile(new URL('../src/features/auth/' + path, import.meta.url)))
  }

  const reads = []
  let frontend
  function respond(req, res) {
    if (req.url === '/') return res.writeHead(200, { 'Content-Type': 'text/html' }).end('<title>Workspace transport test</title>')
    if (modules.has(req.url)) return res.writeHead(200, { 'Content-Type': 'text/javascript' }).end(modules.get(req.url))
    if (!['/api/v2/session', '/api/v2/courses'].includes(req.url)) return res.writeHead(404).end()
    res.setHeader('Access-Control-Allow-Origin', frontend)
    res.setHeader('Access-Control-Allow-Headers', 'Authorization, Cache-Control, Pragma')
    if (req.method === 'OPTIONS') return res.writeHead(204).end()
    const { authorization, cookie } = req.headers
    reads.push({ path: req.url, authorization, cookie })
    const authorized = authorization === 'Bearer synthetic-app'
    const data = req.url.endsWith('/session') ? { verified: true, role: 'student', allowed_mode: 'workspace' } : []
    res.writeHead(authorized ? 200 : 401, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify(authorized ? { data, request_id: 'test' } : { error: { code: 'session_required' } }))
  }

  const ui = createServer(respond)
  const api = createServer(respond)
  try {
    async function listen(server) {
      server.listen(0, '127.0.0.1')
      await once(server, 'listening')
      return 'http://127.0.0.1:' + server.address().port
    }
    frontend = await listen(ui)
    const separateApi = await listen(api)
    // The two loopback ports share a cookie domain but have distinct origins.
    await context.addCookies([{ name: 'preview_fixture', value: 'allowed', url: frontend, httpOnly: true }])
    await page.goto(frontend)
    for (const apiOrigin of ['', frontend, separateApi]) {
      const result = await page.evaluate(async origin => {
        const { openWorkspaceTransport } = await import('/verifiedWorkspace.js')
        const call = await openWorkspaceTransport({ apiOrigin: origin }, { access_token: 'synthetic-app' })
        return (await call('GET', '/courses')).data
      }, apiOrigin)
      expect(result).toEqual([])
      const expectedCookie = apiOrigin === separateApi ? undefined : 'preview_fixture=allowed'
      expect(reads.splice(0)).toEqual(['/api/v2/session', '/api/v2/courses'].map(path => ({
        path, authorization: 'Bearer synthetic-app', cookie: expectedCookie,
      })))
    }
    expect(await page.evaluate(async () => (await fetch('/api/v2/session')).status)).toBe(401)
  } finally {
    for (const server of [ui, api]) {
      if (server.listening) {
        const closed = once(server, 'close')
        server.close()
        server.closeAllConnections()
        await closed
      }
    }
  }
})

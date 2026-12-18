import React from 'react'
import { createRoot } from 'react-dom/client'
import { matchRoute } from '../../src/app/v2Routes.js'
import { translator } from '../../src/i18n/locale.js'
import ServiceWorkspace from '../../src/features/courses/ServiceWorkspace.jsx'
import { createWorkspaceClient } from '../../src/features/courses/workspaceClient.js'
import '../../src/styles/shell.css'

const root = createRoot(document.getElementById('root'))
const translate = translator('en')
const allowedRoutes = ['courses', 'course', 'deadlines']
let lifetime = new AbortController()
let client
let route = matchRoute(location.pathname)

if (!import.meta.env.DEV || location.hostname !== '127.0.0.1' ||
    !allowedRoutes.includes(route.id)) throw new Error('Local workspace preview only')

function render() {
  root.render(<div className="sc-shell">
    <header className="sc-header">
      <div className="sc-bar">
        <a className="sc-brand" href="/app/courses"><img src="/mark.svg" alt="" width="40" height="40"/>SmartCampus</a>
        <nav className="sc-nav" aria-label="Workspace">
          <a href="/app/courses" aria-current={route.id !== 'deadlines' ? 'page' : undefined}>Courses</a>
          <a href="/app/deadlines" aria-current={route.id === 'deadlines' ? 'page' : undefined}>Deadlines</a>
        </nav>
      </div>
    </header>
    <main id="sc-main"><ServiceWorkspace client={client} route={route} locale="en" translate={translate}/></main>
  </div>)
}

async function verify(token) {
  lifetime.abort()
  lifetime = new AbortController()
  client = await createWorkspaceClient({ apiOrigin: '' }, { access_token: token }, { signal: lifetime.signal })
  render()
}

addEventListener('pagehide', () => lifetime.abort(), { once: true })
root.render(<p role="status">{translate('authChecking')}</p>)
try {
  await verify(window.courseServiceFixtureToken)
  window.courseServiceFixture = {
    renderPath(path) {
      route = matchRoute(path)
      if (!allowedRoutes.includes(route.id)) throw new Error('Unsupported preview route')
      render()
    },
    verify,
  }
} catch {
  root.render(<p role="alert">{translate('denied')}</p>)
}

// Only the dedicated, protected Preview may proxy workspace credentials.
const env = process.env
const workspace = env.VERCEL_ENV === 'preview' &&
  env.VITE_RELEASE_MODE === 'workspace' && env.VITE_APP_MODE === 'workspace'
// Preserve the OAuth-only Preview unless the service UI is explicitly enabled.
const apiPath = env.VITE_SMARTCAMPUS_WORKSPACE_SERVICE === '1'
  ? '/api/v2/:path*' : '/api/v2/session'
const api = env.WORKSPACE_API_ORIGIN || ''
const auth = env.VITE_SUPABASE_URL || ''
if (workspace && (!/^https:\/\/smartcampus-backend-[a-z0-9-]+-yerassyl-clous-projects\.vercel\.app$/.test(api) ||
    !/^https:\/\/[a-z0-9]+\.supabase\.co$/.test(auth) || env.VITE_API_BASE_URL)) {
  throw new Error('Invalid workspace Preview origins')
}
const connect = workspace ? "connect-src 'self' " + auth : "connect-src 'self'"

const previewConfig = {
  git: {deploymentEnabled: {main: false}},
  buildCommand: workspace
    ? 'test "$VERCEL_ENV" = preview && test -n "$VERCEL_BRANCH_URL" && VITE_WORKSPACE_ORIGIN="https://$VERCEL_BRANCH_URL" npm run build'
    : 'test "$VERCEL_ENV" = preview && test "$VITE_RELEASE_MODE" = synthetic && npm run build',
  rewrites: [
    ...(workspace ? [{source: apiPath, destination: api + apiPath}] : []),
    ...['/demo/:path*', '/app/:path*', '/auth/callback', '/signin', '/privacy', '/legacy']
      .map(source => ({source, destination: '/index.html'})),
  ],
  headers: [{
    source: '/(.*)',
    headers: [
      {key: 'X-Robots-Tag', value: 'noindex, nofollow'},
      {key: 'X-Content-Type-Options', value: 'nosniff'},
      {key: 'Cache-Control', value: 'private, no-store'},
      {key: 'Referrer-Policy', value: 'no-referrer'},
      {key: 'Content-Security-Policy', value: "default-src 'self'; " + connect +
        "; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'"},
    ],
  }],
}

export const config = previewConfig

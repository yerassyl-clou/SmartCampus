// Production is a separate build. A Preview bundle stays bound to its branch URL.
const env = process.env
const production = env.VERCEL_ENV === 'production'
const workspace = (production || env.VERCEL_ENV === 'preview') &&
  env.VITE_RELEASE_MODE === 'workspace' && env.VITE_APP_MODE === 'workspace'
// Preserve the OAuth-only Preview unless the service UI is explicitly enabled.
const apiPath = env.VITE_SMARTCAMPUS_WORKSPACE_SERVICE === '1'
  ? '/api/v2/:path*' : '/api/v2/session'
const api = env.WORKSPACE_API_ORIGIN || ''
const auth = env.VITE_SUPABASE_URL || ''
const live = 'https://smartcampus.live'
const ref = env.SMARTCAMPUS_PRODUCTION_REF || ''
const project = env.SMARTCAMPUS_PRODUCTION_SUPABASE_REF || ''
const previewProject = env.SMARTCAMPUS_PREVIEW_SUPABASE_REF || ''
const assistantPreviewBranch = 'feature/full-syllabus-assistant'
const integrationBranch = 'integration/smartcampus-course-ai-v2'
const multiProviderBranch = 'integration/smartcampus-assistant-multi-v1'
const phase2Branch = 'integration/smartcampus-assistant-phase2'
const reliabilityBranch = 'integration/smartcampus-assistant-reliability'
const localRecoveryCiBranch = 'integration/smartcampus-assistant-local-recovery'
const phase2Preview = env.VERCEL_ENV === 'preview' && env.VERCEL_TARGET_ENV === 'preview' &&
  env.VERCEL_GIT_COMMIT_REF === phase2Branch
const phase2Canary = ['VITE_SMARTCAMPUS_PHASE2_GROQ_CANARY', 'VITE_SMARTCAMPUS_PHASE2_AXFORGE_CANARY'].some(k => env[k] === '1')
if ((phase2Canary && !phase2Preview) || (phase2Preview && previewProject !== 'tuzspnktaesibhpecrzo')) {
  throw new Error('Invalid Phase 2 canary Preview configuration')
}
if ((env.VITE_SMARTCAMPUS_GEMINI_MAIN === '1' || env.SMARTCAMPUS_GEMINI_REGION_ISSUER_GATE) &&
    (!production || env.VERCEL_TARGET_ENV !== 'production')) {
  throw new Error('Gemini Main and its edge issuer are production-only; Preview wire is fenced')
}
if (env.VITE_SMARTCAMPUS_PUBLIC_AXFORGE === '1' && (!production || env.VERCEL_TARGET_ENV !== 'production')) {
  throw new Error('Invalid public-material production feature configuration')
}
const recoveryPreview = workspace && env.VERCEL_ENV === 'preview' && env.VERCEL_GIT_COMMIT_REF === localRecoveryCiBranch
const assistantPreview = recoveryPreview || (env.VERCEL_ENV === 'preview' &&
  [assistantPreviewBranch, integrationBranch, multiProviderBranch, phase2Branch, reliabilityBranch].includes(env.VERCEL_GIT_COMMIT_REF))
const immutableBackend = /^https:\/\/smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app$/
if (assistantPreview && (
  ([reliabilityBranch, localRecoveryCiBranch].includes(env.VERCEL_GIT_COMMIT_REF) && env.VERCEL_TARGET_ENV !== 'preview') ||
  (recoveryPreview && previewProject !== 'tuzspnktaesibhpecrzo') ||
  env.VERCEL !== '1' || !workspace || env.VITE_SMARTCAMPUS_WORKSPACE_SERVICE !== '1' ||
  env.VITE_API_BASE_URL !== undefined ||
  !/^sb_publishable_[A-Za-z0-9_-]+$/.test(env.VITE_SUPABASE_PUBLISHABLE_KEY || '') ||
  !immutableBackend.test(api)
)) {
  throw new Error('Invalid assistant Preview workspace configuration')
}
if (workspace && !production && (
  !/^[a-z0-9]{20}$/.test(previewProject) || project || env.SMARTCAMPUS_PRODUCTION_WORKSPACE ||
  auth !== 'https://' + previewProject + '.supabase.co'
)) {
  throw new Error('Invalid Preview tenant')
}
if (production && (
  !workspace || env.VERCEL !== '1' || env.SMARTCAMPUS_PRODUCTION_WORKSPACE !== '1' ||
  env.VITE_SMARTCAMPUS_WORKSPACE_SERVICE !== '1' ||
  !/^[a-zA-Z0-9][a-zA-Z0-9._/-]*$/.test(ref) || env.VERCEL_GIT_COMMIT_REF !== ref ||
  !/^[a-z0-9]{20}$/.test(project) || !/^[a-z0-9]{20}$/.test(previewProject) ||
  project === previewProject || auth !== 'https://' + project + '.supabase.co' ||
  !/^sb_publishable_[A-Za-z0-9_-]+$/.test(env.VITE_SUPABASE_PUBLISHABLE_KEY || '') ||
  env.VITE_API_BASE_URL !== undefined ||
  (env.VITE_WORKSPACE_ORIGIN !== undefined && env.VITE_WORKSPACE_ORIGIN !== live) ||
  // Pin the immutable backend deployment, never a moving git branch alias.
  !immutableBackend.test(api)
)) {
  throw new Error('Invalid production workspace configuration')
}
if (workspace && (!/^https:\/\/smartcampus-backend-[a-z0-9-]+-yerassyl-clous-projects\.vercel\.app$/.test(api) ||
    !/^https:\/\/[a-z0-9]+\.supabase\.co$/.test(auth) || env.VITE_API_BASE_URL)) {
  throw new Error('Invalid workspace origins')
}
const connect = workspace ? "connect-src 'self' " + auth : "connect-src 'self'"

// This matches only Vite's content-hashed public output. HTML, callback,
// browser API, unhashed public files and external rewrites stay no-store.
const immutableAsset = '[A-Za-z0-9_-]+-[A-Za-z0-9_-]{8}\\.(?:js|css|webp)'
const host = production ? {has: [{type: 'host', value: 'smartcampus.live'}]} : {}
const deploymentConfig = {
  git: {deploymentEnabled: {main: false, [assistantPreviewBranch]: false, [integrationBranch]: false, [multiProviderBranch]: false, [phase2Branch]: false, [reliabilityBranch]: false, [localRecoveryCiBranch]: false}},
  buildCommand: production
    ? [
        'test "$VERCEL_ENV" = production',
        'test "$SMARTCAMPUS_PRODUCTION_WORKSPACE" = 1',
        'test -n "$SMARTCAMPUS_PRODUCTION_REF"',
        'test "$VERCEL_GIT_COMMIT_REF" = "$SMARTCAMPUS_PRODUCTION_REF"',
        'VITE_WORKSPACE_ORIGIN=' + live + ' npm run build',
      ].join(' && ')
    : workspace
      ? 'test "$VERCEL_ENV" = preview && test -n "$VERCEL_BRANCH_URL" && VITE_WORKSPACE_ORIGIN="https://$VERCEL_BRANCH_URL" npm run build'
      : 'test "$VERCEL_ENV" = preview && test "$VITE_RELEASE_MODE" = synthetic && npm run build',
  rewrites: [
    ...(workspace ? [{source: apiPath, destination: api + apiPath, ...host}] : []),
    ...['/demo/:path*', '/app/:path*', '/auth/callback', '/signin', '/privacy', '/legacy']
      .map(source => ({source, destination: '/index.html', ...host})),
  ],
  headers: [{
    source: '/(.*)',
    headers: [
      {key: 'X-Robots-Tag', value: 'noindex, nofollow'},
      {key: 'X-Content-Type-Options', value: 'nosniff'},
      {key: 'Referrer-Policy', value: 'no-referrer'},
      {key: 'Content-Security-Policy', value: "default-src 'self'; " + connect +
        "; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'none'"},
    ],
  }, {
    source: '/((?!assets/' + immutableAsset + '$).*)',
    headers: [{key: 'Cache-Control', value: 'private, no-store'}],
  }, {
    source: '/assets/(' + immutableAsset + ')',
    headers: [{key: 'Cache-Control', value: 'public, max-age=31536000, immutable'}],
  }],
}

export const config = deploymentConfig

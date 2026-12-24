/** Route mapping from the accepted FINAL-01 and FINAL-02 contracts. */
export const phase2GroqPreview = import.meta.env?.VITE_SMARTCAMPUS_PHASE2_GROQ_CANARY === '1' &&
  import.meta.env?.VITE_SUPABASE_URL === 'https://tuzspnktaesibhpecrzo.supabase.co'

export const phase2AxForgePreview = import.meta.env?.VITE_SMARTCAMPUS_PHASE2_AXFORGE_CANARY === '1' &&
  import.meta.env?.VITE_SUPABASE_URL === 'https://tuzspnktaesibhpecrzo.supabase.co'

// Privacy controls are available on the canonical tenant independently of
// the optional public Ax wire flag. Opening the privacy panel is lazy.
export const publicAxForgePrivacyEnabled =
  import.meta.env?.VITE_WORKSPACE_ORIGIN === 'https://smartcampus.live' &&
  import.meta.env?.VITE_SUPABASE_URL === 'https://xfixvobhhzdvxajjwjlj.supabase.co'

export const publicAxForgeEnabled = import.meta.env?.VITE_SMARTCAMPUS_PUBLIC_AXFORGE === '1' &&
  import.meta.env?.VITE_WORKSPACE_ORIGIN === 'https://smartcampus.live'

// Frontend compatibility fence; the backend independently verifies its
// own enabled capability, actor, document, consent and quotas.
export const autoTurnsEnabled = import.meta.env?.VITE_SMARTCAMPUS_AUTO_TURNS === '1'
// Recipient privacy controls remain available to an authenticated production
// learner even when the provider or Auto wire flag is independently paused.
export const geminiPrivacyEnabled = import.meta.env?.VITE_WORKSPACE_ORIGIN === 'https://smartcampus.live'
export const geminiMainEnabled = geminiPrivacyEnabled && autoTurnsEnabled &&
  import.meta.env?.VITE_SMARTCAMPUS_GEMINI_MAIN === '1'

export const v2Routes = Object.freeze({
  landing: {path: '/', access: 'public'},
  privacy: {path: '/privacy', access: 'public'},
  signIn: {path: '/signin', access: 'public'},
  callback: {path: '/auth/callback', access: 'public'},
  demo: {path: '/demo', access: 'synthetic'},
  demoCourse: {path: '/demo/course/:slug', access: 'synthetic'},
  courses: {path: '/app/courses', access: 'verified-session'},
  course: {path: '/app/courses/:id', access: 'verified-session'},
  thread: {path: '/app/courses/:courseId/chats/:threadId', access: 'verified-session'},
  deadlines: {path: '/app/deadlines', access: 'verified-session'},
  profile: {path: '/app/profile', access: 'verified-session'},
  settings: {path: '/app/settings', access: 'verified-session'},
  admin: {path: '/app/admin', access: 'verified-admin'},
  ...(phase2GroqPreview ? {groqPreview: {path:'/app/ops/groq-preview',access:'verified-session'}} : {}),
  ...(phase2AxForgePreview ? {axForgePreview: {path:'/app/ops/axforge-preview',access:'verified-session'}} : {}),
});

const privateRoutes = Object.values(v2Routes).filter(route => route.access.startsWith('verified'))

export function matchRoute(pathname) {
  for (const [id, route] of Object.entries(v2Routes)) {
    const names = [...route.path.matchAll(/:(\w+)/g)].map(match => match[1])
    const pattern = route.path.replace(/:\w+/g, '([a-zA-Z0-9_-]{1,128})')
    const match = pathname.match(new RegExp(`^${pattern}${id==='landing'?'':'/?'}$`))
    if (match) return {...route, id, params: Object.fromEntries(names.map((name,i) => [name,match[i+1]]))}
  }
  return {id:'missing',access:pathname.startsWith('/app/')?'verified-session':'public',params:{}}
}

export function allowedReturn(value) {
  if (typeof value !== 'string' || !/^\/app\/[A-Za-z0-9/_-]+$/.test(value) || value.trim() !== value) {
    return v2Routes.courses.path
  }
  const route = matchRoute(value)
  return privateRoutes.some(item => item.path === route.path) ? value : v2Routes.courses.path
}

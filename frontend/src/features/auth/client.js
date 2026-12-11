import { createClient } from '@supabase/supabase-js'

export { verifySession } from './workspaceApi.js'

let client
export function authClient(config) {
  client ??= createClient(config.authOrigin, config.key, {
    auth: { flowType: 'pkce', detectSessionInUrl: false, persistSession: true, autoRefreshToken: true },
  })
  return client
}

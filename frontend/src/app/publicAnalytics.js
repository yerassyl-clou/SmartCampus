// Measurement is restricted to public routes. privacy-v2 grants workspace processing,
// not permission to disclose account navigation; never inspect account or document data.
const site = 'https://smartcampus.live'
const publicPaths = new Set(['/', '/privacy', '/demo', '/demo/course/design-research'])

// Only these public platform origins are suitable referral labels. Tenant-specific
// or arbitrary subdomains can encode identities even when the path is empty.
const referrerOrigins = new Set([site,
  'https://www.google.com', 'https://www.google.kz', 'https://t.me',
  'https://web.telegram.org', 'https://www.instagram.com', 'https://l.instagram.com',
  'https://www.whatsapp.com', 'https://web.whatsapp.com', 'https://wa.me',
])

export function publicPageURL(value) {
  try {
    const url = new URL(value)
    if (url.origin !== site || url.username || url.password) return null
    const path = url.pathname.replace(/\/$/, '') || '/'
    return publicPaths.has(path) ? site + path : null
  } catch { return null }
}

export function safeReferrer(value) {
  if (value === '') return true
  try {
    const ref = new URL(value)
    // The provider reads document.referrer separately from beforeSend. A full
    // path, query or credentials can include personal data, so drop the visit.
    return referrerOrigins.has(ref.origin) && value === ref.origin + '/'
  } catch { return false }
}

export function mayMeasurePage() {
  try {
    return !!publicPageURL(location.href) && safeReferrer(document.referrer) &&
      navigator.globalPrivacyControl !== true && navigator.doNotTrack !== '1' &&
      // The SDK can append prior identify/group traits independently of the URL.
      !localStorage.getItem('__va_attribution')
  } catch { return false }
}

export function beforePublicPageview(event) {
  if (!mayMeasurePage() || event?.type !== 'pageview') return null
  const url = publicPageURL(event.url)
  // Do not forward an arbitrary payload, custom properties, query or fragment.
  return url ? {type: 'pageview', url} : null
}

const tusVersion = '1.0.0'
export const maxFileBytes = 10_000_000
// Leave margin below the standard Vercel request size limit.
const chunkBytes = 3 * 1024 * 1024
const loopbackHosts = new Set(['localhost', '127.0.0.1', '[::1]'])
const storageHeaders = new Set(['authorization', 'apikey', 'x-signature'])

export class TusUploadError extends Error {
  constructor(code, status) {
    super(`TUS upload failed (${code})`)
    this.name = 'TusUploadError'
    this.code = code
    this.status = status
  }
}

function authorizedTarget(uploadUrl, allowedOrigin) {
  let target
  try {
    target = new URL(uploadUrl)
  } catch {
    throw new TusUploadError('invalid-target')
  }
  const secure = target.protocol === 'https:' ||
    (target.protocol === 'http:' && loopbackHosts.has(target.hostname))
  if (!secure || target.origin !== allowedOrigin || target.username || target.password ||
      target.href.includes('#')) {
    throw new TusUploadError('invalid-target')
  }
  return target.href
}

function credentialHeaders(input) {
  let headers
  try {
    headers = new Headers(input)
  } catch {
    throw new TusUploadError('invalid-headers')
  }
  for (const name of headers.keys()) {
    if (!storageHeaders.has(name)) throw new TusUploadError('invalid-headers')
  }
  headers.set('Tus-Resumable', tusVersion)
  return headers
}

function statusError(status) {
  if (status === 404 || status === 410) return new TusUploadError('expired', status)
  if (status === 401 || status === 403) return new TusUploadError('denied', status)
  if (status === 409) return new TusUploadError('conflict', status)
  return new TusUploadError(status >= 400 ? 'http' : 'protocol', status)
}

async function request(target, method, headers, signal, body) {
  signal?.throwIfAborted()
  let response
  try {
    response = await fetch(target, {
      method,
      headers,
      signal,
      body,
      cache: 'no-store',
      // Vercel authenticates the same-origin workspace proxy via its deployment cookie.
      credentials: new URL(target).origin === globalThis.location?.origin ? 'same-origin' : 'omit',
      redirect: 'error',
      referrerPolicy: 'no-referrer',
    })
  } catch {
    signal?.throwIfAborted()
    throw new TusUploadError('network')
  }
  signal?.throwIfAborted()
  const expectedStatus = response.status === 204 || (method === 'HEAD' && response.status === 200)
  if (!expectedStatus) throw statusError(response.status)
  if (response.headers.get('Tus-Resumable') !== tusVersion) {
    throw new TusUploadError('protocol', response.status)
  }
  return response
}

function integerHeader(response, name) {
  const value = response.headers.get(name)
  const number = value !== null && /^\d+$/.test(value) ? Number(value) : NaN
  if (!Number.isSafeInteger(number)) throw new TusUploadError('protocol', response.status)
  return number
}

/**
 * Transfer a file to the exact existing TUS resource authorized by the lease adapter.
 * The adapter supplies the configured storage origin, any explicit storage credentials,
 * and the same original file on each attempt. Each attempt starts with a fresh HEAD.
 * After success the adapter can finalize the reservation through the application API.
 */
export async function uploadTus(file, { uploadUrl, allowedOrigin, headers, signal, onProgress } = {}) {
  if (!(file instanceof Blob) || file.size === 0 || file.size > maxFileBytes) {
    throw new TusUploadError('invalid-file')
  }
  const target = authorizedTarget(uploadUrl, allowedOrigin)
  const headHeaders = credentialHeaders(headers)
  const head = await request(target, 'HEAD', headHeaders, signal)
  let offset = integerHeader(head, 'Upload-Offset')
  if (integerHeader(head, 'Upload-Length') !== file.size || offset > file.size) {
    throw new TusUploadError('protocol', head.status)
  }
  onProgress?.(offset)

  const patchHeaders = new Headers(headHeaders)
  patchHeaders.set('Content-Type', 'application/offset+octet-stream')
  while (offset < file.size) {
    const end = Math.min(offset + chunkBytes, file.size)
    patchHeaders.set('Upload-Offset', String(offset))
    const patch = await request(target, 'PATCH', patchHeaders, signal, file.slice(offset, end))
    if (integerHeader(patch, 'Upload-Offset') !== end) {
      throw new TusUploadError('protocol', patch.status)
    }
    offset = end
    onProgress?.(offset)
  }
  signal?.throwIfAborted()
  return { offset }
}

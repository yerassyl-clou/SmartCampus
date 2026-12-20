import { requireWorkspaceUuid } from '../auth/verifiedWorkspace.js'
import { createReservedUpload } from './reservedUpload.js'

// The resource is derived here. No location or signed URL from a receipt is trusted.
function resource(path, accessToken) {
  if (!accessToken || typeof accessToken !== 'string') throw new TypeError('Missing workspace session')
  return {
    allowedOrigin: location.origin,
    uploadUrl: location.origin + '/api/v2/' + path,
    headers: { Authorization: 'Bearer ' + accessToken },
  }
}

export function createTransfer({ client, file, courseId, syllabus, accessToken }) {
  const idempotencyKey = crypto.randomUUID()
  let upload
  let sha256
  let id
  let intent
  const cancelKey = crypto.randomUUID()
  async function run(signal, onProgress) {
    if (!upload) {
      if (!sha256) {
        const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
        sha256 = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('')
      }
      signal.throwIfAborted()
      const { data } = await client.reserveUpload(courseId, file, { idempotencyKey, syllabus, sha256, signal })
      signal.throwIfAborted()
      id = requireWorkspaceUuid(data.document_id)
      intent = requireWorkspaceUuid(data.intent_id)
      if (['processing', 'ready', 'failed'].includes(data.status)) return { id, status: data.status }
      if (data.status !== 'reserved') throw new TypeError('Unexpected reservation status')
      upload = createReservedUpload({
        client, file, reservation: data, resource: resource('uploads/' + intent, accessToken),
      })
    }
    const { data } = await upload.run({ signal, onProgress })
    if (data?.id !== id || !['ready', 'failed', 'processing'].includes(data.status)) throw new TypeError('Unexpected receipt')
    return data
  }
  run.cancel = async signal => {
    if (!intent) return
    const {uploadUrl,headers} = resource('uploads/' + intent, accessToken)
    const res = await fetch(uploadUrl, {
      method:'DELETE', headers:{...headers,'Idempotency-Key':cancelKey},
      signal, credentials:'same-origin', cache:'no-store', redirect:'error', referrerPolicy:'no-referrer',
    })
    if (![204,404,410].includes(res.status)) throw res
  }
  return run
}

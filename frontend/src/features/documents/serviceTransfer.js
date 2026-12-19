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
  let id
  return async function run(signal, onProgress) {
    if (!upload) {
      const { data } = await client.reserveUpload(courseId, file, { idempotencyKey, syllabus, signal })
      signal.throwIfAborted()
      id = requireWorkspaceUuid(data.document_id)
      const intent = requireWorkspaceUuid(data.intent_id)
      if (data.status !== 'reserved') throw new TypeError('Unexpected reservation status')
      upload = createReservedUpload({
        client, file, reservation: data, resource: resource('uploads/' + intent, accessToken),
      })
    }
    const { data } = await upload.run({ signal, onProgress })
    if (data?.id !== id || !['ready', 'failed'].includes(data.status)) throw new TypeError('Unexpected receipt')
    return data
  }
}

export async function downloadFile({id,title}, accessToken, signal) {
  const path = 'documents/' + requireWorkspaceUuid(id) + '/download'
  const {uploadUrl,headers} = resource(path, accessToken)
  const response = await fetch(uploadUrl, {
    headers, signal: AbortSignal.any([signal,AbortSignal.timeout(60000)]),
    cache:'no-store', redirect:'error', credentials:'omit', referrerPolicy:'no-referrer',
  })
  if (!response.ok) throw response
  const file = await response.blob()
  signal.throwIfAborted()
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(file)
  anchor.download = title.replace(/[\\/\u0000-\u001f\u202a-\u202e\u2066-\u2069]/g, '_')
  try {
    anchor.click()
  } finally {
    setTimeout(() => URL.revokeObjectURL(anchor.href), 60000)
  }
}

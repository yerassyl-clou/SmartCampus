import { uploadTus } from './tusUpload.js'

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i

// One owner, file and reservation per instance. The issuer must first identify the
// existing TUS resource and supply its storage credentials independently of the API.
export function createReservedUpload({ client:defaultClient, reservation, file, resource:defaultResource, finalizeKey = crypto.randomUUID() }) {
  const { document_id: documentId, version } = reservation
  if (typeof documentId !== 'string' || !uuid.test(documentId) ||
      !Number.isSafeInteger(version) || version < 1) throw new TypeError('Invalid document reservation')
  if (typeof finalizeKey !== 'string' || !uuid.test(finalizeKey)) throw new TypeError('Invalid finalization key')
  let transferred = false
  let receipt
  let busy = false

  return {
    async run({ signal, onProgress, client=defaultClient, resource=defaultResource } = {}) {
      if (busy) throw new Error('Upload already in progress')
      signal?.throwIfAborted()
      if (receipt) return receipt
      busy = true
      try {
        if (!transferred) {
          const { uploadUrl, allowedOrigin, headers } = resource
          await uploadTus(file, { uploadUrl, allowedOrigin, headers, onProgress, signal })
          transferred = true
        }
        // Retain this key across ambiguous finalization outcomes. A processing
        // or duplicate response is authoritative and is returned intact.
        receipt = await client.finalizeDocument(documentId, version, { idempotencyKey: finalizeKey, signal })
        return receipt
      } finally {
        busy = false
      }
    },
  }
}

import { maxFileBytes } from './tusUpload.js'
import {partialSearchBody,partialCitationBody} from './partialOcrContract.js'

// Control requests from the v2 playbook, with request examples pinned to PR #55.
// Storage transfer uses a separately authorized TUS resource.
export const mimeTypes = {
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}

export function documentOperations({ call, uuid, pagination, invalidInput }) {
  const documentPath = id => '/documents/' + uuid(id)
  const coursePath = id => '/courses/' + uuid(id)
  const candidatePath = id => '/candidates/' + uuid(id)

  function versioned(action, id, version, { idempotencyKey, signal } = {}) {
    if (!Number.isSafeInteger(version) || version < 1) throw invalidInput()
    return call('POST', documentPath(id) + action, { body: { version }, idempotencyKey, signal })
  }

  return {
    async listDocuments(courseId, options = {}) {
      return call('GET', coursePath(courseId) + '/documents' + pagination(options), { signal: options.signal })
    },
    async reserveUpload(courseId, file, { idempotencyKey, signal, syllabus = false, sha256 } = {}) {
      const name = file?.name
      const suffix = typeof name === 'string' && /\.(pdf|docx)$/i.exec(name)?.[1].toLowerCase()
      if (typeof syllabus !== 'boolean' || !suffix || !Number.isSafeInteger(file.size) || file.size < 1 || file.size > maxFileBytes ||
          (file.type && file.type !== mimeTypes[suffix])) throw invalidInput()
      if (sha256 !== undefined && !/^[a-f0-9]{64}$/.test(sha256)) throw invalidInput()
      return call('POST', coursePath(courseId) + '/uploads', {
        idempotencyKey, signal, body: { name, mime: mimeTypes[suffix], bytes: file.size, syllabus, sha256 },
      })
    },
    async finalizeDocument(id, version, options) {
      return versioned('/finalize', id, version, options)
    },
    async retryDocument(id, version, options) {
      return versioned('/retry', id, version, options)
    },
    async declareSyllabus(id,{idempotencyKey,signal}={}) {
      return call('PATCH',documentPath(id)+'/syllabus',{body:{syllabus:true},idempotencyKey,signal})
    },
    async deleteDocument(id, { idempotencyKey, signal } = {}) {
      return call('DELETE', documentPath(id), { idempotencyKey, signal })
    },
    async getDocumentSource(id, { signal, chunkId } = {}) {
      const query = chunkId === undefined ? '' : '?chunk_id=' + uuid(chunkId)
      return call('GET', documentPath(id) + '/source' + query, { signal })
    },
    async getPartialDocumentSource(id, { signal, offset = 0 } = {}) {
      if (!Number.isSafeInteger(offset) || offset < 0 || offset > 499) throw invalidInput()
      return call('GET', documentPath(id) + '/partial-source?offset=' + offset, { signal })
    },
    async searchPartialDocument(courseId,id,input,{signal}={}) {
      const body=partialSearchBody(input)
      return call('POST',coursePath(courseId)+documentPath(id)+'/partial-search',{body,signal,idempotencyKey:crypto.randomUUID()})
    },
    async openPartialCitation(courseId,id,input,{signal}={}) {
      const body=partialCitationBody(input)
      return call('POST',coursePath(courseId)+documentPath(id)+'/partial-citation',{body,signal,idempotencyKey:crypto.randomUUID()})
    },
    async listCandidates(courseId, options = {}) {
      return call('GET', coursePath(courseId) + '/candidates' + pagination(options), { signal: options.signal })
    },
    async confirmCandidate(id, { idempotencyKey, signal } = {}) {
      return call('POST', candidatePath(id) + '/confirm', { body: {}, idempotencyKey, signal })
    },
    async rejectCandidate(id, { idempotencyKey, signal } = {}) {
      return call('POST', candidatePath(id) + '/reject', { body: {}, idempotencyKey, signal })
    },
  }
}

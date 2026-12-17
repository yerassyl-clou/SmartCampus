import { test, expect } from '@playwright/test'
import { ChatApiError, messageRow, sourceRow, threadRow } from '../src/features/chat/chatClient.js'

const uuid = n => '00000000-0000-4000-8000-' + String(n).padStart(12, '0')
const citation = { document_id: uuid(3), chunk_id: uuid(4), page_or_section: 'Section 3', quote: 'Original text' }
const answer = { id: uuid(5), role: 'assistant', kind: 'grounded', locale: 'kk', text: 'Жауап', citations: [citation] }

test('history requires the requested course and a separate thread ID', () => {
  const thread = { id: uuid(2), course_id: uuid(1) }
  expect(threadRow(thread, uuid(1)).id).toBe(thread.id)
  expect(() => threadRow(thread, uuid(3))).toThrow(ChatApiError)
  expect(() => threadRow({ ...thread, id: uuid(1) }, uuid(1))).toThrow(ChatApiError)
})

test('a grounded answer needs a locator, original excerpt and valid identifiers', () => {
  expect(messageRow(answer).citations).toEqual([citation])
  for (const change of [{ quote: ' ' }, { page_or_section: '' }, { chunk_id: null }, { document_id: uuid(3) + '\\n' }]) {
    expect(() => sourceRow({ ...citation, ...change })).toThrow(ChatApiError)
  }
  expect(() => messageRow({ ...answer, citations: [] })).toThrow(ChatApiError)
  expect(() => messageRow({ ...answer, kind: 'insufficient' })).toThrow(ChatApiError)
  expect(messageRow({ ...answer, kind: 'insufficient', citations: [] }).citations).toEqual([])
  expect(messageRow({ ...answer, role: 'user' }).citations).toBeUndefined()
})

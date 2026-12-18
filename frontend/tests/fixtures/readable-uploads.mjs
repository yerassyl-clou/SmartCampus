import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

function syllabusPdf(size) {
  const content = [
    'BT',
    '/F1 12 Tf',
    '72 720 Td',
    '(Synthetic course syllabus) Tj',
    '0 -18 Td',
    '(Project proposal is due on 2026-11-28.) Tj',
    '0 -18 Td',
    '(Peer review takes place in Week 8.) Tj',
    'ET',
    '',
  ].join('\n')
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${Buffer.byteLength(content)} >>\nstream\n${content}endstream`,
  ]
  let body = '%PDF-1.4\n'
  const offsets = objects.map((object, index) => {
    const offset = Buffer.byteLength(body)
    body += `${index + 1} 0 obj\n${object}\nendobj\n`
    return offset
  })
  const digits = offset => String(offset).padStart(10, '0')
  const trailer = offset => [
    'xref',
    `0 ${objects.length + 1}`,
    '0000000000 65535 f ',
    ...offsets.map(objectOffset => `${digits(objectOffset)} 00000 n `),
    `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>`,
    `startxref\n${digits(offset)}\n%%EOF\n`,
  ].join('\n')
  const prefix = Buffer.from(body)
  const minimumSize = prefix.length + Buffer.byteLength(trailer(prefix.length))
  const paddingLength = (size ?? minimumSize) - minimumSize
  if (paddingLength < 0) throw new RangeError('PDF target size is too small')

  // Pad outside the objects so the page stream and all object offsets stay fixed.
  const padding = Buffer.alloc(paddingLength, 0x20)
  if (padding.length) padding[padding.length - 1] = 0x0a
  return Buffer.concat([prefix, padding, Buffer.from(trailer(prefix.length + padding.length))])
}

function pdf(name, size) {
  return { name, mimeType: 'application/pdf', buffer: syllabusPdf(size) }
}

export const readableUploads = {
  maxPdf: () => pdf('fixture-interrupted.pdf', 10_000_000),
  oversizedPdf: () => pdf('oversized.pdf', 10_000_001),
  retryPdf: () => pdf('fixture-expired.pdf'),
  docx: () => ({
    name: 'outline.docx',
    mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    buffer: readFileSync(new URL('./outline.docx', import.meta.url)),
  }),
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const outputDir = process.argv[2]
  if (!outputDir) throw new Error('Usage: node tests/fixtures/readable-uploads.mjs OUTPUT_DIR')
  mkdirSync(outputDir, { recursive: true })
  const maxPdf = readableUploads.maxPdf()
  const inputs = [
    maxPdf, { ...maxPdf, name: 'same-bytes.pdf' },
    readableUploads.oversizedPdf(), readableUploads.retryPdf(), readableUploads.docx(),
  ]
  for (const { name, buffer } of inputs) writeFileSync(join(outputDir, name), buffer)
}

// Shared, exact first-party recipient notice validation. Readiness is not
// consent or per-question eligibility, and this DTO contains no grant/key.
export function parseGeminiNotice(data) {
  if (!data || typeof data!=='object' || Array.isArray(data) ||
      Object.keys(data).sort().join(',')!=='accepted,notice,ready,revision,text' ||
      data.notice!=='workspace-gemini-free-v1' || typeof data.ready!=='boolean' ||
      typeof data.accepted!=='boolean' || !Number.isSafeInteger(data.revision) || data.revision<0 ||
      !data.text || typeof data.text!=='object' || Array.isArray(data.text) ||
      Object.keys(data.text).sort().join(',')!=='en,kk,ru' ||
      !['en','ru','kk'].every(l=>typeof data.text[l]==='string' && data.text[l].trim().length>=80 && data.text[l].length<=1600))
    throw new Error('Invalid Gemini notice')
  return {ready:data.ready,accepted:data.accepted,notice:data.notice,revision:data.revision,text:{...data.text}}
}

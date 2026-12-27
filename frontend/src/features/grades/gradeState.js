// The API canonicalizes decimals to strings, trims labels, and fills optional
// values. Use a semantic comparison so a no-op response with the same revision
// neither fabricates a failed save nor discards genuinely different edits.
const decimalKeys = new Set(['weight','max','score','earned','min','gpa'])
function normal(value,key){
  if(value==null)return null
  if(Array.isArray(value))return value.map(v=>normal(v,''))
  if(typeof value==='object'){
    const out={}
    for(const k of Object.keys(value).sort()){
      if(value[k]==null || (['items','scale'].includes(k)&&Array.isArray(value[k])&&!value[k].length))continue
      out[k]=normal(value[k],k)
    }
    return out
  }
  if(decimalKeys.has(key) && ((typeof value==='string' && /^\d+(\.\d{1,4})?$/.test(value))||typeof value==='number'))return Number(value)
  if((key==='label'||key==='letter') && typeof value==='string')return value.trim()
  return value
}
export const gradeSignature = draft=>JSON.stringify(normal(draft,''))

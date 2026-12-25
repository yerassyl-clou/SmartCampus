// The held partial-PDF lane is a read-only, first-party lookup. Do not use
// ordinary source, chat, Auto or provider DTOs for these opaque proofs.
const hex=/^[a-f0-9]{64}$/
const locatorPattern=/^page:([1-9][0-9]{0,2})(?:,row:[1-9][0-9]{0,5})?$/
const locales=new Set(['en','ru','kk'])
const integer=(value,min,max)=>Number.isSafeInteger(value)&&value>=min&&value<=max
const exactKeys=(value,keys)=>!!value&&typeof value==='object'&&!Array.isArray(value)&&
  Object.keys(value).length===keys.length&&keys.every(key=>Object.hasOwn(value,key))
const fail=()=>{throw new Error('Invalid partial PDF lookup proof')}
export const validPartialReceipt=value=>typeof value==='string'&&hex.test(value)

export function partialCoverage(value){
  const pages=value?.missing_pages,total=value?.page_count
  if(!integer(total,2,500)||!Array.isArray(pages)||pages.length<1||pages.length>=total||
    pages.some((page,index)=>!integer(page,1,total)||(index>0&&pages[index-1]>=page)))fail()
  // Optional capability must be valid, but a malformed optional receipt
  // must not break the existing coverage-only legacy viewer.
  return {page_count:total,missing_pages:[...pages],...(validPartialReceipt(value.receipt)?{receipt:value.receipt}:{})}
}
export function validPartialQuestion(question){
  return typeof question==='string'&&!!question.trim()&&[...question].length<=180&&!/\p{Cs}/u.test(question)
}
export function partialSearchBody({receipt,question,locale}={}){
  if(!validPartialReceipt(receipt)||!validPartialQuestion(question)||!locales.has(locale))fail()
  // Preserve the submitted question exactly, including visible whitespace.
  return {receipt,question,locale}
}
export function partialCitationBody(input={}){
  const result=partialSearchBody(input)
  const {chunk_index,quote_start,quote_end,quote_sha256}=input
  if(!integer(chunk_index,0,499)||!integer(quote_start,0,1199)||!integer(quote_end,1,1200)||
    quote_end<=quote_start||quote_end-quote_start>500||!validPartialReceipt(quote_sha256))fail()
  return {...result,chunk_index,quote_start,quote_end,quote_sha256}
}

const metadataKeys=['id','receipt','page_count','missing_pages','locale','status','mode','source_kind','complete','saved']
function verifyMetadata(data,scope,locale,extraKeys){
  if(!exactKeys(data,[...metadataKeys,...extraKeys])||data.id!==scope.id||data.receipt!==scope.receipt||
    !validPartialReceipt(data.receipt)||data.locale!==locale||data.complete!==false||data.saved!==false||
    data.mode!=='local_only'||data.source_kind!=='partial_pdf_ocr')fail()
  const coverage=partialCoverage(data)
  if(coverage.page_count!==scope.page_count||coverage.missing_pages.length!==scope.missing_pages.length||
    coverage.missing_pages.some((page,index)=>page!==scope.missing_pages[index]))fail()
}
const citationKeys=['chunk_index','locator','page','quote_start','quote_end','quote','quote_sha256']
function verifyCitation(citation,scope){
  if(!exactKeys(citation,citationKeys))fail()
  const {chunk_index,locator,page,quote_start,quote_end,quote,quote_sha256}=citation
  const found=typeof locator==='string'&&locatorPattern.exec(locator)
  if(!found||!integer(page,1,scope.page_count)||page!==Number(found[1])||scope.missing_pages.includes(page)||
    !integer(chunk_index,0,499)||!integer(quote_start,0,1199)||!integer(quote_end,1,1200)||quote_end<=quote_start||
    typeof quote!=='string'||!quote.trim()||[...quote].length>500||/[\p{Cc}\p{Cs}\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]/u.test(quote)||
    // Shape check only in Unicode code points. Never derive, shift, slice,
    // rehash or otherwise replace the Python offsets / proof from the wire.
    quote_end-quote_start!==[...quote].length||!validPartialReceipt(quote_sha256))fail()
  return {...citation}
}
export function partialSearchResult(data,scope,locale){
  verifyMetadata(data,scope,locale,['citations'])
  if(!['partial_excerpt','no_matching_excerpt','search_limited'].includes(data.status)||!Array.isArray(data.citations)||
    (data.status==='partial_excerpt'?(data.citations.length<1||data.citations.length>3):data.citations.length!==0))fail()
  const citations=data.citations.map(row=>verifyCitation(row,scope))
  const hashes=new Set(),quotes=new Set()
  let previous=null
  for(const c of citations){
    if(hashes.has(c.quote_sha256)||quotes.has(c.quote))fail()
    // The pinned selector scans ordered chunks and complete nonoverlapping
    // source lines. A single chunk cannot have two different locators.
    if(previous&&(c.chunk_index<previous.chunk_index||c.page<previous.page||
      (c.chunk_index===previous.chunk_index&&(c.locator!==previous.locator||c.quote_start<previous.quote_end))))fail()
    hashes.add(c.quote_sha256);quotes.add(c.quote);previous=c
  }
  return {status:data.status,citations}
}
export function partialCitationResult(data,scope,locale,expected){
  verifyMetadata(data,scope,locale,['citation','excerpt'])
  if(data.status!=='partial_excerpt')fail()
  const citation=verifyCitation(data.citation,scope)
  if(!citationKeys.every(key=>citation[key]===expected[key])||data.excerpt!==citation.quote)fail()
  return citation
}

import React, { useEffect, useRef, useState } from 'react'
import { Action, Card } from '../../app/components.jsx'

const path='/_ops/phase2/groq-canary'
const noticeHash='593ba661c3909b7b779eca1e453f58c995c1922e7ad434712244198e51b49347'
const notice='Protected SmartCampus Preview only: Groq, Inc. receives exactly one SmartCampus-authored QA question '+
  'and one public help quote. No student data, files or history. This Free GPT-OSS 20B Inference test requires '+
  'ZDR; its automatic volatile prefix cache expires after two hours of inactivity. A confirmed attempt cannot be repeated.'
const states=new Set(['ready','marked','settled','uncertain','paused'])
const stateText={
  ready:'Reviewed lease ready. No request has been sent.',
  marked:'The one attempt is marked. Do not resend.',
  settled:'The one attempt is settled.',
  uncertain:'Delivery or usage is uncertain. Do not resend.',
  paused:'Groq QA is paused.',
}

export function GroqPreviewCanary({call}) {
  const [status,setStatus]=useState(null)
  const [detail,setDetail]=useState('')
  const [tokens,setTokens]=useState(null)
  const [busy,setBusy]=useState(false)
  const launched=useRef(false)
  const writes=useRef(false)
  const controller=useRef(null)
  const alive=useRef(true)

  async function refresh() {
    controller.current?.abort()
    const query=new AbortController()
    controller.current=query
    try {
      const {data}=await call('GET',path,{signal:query.signal})
      if (!query.signal.aborted) {
        if (!states.has(data?.state) || data.notice_sha256!==noticeHash || data.notice!==notice)
          throw new Error('Preview response mismatch')
        setStatus(data.state)
      }
    } catch {
      if (!query.signal.aborted) setStatus(null)
    }
  }

  useEffect(()=>{
    alive.current=true
    launched.current=false
    writes.current=false
    setDetail('')
    setTokens(null)
    setBusy(false)
    refresh()
    return ()=>{
      alive.current=false
      controller.current?.abort()
    }
  },[call])

  async function action(method) {
    if (writes.current || (method==='POST' && (status!=='ready' || launched.current))) return
    writes.current=true
    if (method==='POST') launched.current=true
    setBusy(true)
    setDetail('')
    try {
      const options={idempotencyKey:crypto.randomUUID()}
      if (method==='POST') options.body={accepted:true,notice_sha256:noticeHash}
      const {data}=await call(method,path,options)
      if (method==='POST' && (data?.state!=='settled' || data.grounded!==true ||
          data.model!=='openai/gpt-oss-20b' || !Number.isInteger(data.tokens) || data.tokens<1 || data.tokens>1500))
        throw new Error('Preview response mismatch')
      if (method==='DELETE' && data?.state!=='paused') throw new Error('Preview response mismatch')
      if (!alive.current) return
      if (method==='POST') {
        setTokens(data.tokens)
        setDetail('Verified exact grounded result.')
      } else {
        setTokens(null)
        setDetail('The QA lease was paused.')
      }
      await refresh()
    } catch {
      if (alive.current) {
        setTokens(null)
        setDetail(method==='POST' ? 'No verified result. Check status; do not resend.' : 'Pause not confirmed. Check status.')
        await refresh()
      }
    } finally {
      if (alive.current) {
        writes.current=false
        setBusy(false)
      }
    }
  }

  return <Card narrow>
    <h1>Protected Groq QA</h1>
    <p role="status">{status ? stateText[status] : 'No verified Groq QA lease is available.'}</p>
    {status && <p>{notice}</p>}
    <div className="sc-actions">
      {status==='ready' && !launched.current &&
        <Action primary disabled={busy} onClick={()=>action('POST')}>Accept notice and run one test</Action>}
      {status && status!=='paused' && <Action disabled={busy} onClick={()=>action('DELETE')}>Pause QA lease</Action>}
      <Action disabled={busy} onClick={refresh}>Check status</Action>
    </div>
    {detail && <p role="status">{detail}</p>}
    {Number.isInteger(tokens) && <p>GPT-OSS 20B: {tokens} actual tokens.</p>}
  </Card>
}

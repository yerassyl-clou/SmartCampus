// Direct first-party Vercel Function, NOT the external backend rewrite.
// Hold the issuer gate until actual platform geo-header provenance and
// spoof/forwarding negatives are independently verified. No provider call,
// IP persistence, session lookup, body content or returned raw bearer.
import {createHash,createHmac,randomUUID} from 'node:crypto'
import {isIP} from 'node:net'

const uuid=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/
const bearer=/^Bearer [A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/
const dpl=/^dpl_[A-Za-z0-9]{8,64}$/
const sha=/^[0-9a-f]{40}$/
const secretPattern=/^[0-9a-f]{64}$/
const hostPattern=/^https:\/\/(smartcampus-backend-[a-z0-9]{9}-yerassyl-clous-projects\.vercel\.app)$/
const canonical=value=>JSON.stringify(Object.fromEntries(Object.keys(value).sort().map(k=>[k,value[k]])))
const hash=value=>createHash('sha256').update(value,'ascii').digest('hex')

function single(req,name) {
  if (!Array.isArray(req.rawHeaders)) return null
  const vals=[]
  for(let i=0;i<req.rawHeaders.length;i+=2) {
    if (typeof req.rawHeaders[i]==='string' && req.rawHeaders[i].toLowerCase()===name) vals.push(req.rawHeaders[i+1])
  }
  return vals.length===1 && typeof vals[0]==='string' ? vals[0] : null
}

export function regionProof(req,env,now=Math.floor(Date.now()/1000)) {
  if (env.VERCEL!=='1' || env.VERCEL_ENV!=='production' || env.VERCEL_TARGET_ENV!=='production' ||
      env.SMARTCAMPUS_GEMINI_REGION_ISSUER_GATE!=='verified-direct-edge-v1' ||
      !dpl.test(env.VERCEL_DEPLOYMENT_ID||'') || !sha.test(env.VERCEL_GIT_COMMIT_SHA||'') ||
      !secretPattern.test(env.SMARTCAMPUS_GEMINI_REGION_SIGNING_KEY||'') ||
      env.SMARTCAMPUS_GEMINI_REGION_SIGNING_KEY==='0'.repeat(64) || req.method!=='POST' ||
      single(req,'host')!=='smartcampus.live' || single(req,'origin')!=='https://smartcampus.live' ||
      single(req,'content-type')!=='application/json' || single(req,'x-vercel-ip-country')!=='KZ') return null
  const ip=single(req,'x-vercel-forwarded-for'),real=single(req,'x-real-ip')
  if (!ip || ip!==real || !isIP(ip)) return null
  const auth=single(req,'authorization')
  if (!auth || auth.length>8192 || !bearer.test(auth)) return null
  const backend=hostPattern.exec(env.WORKSPACE_API_ORIGIN||'')
  if (!backend) return null
  const body=req.body
  if (typeof body!=='object' || !body || Array.isArray(body) || Object.keys(body).sort().join(',')!=='parent,thread' ||
      !uuid.test(body.thread||'') || !uuid.test(body.parent||'') ||
      body.thread==='00000000-0000-0000-0000-000000000000' ||
      body.parent==='00000000-0000-0000-0000-000000000000' ||
      !Number.isSafeInteger(now) || now<=0) return null
  const claims={version:1,country:'KZ',frontend:env.VERCEL_DEPLOYMENT_ID,frontend_sha:env.VERCEL_GIT_COMMIT_SHA,
    backend:backend[1],thread:body.thread,parent:body.parent,bearer_sha:hash(auth),iat:now,exp:now+90,nonce:randomUUID()}
  const payload=Buffer.from(canonical(claims),'ascii').toString('base64url')
  const sig=createHmac('sha256',Buffer.from(env.SMARTCAMPUS_GEMINI_REGION_SIGNING_KEY,'hex')).update(payload,'ascii').digest('base64url')
  return payload+'.'+sig
}

export default function handler(req,res) {
  res.setHeader('Cache-Control','private, no-store')
  res.setHeader('Vary','Authorization')
  try {
    const proof=regionProof(req,process.env)
    if (!proof) return res.status(404).json({available:false})
    return res.status(200).json({proof})
  } catch {
    return res.status(404).json({available:false})
  }
}

import { requireWorkspaceUuid, WorkspaceApiError } from '../auth/verifiedWorkspace.js'

export const axForgeCanaryPath='/_ops/phase2/axforge-canary'
const model='qwen3.8-27b-nvfp4'
const terminal=new Set(['accepted','invalid','uncertain','discarded'])
const gate=new Set(['send_pending','assistant_daily_limit','assistant_rate_limit','personal_window_refresh'])

export function createAxForgeCanarySource(call) {
  if (typeof call!=='function') throw new TypeError('A verified workspace transport is required')
  return {
    async review(options={}) {
      const {data}=await call('GET',axForgeCanaryPath,options)
      if (!data || data.status!=='reviewed' || Object.keys(data).length!==1) throw new WorkspaceApiError('protocol')
      return true
    },
    async run(operation,options={}) {
      const value=requireWorkspaceUuid(operation)
      if (value!==value.toLowerCase() || value==='00000000-0000-0000-0000-000000000000') throw new WorkspaceApiError('invalid-input')
      const {data}=await call('POST',axForgeCanaryPath,{signal:options.signal,idempotencyKey:value,
        body:{confirmation:'synthetic-only'}})
      if (data && gate.has(data.status) && Object.keys(data).length===1) return {status:data.status}
      if (!data || !terminal.has(data.status) || data.model!==model ||
        ![model,'qwen3.8-27b'].includes(data.wire_model) ||
        !Number.isInteger(data.latency_ms) || data.latency_ms<0 || data.latency_ms>30000 ||
        data.grounded_exact_quote!==(data.status==='accepted') ||
        (data.status==='uncertain' ? data.billed_input!==null || data.billed_output!==null :
          !Number.isInteger(data.billed_input) || data.billed_input<1 || data.billed_input>1200 ||
          !Number.isInteger(data.billed_output) || data.billed_output<1 || data.billed_output>128) ||
        Object.keys(data).length!==7) throw new WorkspaceApiError('protocol')
      return data
    },
  }
}

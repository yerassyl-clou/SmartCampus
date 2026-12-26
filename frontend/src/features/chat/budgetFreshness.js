// Presentation only: never manufacture a new daily balance from an expired
// status receipt. The server remains the authority for consent and admission.
const day=86400000
const maxReceiptAge=60000
const clockChangeTolerance=1000

function instant(value) {
  if (typeof value!=='string') return null
  const parts=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.exec(value)
  if (!parts) return null
  const [year,month,date,hour,minute,second]=parts.slice(1).map(Number)
  const leap=year%4===0&&(year%100!==0||year%400===0)
  if (!year||month<1||month>12||date<1||date>[31,leap?29:28,31,30,31,30,31,31,30,31,30,31][month-1]||
      hour>23||minute>59||second>59) return null
  const at=Date.parse(value)
  return Number.isFinite(at)?at:null
}

// A server receipt must be near the time it actually arrived, not ahead of
// the browser's clock. Capture the monotonic anchor only once on receipt.
export function captureBudgetReceipt(status,wall=Date.now(),mono=performance.now()) {
  const server=instant(status?.serverTime)
  if (server===null||!Number.isFinite(wall)||!Number.isFinite(mono)||server>wall||wall-server>maxReceiptAge) return null
  return {server,wall,mono}
}

export function budgetClock(receipt,wall=Date.now(),mono=performance.now()) {
  if (!receipt||!Number.isFinite(wall)||!Number.isFinite(mono)) return null
  const elapsed=mono-receipt.mono
  const projected=receipt.wall+elapsed
  if (elapsed<0||Math.abs(wall-projected)>clockChangeTolerance) return null
  return {now:Math.max(wall,projected),serverNow:receipt.server+elapsed}
}

function resetInstant(value,receipt) {
  const at=instant(value)
  return receipt&&at!==null&&at>receipt.server&&at-receipt.server<=day?at:null
}

export function budgetWindowCurrent(value,receipt) {
  const at=resetInstant(value,receipt),clock=budgetClock(receipt)
  return at!==null&&!!clock&&clock.now<at
}

// Keep the two distinct known boundaries across a failed status read, so
// one missed window does not cancel the other scheduled read. A retained
// boundary is only a refresh trigger; it never endorses an old balance.
export function budgetSchedule(status,receipt,previous) {
  if (!receipt) return previous??null
  const personal=resetInstant(status?.resetsAt,receipt)
  const reported=resetInstant(status?.budget?.resetsAt,receipt)
  const prior=previous?.provider
  const provider=reported??(status?.recipients?.some(r=>r.provider==='cloudflare')&&
    prior>receipt.server&&prior-receipt.server<=day?prior:null)
  return {receipt,personal,provider}
}

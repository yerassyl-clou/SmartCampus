export function statusFor(value,{pending,sending,error,readyCount}) {
  const {status,checking,localOnly,active,docs,selectedDoc}=value
  if (sending || value.write.pending) return 'wait'
  if (pending) return 'retry'
  if (checking) return 'checking'
  if (!status) return 'unknown'
  if (localOnly) return 'local'
  if (['globalLimit','providerDailyLimit','dailyLimit','personalBudgetLimit'].includes(error) || active && status.used>=status.limit) return 'quota'
  if (['quickLimit','busy','providerMinuteLimit'].includes(error)) return 'busy'
  if (!active) return 'ordinary'
  if (!status.available) return 'unknown'
  if (docs.loading) return 'file'
  if (docs.error) return 'fileError'
  if (value.staleInventory && !value.readySyllabuses?.length) return 'changed'
  if (!readyCount || docs.items && !docs.items.some(row=>row.status==='ready')) return 'needReady'
  if (selectedDoc?.status!=='ready') return 'choose'
  if (value.eligible && !value.eligible(selectedDoc)) return 'changed'
  if (!status.consent.current) return 'consent'
  if (status.budget?.state==='limited') return 'budgetLimited'
  return 'active'
}

// Fresh automatic choices require exactly one Ready item in the current
// course inventory. Pending operations are never silently rebound.
export function syllabusChoice(items,prefs,pendingSourceId,eligible=row=>row.status==='ready') {
  if (pendingSourceId) return pendingSourceId
  const ready=items?.filter(eligible)??[]
  if (ready.length===1) return ready[0].id
  return items?.some(row=>row.id===prefs.selected && row.version===prefs.selectedVersion && (row.status!=='ready' || eligible(row))) ? prefs.selected : ''
}

export function localChoice(ready,explicit,priorAI) {
  if (ready.length===1) return ready[0].id
  const candidate=explicit===undefined ? priorAI : explicit
  return ready.find(row=>row.id===candidate?.id && row.version===candidate?.version)?.id??''
}

// Only fresh, version-matched selections can become new Auto requests.
// The conversation's explicit choice wins across mode changes and reloads
// of the assistant list. A missing pin must not fall through to a default.
export function autoChoice(ready,active,selected,explicit) {
  const prior=explicit===undefined && active ? selected : explicit
  if (prior) return ready.find(row=>row.id===prior.id && row.version===prior.version)?.id??''
  if (ready.length===1) return ready[0].id
  if (prior===null && !active) return ''
  const syllabuses=ready.filter(row=>row.is_syllabus===true)
  return syllabuses.length===1 ? syllabuses[0].id : ''
}

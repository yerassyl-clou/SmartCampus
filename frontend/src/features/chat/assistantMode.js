/** Fresh authoritative disabled status is not a provider admission.
 * Never reclassify a pending key, nor a protected synthetic rehearsal. */
export function assistantMode({status,checking,preferred,primaryOffered,pendingSourceId,pendingOrdinary}) {
  const localOnly = !checking && status?.available===false && status?.qaOnly!==true
  const active = !pendingSourceId && !pendingOrdinary && localOnly ? false :
    (preferred ?? (pendingSourceId ? true : pendingOrdinary ? false : primaryOffered))
  return {active,localOnly}
}

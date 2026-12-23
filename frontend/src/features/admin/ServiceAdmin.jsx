import React, { useMemo } from 'react'
import { AdminReport } from './AdminReport.jsx'
import { createAdminSource } from './report.js'

export default function ServiceAdmin({ call, t, locale }) {
  const source = useMemo(() => createAdminSource(call), [call])
  return <AdminReport {...{source,t,locale}}/>
}

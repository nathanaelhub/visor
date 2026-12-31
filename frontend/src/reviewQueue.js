// The registrar's review queue (spec 10, US-10.2). Rejecting can be done in bulk; confirming is one row at a
// time, so a person looks at every match that will count toward a degree (CLAUDE.md rule 2).
export const BULK_MAX = 50

export function queueQuery(f, page) {
  const p = new URLSearchParams()
  for (const k of ['school_id', 'source', 'kind', 'min_confidence']) if (f[k]) p.set(k, f[k])
  if ((f.q || '').trim()) p.set('q', f.q.trim())
  p.set('sort', f.sort || 'confidence')
  p.set('page', String(page))
  return `/api/equivalencies/queue?${p}`
}

export const canDecide = (account) => !!account && (account.role === 'registrar' || account.role === 'admin')

export function toggle(sel, id) {
  const next = new Set(sel)
  if (next.has(id)) next.delete(id)
  else if (next.size < BULK_MAX) next.add(id)
  return next
}

export function togglePage(sel, ids) {
  if (ids.length && ids.every((id) => sel.has(id))) return new Set()
  return new Set(ids.slice(0, BULK_MAX))
}

export function countsAs(eq) {
  if (eq.kind === 'elective') return 'Elective credit'
  if (eq.kind === 'none') return 'Does not transfer'
  return eq.course?.code ?? '—'
}

export function progress(data) {
  if (!data) return ''
  const n = (x) => x.toLocaleString('en-US')
  return `${n(data.decided)} of ${n(data.decided + data.waiting)} reviewed`
}

// A course can already have a confirmed answer: then this proposal can only be rejected.
export function onFile(eq) {
  if (!eq.confirmed_as) return null
  const same = eq.confirmed_as === (eq.course?.code ?? eq.kind)
  return same
    ? `Already on file as ${eq.confirmed_as}, so this proposal is a duplicate. Reject it to clear it from the queue.`
    : `Already counts as ${eq.confirmed_as}. This one can only be rejected.`
}

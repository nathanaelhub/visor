import { useEffect, useState } from 'react'
import { api } from '../lib.js'
import { sourceLabel } from '../sourceLabel.js'
import { BULK_MAX, canDecide, countsAs, onFile, progress, queueQuery, toggle, togglePage } from '../reviewQueue.js'
import { Icon, Pill, Spinner } from '../ui.jsx'

// Registrar: work through the proposals, 50 to a page (spec 10, US-10.2). Confirm decides one row at a
// time; only rejecting can be done in bulk. Signed out, the page is a read-only demo.
const SOURCES = [['', 'Any source'], ['ai_proposed', 'Claude'], ['registrar', 'Registrar'], ['rules', 'Rules']]
const KINDS = [['', 'Any kind'], ['direct', 'Direct'], ['elective', 'Elective'], ['none', 'No credit']]
const CONF = [['', 'Any confidence'], ['0.9', '90% or more'], ['0.75', '75% or more'], ['0.5', '50% or more']]
const SORTS = [['confidence', 'Highest confidence'], ['code', 'Course code']]

function Select({ label, value, onChange, options }) {
  return (
    <label className="rq-filter">
      <span className="lbl">{label}</span>
      <select className="field" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
    </label>
  )
}

export default function Review({ account }) {
  const [schools, setSchools] = useState([])
  const [f, setF] = useState({ school_id: '', source: '', kind: '', min_confidence: '', q: '', sort: 'confidence' })
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [sel, setSel] = useState(new Set())
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [tick, setTick] = useState(0)
  const can = canDecide(account)

  useEffect(() => { api('/api/schools').then(setSchools).catch(() => {}) }, [])
  useEffect(() => { const t = setTimeout(() => { setF((x) => ({ ...x, q })); setPage(1) }, 300); return () => clearTimeout(t) }, [q])
  useEffect(() => {
    let live = true
    setError('')
    api(queueQuery(f, page)).then((d) => { if (live) { setData(d); setSel(new Set()) } })
      .catch((e) => { if (live) setError(e.message) })
    return () => { live = false }
  }, [f, page, tick])

  const set = (k) => (v) => { setF((x) => ({ ...x, [k]: v })); setPage(1) }
  const rows = data?.rows ?? []
  const ids = rows.map((r) => r.id)
  const allOn = ids.length > 0 && ids.every((id) => sel.has(id))

  async function decide(row, status) {
    setBusy(true); setMsg('')
    try {
      await api(`/api/equivalencies/${row.id}`, { method: 'PUT', body: { status } })
      const ext = row.external_course
      setMsg(`${status === 'confirmed' ? 'Confirmed' : 'Rejected'} ${ext.subject} ${ext.number} → ${countsAs(row)}.`)
      setTick((t) => t + 1)
    } catch (e) { setMsg(`Could not save: ${e.message}`) } finally { setBusy(false) }
  }

  async function rejectSelected() {
    setBusy(true); setMsg('')
    try {
      const r = await api('/api/equivalencies/bulk-reject', { method: 'POST', body: { ids: [...sel], note } })
      setMsg(`Rejected ${r.rows.length} proposal${r.rows.length === 1 ? '' : 's'}.`)
      setNote('')
      setTick((t) => t + 1)
    } catch (e) { setMsg(`Nothing was changed: ${e.message}`) } finally { setBusy(false) }
  }

  return (
    <div className="wrap">
      <div className="pagehead" style={{ justifyContent: 'space-between' }}>
        <div>
          <h1 className="h1">Review</h1>
          <p className="muted" style={{ margin: '6px 0 0' }}>
            Proposed equivalencies waiting for a person{data ? ` · ${progress(data)}` : ''}
          </p>
        </div>
        <label style={{ flex: '0 1 380px' }}>
          <span className="lbl">Search courses</span>
          <span className="keyfield" style={{ display: 'block' }}>
            <Icon name="search" style={{ position: 'absolute', left: 14, top: 15, color: 'var(--ink3)' }} />
            <input className="field" style={{ paddingLeft: 40 }} placeholder="Code or title, e.g. MATH 1910" value={q} onChange={(e) => setQ(e.target.value)} />
          </span>
        </label>
      </div>

      <div className="rq-filters">
        <Select label="School" value={f.school_id} onChange={set('school_id')}
          options={[['', 'All schools'], ...schools.map((s) => [String(s.id), s.name])]} />
        <Select label="Source" value={f.source} onChange={set('source')} options={SOURCES} />
        <Select label="Kind" value={f.kind} onChange={set('kind')} options={KINDS} />
        <Select label="Confidence" value={f.min_confidence} onChange={set('min_confidence')} options={CONF} />
        <Select label="Sort" value={f.sort} onChange={set('sort')} options={SORTS} />
      </div>

      {!can && (
        <div className="notice warn"><Icon name="lock" />
          <span>Demo: read-only. A signed-in registrar confirms or rejects proposals here; nothing counts toward a degree until a person confirms it.</span>
        </div>
      )}

      {can && (
        <div className="rq-bulk card">
          <label className="row" style={{ gap: 8 }}>
            <input type="checkbox" checked={allOn} disabled={!ids.length} onChange={() => setSel(togglePage(sel, ids))} />
            <span>{sel.size ? `${sel.size} selected` : 'Select page'}</span>
          </label>
          <input className="field" style={{ flex: '1 1 220px' }} placeholder="Note for rejected rows (optional)" value={note}
            onChange={(e) => setNote(e.target.value)} disabled={!sel.size} aria-label="Note for rejected rows" />
          <button type="button" className="btn2" disabled={!sel.size || busy} onClick={rejectSelected}>
            Reject selected
          </button>
          <span className="small muted">Up to {BULK_MAX} at once. Confirming is always one row at a time.</span>
        </div>
      )}

      {msg && <p className="small" role="status" style={{ margin: 0 }}>{msg}</p>}
      {error && <div className="notice err" role="alert"><Icon name="alert" />{error}</div>}
      {!data && !error && <p className="row muted"><Spinner /> Loading the queue…</p>}
      {data && !rows.length && <p className="muted">Nothing waiting with these filters.</p>}

      {rows.length > 0 && (
        <ul className="rq-list card" aria-label="Proposed equivalencies">
          {rows.map((r) => {
            const ext = r.external_course
            const why = sourceLabel(r)
            return (
              <li key={r.id} className={can ? 'rq-row pick' : 'rq-row'} aria-selected={sel.has(r.id) || undefined}>
                {can && (
                  <input type="checkbox" className="rq-check" checked={sel.has(r.id)} onChange={() => setSel(toggle(sel, r.id))}
                    disabled={!sel.has(r.id) && sel.size >= BULK_MAX} aria-label={`Select ${ext.subject} ${ext.number}`} />
                )}
                <div className="rq-from">
                  <span className="small muted">{ext.school}</span>
                  <div><strong className="mono">{ext.subject} {ext.number}</strong> {ext.title}{ext.credits ? <span className="muted"> · {ext.credits} hrs</span> : null}</div>
                  {ext.description && <p className="rq-desc small muted">{ext.description}</p>}
                </div>
                <div className="rq-to">
                  <span className="small muted">Counts as</span>
                  <div><strong className="mono">{countsAs(r)}</strong>{r.course?.title ? <span className="muted"> {r.course.title}</span> : null}</div>
                  <div className="row" style={{ gap: 8 }}>
                    <Pill status="proposed">{r.confidence != null ? `${Math.round(r.confidence * 100)}%` : 'Proposed'}</Pill>
                    <span className="small muted">{r.source === 'ai_proposed' ? 'Claude' : r.source}</span>
                  </div>
                  {why.reason && <p className="small" style={{ margin: 0 }}>{why.reason}</p>}
                  {r.confirmed_as && <p className="small" style={{ margin: 0 }}><Icon name="check" size={14} /> {onFile(r)}</p>}
                </div>
                <div className="rq-act">
                  {!r.confirmed_as && <button type="button" className="btn" disabled={!can || busy} onClick={() => decide(r, 'confirmed')}><Icon name="check" />Confirm</button>}
                  <button type="button" className="btn2" disabled={!can || busy} onClick={() => decide(r, 'rejected')}>Reject</button>
                </div>
              </li>
            )
          })}
        </ul>
      )}

      {data && data.pages > 1 && (
        <nav className="row" aria-label="Pages" style={{ justifyContent: 'space-between' }}>
          <button type="button" className="btn2" disabled={page <= 1} onClick={() => setPage(page - 1)}><Icon name="left" />Previous</button>
          <span className="small muted">Page {data.page} of {data.pages} · {data.total.toLocaleString('en-US')} rows</span>
          <button type="button" className="btn2" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Next<Icon name="right" /></button>
        </nav>
      )}
    </div>
  )
}

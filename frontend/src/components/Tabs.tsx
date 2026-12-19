import type { ReactNode } from 'react'
import { DOC_TYPES, fmtDate, shortDoc, yearOf, type History, type Row, type Source } from '../api'
import { SourceChip } from './AlertList'

interface Props { history: History; onSource: (s: Source) => void }

function Sources({ sources, onSource, max = 3 }: { sources: Source[]; onSource: (s: Source) => void; max?: number }) {
  const seen = new Set<string>()
  const uniq = sources.filter((s) => { const k = `${s.doc_id}:${s.page}`; if (seen.has(k)) return false; seen.add(k); return true })
  return (
    <div className="chips">
      {uniq.slice(0, max).map((s, i) => <SourceChip key={i} s={s} onClick={onSource} />)}
      {uniq.length > max && <span className="more">+{uniq.length - max}</span>}
    </div>
  )
}

function Table({ rows, cols, onSource }: { rows: Row[]; cols: [string, (r: Row) => ReactNode][]; onSource: (s: Source) => void }) {
  if (!rows.length) return <p className="muted">None recorded.</p>
  return (
    <table className="tbl">
      <thead><tr>{cols.map(([h]) => <th key={h}>{h}</th>)}<th>Sources</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.key}>{cols.map(([h, f]) => <td key={h}>{f(r)}</td>)}<td><Sources sources={r.sources} onSource={onSource} /></td></tr>
      ))}</tbody>
    </table>
  )
}

export function ListsTab({ history, onSource }: Props) {
  const t = history.timeline
  const name = (r: Row) => <b>{r.display}{r.sensitive && <span className="tag restricted-tag">restricted</span>}</b>
  const span = (r: Row) => `${fmtDate(r.first_seen)}${r.last_seen && r.last_seen !== r.first_seen ? ' → ' + fmtDate(r.last_seen) : ''}`
  const other = [...(t.family_history ?? []).map((r) => ({ ...r, who: r.key.split('|')[0].replace('family:', '') })),
    ...(t.ruled_out_or_indications ?? []).map((r) => ({ ...r, who: 'to rule out (not a diagnosis)' }))]
  return (
    <div className="lists">
      <h3>Conditions</h3>
      <Table rows={t.conditions ?? []} onSource={onSource} cols={[['Condition', name], ['Recorded', span], ['Where', (r) => r.hospitals.length + ' hospital' + (r.hospitals.length > 1 ? 's' : '')]]} />
      <h3>Medicines</h3>
      <Table rows={t.medications ?? []} onSource={onSource} cols={[['Medicine', name],
        ['Class', (r) => <span className="muted">{(r.drug_classes ?? []).slice(0, 2).join(', ').replaceAll('_', ' ')}</span>],
        ['Recorded', span], ['Status', (r) => (r.statuses ?? []).map((s) => <span key={s} className={`tag ${s}`}>{s}</span>)]]} />
      <h3>Allergies</h3>
      <Table rows={t.allergies ?? []} onSource={onSource} cols={[['Allergy', name],
        ['Record', (r) => r.polarity === 'negative' ? <span className="tag">documented as none</span> : <span className="tag allergy">allergy</span>],
        ['Where', (r) => r.hospitals.join(', ').replaceAll(' Synthetic', '')]]} />
      {(t.procedures ?? []).length > 0 && <>
        <h3>Procedures</h3>
        <Table rows={t.procedures ?? []} onSource={onSource} cols={[['Procedure', name], ['Date', (r) => fmtDate(r.first_seen)]]} />
      </>}
      {other.length > 0 && <>
        <h3>Not the patient’s conditions</h3>
        <p className="muted small">Family history and “rule out” requests are kept apart so they never appear as the patient’s diagnoses.</p>
        <Table rows={other} onSource={onSource} cols={[['Recorded', (r) => <b>{r.display}</b>], ['Who / why', (r) => (r as Row & { who: string }).who]]} />
      </>}
      {history.unmapped.length > 0 && <>
        <h3>Needs coding review</h3>
        <p className="muted small">Terms the system could not match to its vocabulary. Shown as written, not guessed.</p>
        <div className="chips">{history.unmapped.map((s, i) => <button key={i} className="chip" onClick={() => onSource(s)}>“{s.wording}” · {shortDoc(s.doc_id)}</button>)}</div>
      </>}
    </div>
  )
}

function Spark({ points }: { points: { x: number; y: number }[] }) {
  if (points.length < 2) return null
  const xs = points.map((p) => p.x), ys = points.map((p) => p.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const W = 160, H = 36
  const sx = (x: number) => (x1 === x0 ? W / 2 : ((x - x0) / (x1 - x0)) * (W - 8) + 4)
  const sy = (y: number) => (y1 === y0 ? H / 2 : H - 4 - ((y - y0) / (y1 - y0)) * (H - 8))
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join(' ')
  return (
    <svg className="spark" viewBox={`0 0 ${W} ${H}`} width={W} height={H} aria-hidden>
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.6" />
      {points.map((p, i) => <circle key={i} cx={sx(p.x)} cy={sy(p.y)} r="2.4" fill="currentColor" />)}
    </svg>
  )
}

export function LabsTab({ history, onSource }: Props) {
  const labs = history.timeline.labs ?? []
  if (!labs.length) return <p className="muted">No test results in this view.</p>
  return (
    <div className="labs">
      {labs.map((r) => {
        const series = (r.series ?? []).filter((s) => s.value)
        const pts = series.map((s) => ({ x: yearOf(s.date), y: parseFloat(s.value ?? '') }))
          .filter((p): p is { x: number; y: number } => p.x !== null && !Number.isNaN(p.y))
        const unit = series.find((s) => s.unit)?.unit ?? ''
        return (
          <div className="lab" key={r.key}>
            <div className="lab-head"><b>{r.display}</b><span className="muted">{unit}</span></div>
            <Spark points={pts} />
            <div className="lab-values">
              {series.map((s, i) => {
                const src = r.sources.find((x) => x.doc_id === s.doc_id)
                return (
                  <button key={i} className={`val${s.flag && s.flag !== 'N' ? ' flagged' : ''}`} onClick={() => src && onSource(src)}
                    title={src ? `“${src.quote}”` : ''}>
                    <b>{s.value}{s.flag && s.flag !== 'N' ? ` ${s.flag}` : ''}</b><span>{fmtDate(s.date)}</span>
                  </button>
                )
              })}
            </div>
          </div>
        )
      })}
    </div>
  )
}

export function DocumentsTab({ history, onOpen }: { history: History; onOpen: (docId: string) => void }) {
  const docs = [...history.documents].sort((a, b) => (a.document_date ?? '9999').localeCompare(b.document_date ?? '9999'))
  return (
    <table className="tbl docs">
      <thead><tr><th>Doc</th><th>Date</th><th>Type</th><th>Hospital / centre</th><th>Facts</th><th /></tr></thead>
      <tbody>{docs.map((d) => (
        <tr key={d.doc_id} className="clickable" onClick={() => onOpen(d.doc_id)}>
          <td><b>{shortDoc(d.doc_id)}</b></td>
          <td>{d.document_date ? fmtDate(d.document_date) : <span className="tag warn">undated</span>}</td>
          <td>{DOC_TYPES[d.doc_type] ?? d.doc_type}</td>
          <td>{d.hospital}</td>
          <td>{d.facts}</td>
          <td>{d.low_quality && <span className="tag warn">low-quality scan</span>}{d.sensitivity && <span className="tag restricted-tag">restricted</span>}</td>
        </tr>
      ))}</tbody>
    </table>
  )
}

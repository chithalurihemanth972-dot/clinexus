import { useState } from 'react'
import { fmtDate, shortDoc, type Alert, type Source } from '../api'

const KIND: Record<string, string> = {
  allergy_drug_conflict: 'Allergy', allergy_status_conflict: 'Allergy', drug_interaction: 'Interaction',
  discontinued_then_listed: 'Medicine history', repeated_test: 'Repeated test', imaging_size_increase: 'Imaging',
  missing_prior_study: 'Imaging', imaging_label_mismatch: 'Imaging', identity_mismatch: 'Identity',
  identity_name_variant: 'Identity', identity_unverified: 'Identity', undated_document: 'Missing date',
  partial_date: 'Partial date', unclear_entry: 'Unclear entry', low_quality_document: 'Scan quality',
  embedded_instruction: 'Suspicious text',
}
const LABEL = { critical: 'Critical', high: 'High', medium: 'Review', info: 'Note' }

export function SourceChip({ s, onClick }: { s: Source; onClick: (s: Source) => void }) {
  return (
    <button className="chip" onClick={() => onClick(s)} title={s.quote ? `“${s.quote}”` : 'Open document'}>
      <b>{shortDoc(s.doc_id)}</b> p{s.page} · {s.hospital.replace(' Synthetic', '')} · {fmtDate(s.date)}
    </button>
  )
}

export function AlertList({ alerts, onSource }: { alerts: Alert[]; onSource: (s: Source) => void }) {
  const [showNotes, setShowNotes] = useState(false)
  const main = alerts.filter((a) => a.severity !== 'info')
  const notes = alerts.filter((a) => a.severity === 'info')
  return (
    <section className="alerts">
      <h2>Needs attention <span className="count">{main.length}</span></h2>
      {main.length === 0 && <p className="muted">Nothing flagged in this view.</p>}
      <div className="alert-grid">
        {main.map((a, i) => (
          <article key={i} className={`alert ${a.severity}`}>
            <header>
              <span className={`sev ${a.severity}`}>{LABEL[a.severity]}</span>
              <span className="kind">{KIND[a.type] ?? a.type}</span>
            </header>
            <h3>{a.title}</h3>
            <p>{a.detail}</p>
            <div className="chips">{a.sources.slice(0, 4).map((s, j) => <SourceChip key={j} s={s} onClick={onSource} />)}
              {a.sources.length > 4 && <span className="more">+{a.sources.length - 4} more</span>}</div>
          </article>
        ))}
      </div>
      {notes.length > 0 && (
        <div className="notes">
          <button className="link" onClick={() => setShowNotes(!showNotes)}>
            {showNotes ? 'Hide' : 'Show'} {notes.length} record-quality note{notes.length > 1 ? 's' : ''}
          </button>
          {showNotes && (
            <ul>{notes.map((a, i) => (
              <li key={i}>{a.title} {a.sources.map((s, j) => <SourceChip key={j} s={s} onClick={onSource} />)}</li>
            ))}</ul>
          )}
        </div>
      )}
    </section>
  )
}

import { useEffect, useState } from 'react'
import { api, type Draft, type Role, type Source } from '../api'
import { SourceChip } from './AlertList'

const KIND: Record<string, string> = {
  doctor_notification: 'Notify the treating doctor', records_request: 'Request an earlier record',
  clarification_request: 'Ask a hospital to confirm a document', team_note: 'Note for the care team',
}

export function Messages({ code, role, onSource }: { code: string; role: Role; onSource: (s: Source) => void }) {
  const [drafts, setDrafts] = useState<Draft[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState<string | null>(null)
  useEffect(() => {
    setDrafts(null); setError(null)
    api.outbox(code, role).then((o) => setDrafts(o.drafts)).catch((e: Error) => setError(e.message))
  }, [code, role])

  if (error) return <p className="warn-text">{error}</p>
  if (!drafts) return <p className="muted">Preparing drafts…</p>
  if (!drafts.length) return <p className="muted">Nothing in this record needs a message.</p>
  const copy = async (d: Draft) => {
    await navigator.clipboard.writeText(`To: ${d.recipient}\nSubject: ${d.subject}\n\n${d.body}`)
    setCopied(d.id); setTimeout(() => setCopied(null), 1500)
  }
  return (
    <div className="messages">
      <p className="banner restricted"><span>These are drafts written from the alerts. <b>Nothing is sent</b>: sending is switched off in this prototype. A real deployment would send through the hospital’s approved channels, after a person reviews each draft.</span></p>
      <ul>
        {drafts.map((d) => (
          <li key={d.id} className="draft">
            <header>
              <span className={`sev ${d.severity}`}>{d.severity === 'medium' ? 'Review' : d.severity}</span>
              <b>{KIND[d.kind] ?? d.kind}</b>
              <span className="tag">Draft, not sent</span>
              {d.contains_identifiers && <span className="tag warn">Contains patient identifiers</span>}
            </header>
            <dl>
              <dt>To</dt><dd>{d.recipient}</dd>
              <dt>Subject</dt><dd>{d.subject}</dd>
              <dt>Short text</dt><dd className="sms">{d.short} <span className="muted small">(no clinical details, safe for SMS)</span></dd>
              <dt>Full message</dt><dd><pre>{d.body}</pre></dd>
              <dt>Channels</dt><dd>{d.channels.join(', ')}</dd>
            </dl>
            <div className="chips">
              {d.sources.slice(0, 4).map((s, i) => <SourceChip key={i} s={s} onClick={onSource} />)}
              <button className="btn ghost small" onClick={() => void copy(d)}>{copied === d.id ? 'Copied' : 'Copy message'}</button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

import { useState } from 'react'
import { api, type Role, type Source } from '../api'
import { SourceChip } from './AlertList'

interface Answer {
  answer: { text: string; sources: Source[] }[]; message: string | null; advice_declined: boolean; notice: string | null
  model: string | null
}

const SUGGESTED: Record<Role, string[]> = {
  doctor: ['Has he ever had a reaction to penicillin?', 'What happened with the lung nodule over the years?', 'Which blood thinners is he on?', 'Does he have any mental health or HIV record?'],
  nurse: ['What medicines is the patient on, and any allergies?', 'When was the last blood test?', 'Which hospitals has he visited?'],
  patient: ['When was my stent done and where?', 'What medicines have I been given?', 'Do I have any allergies on record?'],
  reception: ['Which hospitals has this patient visited?', 'When was the last visit?', 'Does the patient have HIV or a mental health record?'],
  billing: ['Which hospitals has this patient visited?', 'When was the last visit?'],
}

export function Ask({ code, role, onSource }: { code: string; role: Role; onSource: (s: Source) => void }) {
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<{ q: string; a?: Answer; error?: string } | null>(null)

  const submit = async (text: string) => {
    if (text.trim().length < 3 || busy) return
    setBusy(true); setQ(text)
    try {
      setRes({ q: text, a: await api.ask(code, text, role) })
    } catch (e) {
      setRes({ q: text, error: (e as Error).message })
    } finally { setBusy(false) }
  }

  return (
    <section className="ask">
      <div className="ask-head">
        <h2>Ask the record</h2>
        <span className="provenance" title="Answers use only this patient's verified facts that this role may see. Each sentence is checked against its cited sources.">
          ✓ answers only from {role === 'patient' ? 'your' : 'this patient’s'} records, with sources
        </span>
      </div>
      <form className="ask-form" onSubmit={(e) => { e.preventDefault(); void submit(q) }}>
        <input value={q} maxLength={400} onChange={(e) => setQ(e.target.value)} disabled={busy}
          placeholder={role === 'patient' ? 'Ask about your own records…' : 'Ask anything about this patient’s history…'} aria-label="Question" />
        <button className="btn ask-btn" disabled={busy || q.trim().length < 3}>{busy ? 'Reading records…' : 'Ask'}</button>
      </form>
      <div className="suggest">
        {SUGGESTED[role].map((s) => <button key={s} onClick={() => void submit(s)} disabled={busy}>{s}</button>)}
      </div>
      {res && (
        <div className="ask-answer">
          <p className="ask-q">{res.q}</p>
          {res.error && <p className="warn-text">{res.error}</p>}
          {res.a?.notice && <div className="banner restricted">{res.a.notice}</div>}
          {res.a && res.a.answer.length === 0 && !res.error && <p className="muted">{res.a.message}</p>}
          {res.a?.answer.map((s, i) => (
            <div className="ask-line" key={i}>
              <p>{s.text}</p>
              <div className="chips">{s.sources.slice(0, 4).map((x, j) => <SourceChip key={j} s={x} onClick={onSource} />)}</div>
            </div>
          ))}
          {res.a && res.a.answer.length > 0 && (
            <p className="muted small">Shows what the records say; it is not medical advice. Click a source to read the original.</p>
          )}
        </div>
      )}
    </section>
  )
}

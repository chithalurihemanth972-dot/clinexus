import type { ReactNode } from 'react'
import { fmtDate, type Source } from '../api'

interface Sentence { text: string; cites: string[]; sources: Source[] }
interface Trend {
  display: string; first: string; first_date: string; latest: string; latest_date: string; unit: string | null
  flag: string | null; change: 'up' | 'down' | 'stable' | null; count: number; sources: Source[]
}
interface Item { display: string; sources: Source[]; since?: string | null; date?: string | null; last_seen?: string | null; finding?: string }
export interface SummaryData {
  narrative: Sentence[]; narrative_source: 'llm' | 'template'; model: string | null
  snapshot: {
    long_term: Item[]; events: Item[]; episodes: Item[]; medicines_recent: Item[]; medicines_earlier: Item[]
    allergies: Item[]; allergy_records_disagree: boolean; trends: Trend[]; imaging: Item[]
  }
}

const year = (d?: string | null) => (d ? d.slice(0, 4) : 'undated')

function Cite({ sources, onSource }: { sources: Source[]; onSource: (s: Source) => void }) {
  const first = sources.slice(0, 3)
  return (
    <span className="cites">
      {first.map((s, i) => (
        <button key={i} className="cite" onClick={() => onSource(s)} title={`${s.hospital} · ${fmtDate(s.date)}\n“${s.quote}”`}>
          {s.doc_id.split('-').pop()}
        </button>
      ))}
    </span>
  )
}

function Card({ title, children, empty }: { title: string; children: ReactNode; empty?: boolean }) {
  return (
    <div className="snap-card">
      <h4>{title}</h4>
      {empty ? <p className="muted small">None recorded.</p> : children}
    </div>
  )
}

export function Summary({ data, onSource }: { data: SummaryData; onSource: (s: Source) => void }) {
  const s = data.snapshot
  const arrow = { up: '↑', down: '↓', stable: '→' } as const
  return (
    <section className="summary">
      <div className="summary-head">
        <h2>Five-minute summary</h2>
        <span className="provenance" title={data.narrative_source === 'llm'
          ? 'Written by an AI model from the verified facts only. We check that each cited fact exists, that every number appears in those facts, and that there is no advice wording. We do not check that the meaning is right, so use the sources.'
          : 'Built from the verified facts by fixed rules.'}>
          {data.narrative_source === 'llm' ? 'AI-written. Citations and numbers checked; read the sources' : '✓ Built from verified facts'}
        </span>
      </div>
      <p className="narrative">
        {data.narrative.map((x, i) => <span key={i}>{x.text} <Cite sources={x.sources} onSource={onSource} /> </span>)}
      </p>

      <div className="snap-grid">
        <Card title="Long-term conditions" empty={!s.long_term.length}>
          <ul>{s.long_term.map((c) => (
            <li key={c.display}><button className="linkish" onClick={() => onSource(c.sources[0])}>{c.display}</button>
              <span className="muted"> since {year(c.since)}</span></li>
          ))}</ul>
        </Card>
        <Card title="Key events" empty={!s.events.length && !s.episodes.length}>
          <ul>
            {s.events.map((e) => (
              <li key={e.display}><button className="linkish" onClick={() => onSource(e.sources[0])}>{e.display}</button>
                <span className="muted"> · {fmtDate(e.date)}</span></li>
            ))}
            {s.episodes.map((e) => (
              <li key={e.display} className="muted"><button className="linkish dim" onClick={() => onSource(e.sources[0])}>{e.display}</button> · {fmtDate(e.date)} (episode)</li>
            ))}
          </ul>
        </Card>
        <Card title="Medicines in the last year of records" empty={!s.medicines_recent.length}>
          <ul>{s.medicines_recent.map((m) => (
            <li key={m.display}><button className="linkish" onClick={() => onSource(m.sources[m.sources.length - 1])}>{m.display}</button>
              <span className="muted"> · last {fmtDate(m.last_seen)}</span></li>
          ))}</ul>
          {s.medicines_earlier.length > 0 && (
            <p className="muted small">Not mentioned since: {s.medicines_earlier.map((m, i) => (
              <span key={m.display}>{i ? ', ' : ''}<button className="linkish dim" onClick={() => onSource(m.sources[m.sources.length - 1])}>{m.display}</button> ({year(m.last_seen)})</span>
            ))}</p>
          )}
        </Card>
        <Card title="Allergies" empty={!s.allergies.length}>
          <ul>{s.allergies.map((a) => (
            <li key={a.display}><button className="linkish allergy" onClick={() => onSource(a.sources[0])}>{a.display}</button></li>
          ))}</ul>
          {s.allergy_records_disagree && <p className="warn-text small">⚠ Another record says “no known drug allergies”.</p>}
        </Card>
        <Card title="Test trends" empty={!s.trends.length}>
          <ul>{s.trends.slice(0, 5).map((t) => (
            <li key={t.display}>
              <button className="linkish" onClick={() => onSource(t.sources[t.sources.length - 1])}>{t.display}</button>{' '}
              <span className="muted">{t.count > 1 ? `${t.first} → ` : ''}</span>
              <b className={t.flag && t.flag !== 'N' ? 'warn-text' : ''}>{t.latest}{t.flag && t.flag !== 'N' ? ` ${t.flag}` : ''}</b>
              {t.change && <span className={`trend ${t.change}`}> {arrow[t.change]}</span>}
              <span className="muted small"> {t.unit} · {year(t.latest_date)}</span>
            </li>
          ))}</ul>
        </Card>
        <Card title="Latest imaging" empty={!s.imaging.length}>
          <ul>{s.imaging.map((im) => (
            <li key={im.display + im.date}><button className="linkish" onClick={() => onSource(im.sources[0])}>{im.display}</button>
              <span className="muted"> · {fmtDate(im.date)}</span><br /><span className="small">{im.finding}</span></li>
          ))}</ul>
        </Card>
      </div>
    </section>
  )
}

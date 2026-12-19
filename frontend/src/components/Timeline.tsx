import { fmtDate, yearOf, type History, type Row, type Source } from '../api'

const LANES: { key: string; label: string }[] = [
  { key: 'conditions', label: 'Conditions' },
  { key: 'medications', label: 'Medicines' },
  { key: 'allergies', label: 'Allergies' },
  { key: 'procedures', label: 'Procedures' },
  { key: 'imaging', label: 'Imaging' },
  { key: 'labs', label: 'Key tests' },
]

interface Props { history: History; onSource: (s: Source) => void }

export function Timeline({ history, onSource }: Props) {
  const all = LANES.flatMap((l) => history.timeline[l.key] ?? [])
  const years = all.flatMap((r) => r.sources.map((s) => yearOf(s.date))).filter((y): y is number => y !== null)
  if (!years.length) return <p className="muted">No dated entries.</p>
  const start = Math.floor(Math.min(...years)), end = Math.floor(Math.max(...years)) + 1
  const span = end - start
  const pos = (y: number) => `${((y - start) / span) * 100}%`
  const ticks = Array.from({ length: span + 1 }, (_, i) => start + i)
  const step = span > 16 ? 4 : span > 8 ? 2 : 1

  const bar = (r: Row, kind: string) => {
    const pts = r.sources.map((s) => ({ s, y: yearOf(s.date) }))
    const ys = pts.map((p) => p.y).filter((y): y is number => y !== null)
    const undated = pts.filter((p) => p.y === null)
    const negative = kind === 'allergies' && r.polarity === 'negative'
    return (
      <div className="tl-row" key={r.key}>
        <div className="tl-name" title={r.display}>
          {r.display}
          {r.sensitive && <span className="lock" title="Restricted record">●</span>}
        </div>
        <div className="tl-track">
          {ticks.map((t) => <span key={t} className="grid" style={{ left: pos(t) }} />)}
          {ys.length > 1 && (
            <span className={`span ${kind}`} style={{ left: pos(Math.min(...ys)), width: `${((Math.max(...ys) - Math.min(...ys)) / span) * 100}%` }} />
          )}
          {pts.filter((p) => p.y !== null).map((p, i) => (
            <button key={i} className={`pt ${kind}${negative ? ' negative' : ''}`} style={{ left: pos(p.y as number) }}
              title={`${fmtDate(p.s.date)} · ${p.s.hospital}\n“${p.s.quote}”`} onClick={() => onSource(p.s)} aria-label={`${r.display}, ${fmtDate(p.s.date)}`} />
          ))}
        </div>
        <div className="tl-undated">
          {undated.map((p, i) => (
            <button key={i} className={`pt static ${kind}`} title={`Undated · ${p.s.hospital}\n“${p.s.quote}”`} onClick={() => onSource(p.s)} aria-label={`${r.display}, undated`} />
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="timeline">
      <div className="tl-row axis">
        <div className="tl-name" />
        <div className="tl-track">
          {ticks.filter((t) => (t - start) % step === 0).map((t) => <span key={t} className="tick" style={{ left: pos(t) }}>{t}</span>)}
        </div>
        <div className="tl-undated tick-label">undated</div>
      </div>
      {LANES.map((l) => {
        const rows = history.timeline[l.key] ?? []
        if (!rows.length) return null
        return (
          <div className="lane" key={l.key}>
            <div className="lane-title">{l.label} <span className="count">{rows.length}</span></div>
            {rows.map((r) => bar(r, l.key))}
          </div>
        )
      })}
      <p className="muted small">Each dot is one statement in one document. Click a dot to see the original page and the exact words.</p>
    </div>
  )
}

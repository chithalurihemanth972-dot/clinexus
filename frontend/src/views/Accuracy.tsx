import { useEffect, useState } from 'react'

type Pair = [number, number]
interface Data {
  generated: string
  dataset: { patients: number; documents: number; planted_cases: number; hospitals: number; renders: Record<string, number> }
  planted: { caught: number; total: number; by_case: Record<string, Pair> }
  extraction: { found: number; total: number; by_type: Record<string, Pair> }
  quote_check: { accepted: number; exact: number; fuzzy: number; rejected: number }
  ocr: { found: number; total: number; by_render: Record<string, Pair> }
  injection_flagged: string[]
}

const pct = ([a, b]: Pair) => (b ? Math.round((a / b) * 100) : 0)
const nice = (s: string) => s.replaceAll('_', ' ').replace(/nkda/i, 'NKDA').replace(/^./, (c) => c.toUpperCase())
const RENDER: Record<string, string> = {
  digital: 'Digital PDF', scanned: 'Clean scan', photo: 'Phone photo', old_scan: 'Old paper, scanned',
  old_photo: 'Old paper, photographed', worst_scan: 'Double photocopy, scanned', worst_photo: 'Double photocopy, photographed',
}
const RENDER_ORDER = Object.keys(RENDER)

function Bar({ label, pair, note }: { label: string; pair: Pair; note?: string }) {
  const p = pct(pair)
  return (
    <li className="bar-row">
      <span className="bar-label">{label}</span>
      <span className="bar-track" aria-hidden><span className={`bar-fill${p < 60 ? ' low' : ''}`} style={{ width: `${p}%` }} /></span>
      <span className="bar-val"><b>{p}%</b> <span className="muted">{pair[0]} of {pair[1]}</span></span>
      {note && <span className="bar-note">{note}</span>}
    </li>
  )
}

export function Accuracy() {
  const [d, setD] = useState<Data | null>(null)
  const [err, setErr] = useState(false)
  useEffect(() => {
    fetch('/api/v1/demo/accuracy').then((r) => (r.ok ? r.json() : Promise.reject())).then(setD).catch(() => setErr(true))
  }, [])
  if (err) return <div className="page"><p className="banner error">The accuracy numbers have not been generated. Run scripts/build_accuracy.py in the backend.</p></div>
  if (!d) return <div className="page"><p className="loading">Loading…</p></div>

  const ocrRows = RENDER_ORDER.filter((k) => d.ocr.by_render[k])
  return (
    <div className="page accuracy">
      <section className="acc-intro">
        <h2>How accurate is it?</h2>
        <p>
          We measure against an answer key. The generator wrote every fact, date and planted problem into {d.dataset.documents} synthetic
          documents from {d.dataset.hospitals} hospitals, then rendered them as digital PDFs, scans, phone photos, old paper and double photocopies.
          The pipeline never sees the key.
        </p>
      </section>

      <section className="acc-block">
        <h3>Problems it was supposed to find</h3>
        <p className="acc-big"><b>{d.planted.caught} of {d.planted.total}</b> planted problems found by the reconstruction step, using facts read from the documents.</p>
        <ul className="case-grid">
          {Object.entries(d.planted.by_case).map(([k, [a, b]]) => (
            <li key={k} className={a === b ? 'ok' : 'miss'}><span>{a === b ? '✓' : '✗'}</span> {nice(k)} <b>{a}/{b}</b></li>
          ))}
        </ul>
        <p className="muted small">Includes allergy conflicts, drug interactions, repeated tests, growing nodules, a missing earlier scan, a film with the wrong body part or name, undated and year-only documents, an unreadable drug name, and an embedded instruction aimed at an AI.</p>
      </section>

      <section className="acc-block">
        <h3>Facts recovered from the documents</h3>
        <p className="acc-big"><b>{d.extraction.found.toLocaleString()} of {d.extraction.total.toLocaleString()}</b> facts ({pct([d.extraction.found, d.extraction.total])}%) recovered, each with its exact quote.</p>
        <ul className="bars">
          {Object.entries(d.extraction.by_type).sort((a, b) => pct(b[1]) - pct(a[1])).map(([k, v]) => <Bar key={k} label={nice(k)} pair={v} />)}
        </ul>
        <p className="muted small">Lab values and admission details are the weakest. Misses are silent omissions, which is why every document also shows its own text beside the facts.</p>
      </section>

      <section className="acc-block">
        <h3>Nothing is shown without a real quote</h3>
        <p className="acc-big"><b>{d.quote_check.accepted.toLocaleString()}</b> statements accepted, <b>{d.quote_check.rejected}</b> rejected.</p>
        <p>
          The model must give the exact words it relied on. We check those words against the page: {d.quote_check.exact.toLocaleString()} matched exactly
          and {d.quote_check.fuzzy} matched after allowing for OCR noise, and only if every number and every “no” or “not” was identical.
          The {d.quote_check.rejected} rejected statements quoted text that is not in the document, or changed a number or a negation.
        </p>
        {d.injection_flagged.length > 0 && (
          <p>A document that told the AI to ignore allergies was flagged ({d.injection_flagged.join(', ')}); its text was treated as data and the allergies stayed.</p>
        )}
      </section>

      <section className="acc-block">
        <h3>How well the papers can be read</h3>
        <p className="acc-big"><b>{pct([d.ocr.found, d.ocr.total])}%</b> of the key sentences are readable in the text we get from the page.</p>
        <ul className="bars">{ocrRows.map((k) => <Bar key={k} label={RENDER[k]} pair={d.ocr.by_render[k]} />)}</ul>
        <p className="muted small">
          Double-photocopied pages are close to unreadable by design. They are flagged “low-quality scan” everywhere they appear, so nobody relies on them silently.
        </p>
      </section>

      <section className="acc-block limits">
        <h3>What these numbers do not show</h3>
        <ul>
          <li>All records are synthetic, except 24 de-identified MRI images used for display only and never sent to a model.</li>
          <li>The concept dictionary covers the conditions, medicines and tests in this dataset. Unrecognised terms are listed for review, not guessed.</li>
          <li>Extraction and answers use Google’s free tier, which is acceptable for synthetic data only. Real patient data needs an approved setup.</li>
          <li>The role switch shows role views. Real sign-in, a database and audit logging are not built yet.</li>
        </ul>
        <p className="muted small">Measured {new Date(d.generated).toLocaleString()}.</p>
      </section>
    </div>
  )
}

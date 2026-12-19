import { useEffect, useState } from 'react'
import type { Role } from '../api'

interface Accuracy {
  planted: { caught: number; total: number }
  extraction: { found: number; total: number }
  quote_check: { accepted: number; rejected: number }
  dataset: { documents: number; hospitals: number }
}

const ROLES: { id: Role; name: string; sees: string }[] = [
  { id: 'doctor', name: 'Doctor', sees: 'The full history, safety alerts, and the original page behind every line.' },
  { id: 'nurse', name: 'Nurse', sees: 'Medicines, allergies and recent tests, with the same sources.' },
  { id: 'patient', name: 'Patient', sees: 'Your own record in plain language. Ask questions; you get records, not advice.' },
  { id: 'reception', name: 'Reception', sees: 'Visits and documents. HIV and mental-health records are removed before anything is shown.' },
  { id: 'billing', name: 'Billing', sees: 'Hospitals, dates and document types. Sensitive records stay hidden.' },
]

/* The hero: the real hero patient's records. Dots appear in date order, then the penicillin conflict lands. */
const X0 = 118, X1 = 536, Y0 = 2017, Y1 = 2026
const x = (y: number) => X0 + ((y - Y0) / (Y1 - Y0)) * (X1 - X0)
const ROWS = [
  { label: 'Allergy', y: 62, dots: [{ t: 2018.1, k: 'a', note: 'Penicillin V' }] },
  { label: 'Medicines', y: 118, dots: [{ t: 2022.12, k: 'm', note: '' }, { t: 2022.54, k: 'm', note: '' }, { t: 2024.68, k: 'x', note: 'Amoxicillin' }] },
  { label: 'Chest CT', y: 174, dots: [{ t: 2017.96, k: 'i', note: '8 mm' }, { t: 2020.32, k: 'i', note: '10 mm' }, { t: 2024.0, k: 'i', note: '14 mm' }] },
  { label: 'Heart', y: 230, dots: [{ t: 2022.12, k: 'h', note: 'Stent' }] },
]

function LiveTimeline() {
  let i = 0
  return (
    <figure className="live" aria-label="Example: records from three hospitals, with a penicillin allergy conflict highlighted">
      <svg viewBox="0 0 560 330" role="img" aria-hidden="true">
        {Array.from({ length: 9 }, (_, k) => 2017 + k).map((yr) => (
          <g key={yr}>
            <line x1={x(yr)} x2={x(yr)} y1="24" y2="252" className="lt-grid" />
            <text x={x(yr)} y="270" className="lt-year">{yr}</text>
          </g>
        ))}
        {ROWS.map((r) => (
          <g key={r.label}>
            <text x="0" y={r.y + 4} className="lt-label">{r.label}</text>
            <line x1={X0 - 10} x2={X1} y1={r.y} y2={r.y} className="lt-row" />
            {r.dots.map((d) => {
              const n = i++
              return (
                <g key={d.t} className="lt-dot" style={{ animationDelay: `${0.25 + n * 0.22}s` }}>
                  <circle cx={x(d.t)} cy={r.y} r="7" className={`k-${d.k}`} />
                  {d.note && <text x={x(d.t)} y={d.k === 'x' ? r.y + 24 : r.y - 14} className="lt-note">{d.note}</text>}
                </g>
              )
            })}
          </g>
        ))}
        <path d={`M ${x(2018.1)} 69 C ${x(2018.1)} 150, ${x(2024.68)} 40, ${x(2024.68)} 111`} className="lt-arc" pathLength={1} />
        <g className="lt-alert">
          <rect x="0" y="288" width="560" height="38" rx="6" />
          <text x="14" y="311">Records show amoxicillin prescribed despite a documented penicillin allergy</text>
        </g>
      </svg>
      <figcaption>Venkatesh Varma, seven hospitals. Synthetic records, rebuilt by CLINEXUS.</figcaption>
    </figure>
  )
}

export function Landing({ onEnter }: { onEnter: (r: Role) => void }) {
  const [acc, setAcc] = useState<Accuracy | null>(null)
  useEffect(() => {
    fetch('/api/v1/demo/accuracy').then((r) => (r.ok ? r.json() : null)).then(setAcc).catch(() => setAcc(null))
  }, [])
  const open = (hash: string) => { window.location.hash = hash }

  return (
    <div className="landing">
      <header className="l-nav">
        <div className="l-brand">
          <svg viewBox="0 0 32 32" aria-hidden><path d="M7 16h5l2.5-6 3.5 12 2.5-6H26" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          CLINEXUS
        </div>
        <nav>
          <button className="l-link" onClick={() => open('#/accuracy')}>Accuracy</button>
          <button className="btn solid" onClick={() => onEnter('doctor')}>Open the demo workspace</button>
        </nav>
      </header>

      <section className="l-hero">
        <div className="l-copy">
          <h1>Ten years of records.<br />Five minutes to read.</h1>
          <p className="l-lead">
            Patients arrive with prescriptions, lab slips, scans and discharge papers from many hospitals.
            CLINEXUS reads them and builds one timeline of conditions, medicines, allergies, procedures and key tests.
            Every line links to the page and date it came from.
          </p>
          <p className="l-lead">
            It points out medicine interactions, repeated tests, and records that disagree. The decision stays with the doctor.
          </p>
          <div className="l-cta">
            <button className="btn solid big" onClick={() => onEnter('doctor')}>Open the demo workspace</button>
            <button className="btn ghost big" onClick={() => open('#/accuracy')}>See how accurate it is</button>
          </div>
        </div>
        <LiveTimeline />
      </section>

      {acc && (
        <section className="l-proof" aria-label="Measured results">
          <p className="l-proof-title">Measured on our own test set: {acc.dataset.documents} synthetic documents from {acc.dataset.hospitals} hospitals, including old, skewed and photographed papers</p>
          <dl>
            <div><dt>{acc.planted.caught} of {acc.planted.total}</dt><dd>problems we planted were found: allergy conflicts, interactions, repeated tests, missing dates, misfiled scans</dd></div>
            <div><dt>{acc.extraction.found.toLocaleString()} of {acc.extraction.total.toLocaleString()}</dt><dd>facts recovered from the documents</dd></div>
            <div><dt>{acc.quote_check.rejected}</dt><dd>statements rejected because the document does not contain them</dd></div>
          </dl>
        </section>
      )}

      <section className="l-roles">
        <h2>Open it as someone who would use it</h2>
        <p className="l-sub">Each role sees a different view of the same record. Restricted records are removed before they are displayed, summarised or sent to the answering model.</p>
        <ul>
          {ROLES.map((r) => (
            <li key={r.id}>
              <div><h3>{r.name}</h3><p>{r.sees}</p></div>
              <button className="btn ghost" onClick={() => onEnter(r.id)} aria-label={`Open as ${r.name}`}>Open as {r.name}</button>
            </li>
          ))}
        </ul>
      </section>

      <footer className="l-foot">
        <p>This is a prototype on synthetic data. The role choice shows what each role would see; it is not a sign-in.</p>
        <p>CLINEXUS gives decision support only. It does not diagnose, prescribe or decide.</p>
      </footer>
    </div>
  )
}

import { useEffect, useMemo, useState } from 'react'
import { api, fmtDate, type History, type PatientSummary, type Role, type Source } from '../api'
import { AlertList } from '../components/AlertList'
import { Ask } from '../components/Ask'
import { Evidence, type EvidenceTarget } from '../components/Evidence'
import { Summary, type SummaryData } from '../components/Summary'
import { DocumentsTab, LabsTab, ListsTab } from '../components/Tabs'
import { Timeline } from '../components/Timeline'
import { Messages } from '../components/Messages'
import { RestrictedBanner } from '../components/Unlock'
import { AddFiles } from '../components/AddFiles'
import { ROLE_PAGES, type Tab } from '../roles'

function age(birth: string, on: string | null): number {
  const b = new Date(birth), o = on && on.length >= 10 ? new Date(on) : new Date()
  let a = o.getFullYear() - b.getFullYear()
  if (o.getMonth() < b.getMonth() || (o.getMonth() === b.getMonth() && o.getDate() < b.getDate())) a--
  return a
}

interface Props { role: Role; code: string; setCode: (c: string) => void }

export function Workspace({ role, code, setCode }: Props) {
  const mine = role === 'patient'
  const [patients, setPatients] = useState<PatientSummary[]>([])
  const [history, setHistory] = useState<History | null>(null)
  const [error, setError] = useState<string | null>(null)
  const layout = ROLE_PAGES[role]
  const [tab, setTab] = useState<Tab>(layout.tabs[0])
  const [adding, setAdding] = useState(false)
  const [evidence, setEvidence] = useState<EvidenceTarget | null>(null)
  const [query, setQuery] = useState('')
  const [refresh, setRefresh] = useState(0)
  const tabs = layout.tabs

  useEffect(() => {
    api.patients(role).then(setPatients).catch((e: Error) => setError(e.message))
  }, [role])

  useEffect(() => {
    let live = true
    setHistory(null); setEvidence(null); setError(null)
    api.history(code, role).then((h) => live && setHistory(h)).catch((e: Error) => live && setError(e.message))
    return () => { live = false }
  }, [code, role, refresh])

  const open = (s: Source) => setEvidence({ docId: s.doc_id, page: s.page, quote: s.quote })
  const shown = useMemo(() => patients.filter((p) => `${p.name} ${p.patient_code}`.toLowerCase().includes(query.toLowerCase())), [patients, query])

  const docs = history?.documents ?? []
  const dated = docs.map((d) => d.document_date).filter((d): d is string => !!d).sort()
  const hospitals = new Set(docs.map((d) => d.hospital)).size
  const urgent = history?.alerts.filter((a) => a.severity === 'critical' || a.severity === 'high').length ?? 0

  return (
    <div className={`workspace${mine ? ' solo' : ''}`}>
      {!mine && (
        <aside className="sidebar">
          <input className="search" placeholder="Search patients" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search patients" />
          <ul className="patients">
            {shown.map((p) => (
              <li key={p.patient_code}>
                <button className={p.patient_code === code ? 'on' : ''} onClick={() => setCode(p.patient_code)}>
                  <span className="pname">{p.name}</span>
                  <span className="pmeta">{p.patient_code}, {p.documents} documents, {p.first_year}–{p.last_year}</span>
                  {layout.alerts && <span className="pbadges">
                    {p.alerts.critical > 0 && <span className="dot critical" title="Critical">{p.alerts.critical}</span>}
                    {p.alerts.high > 0 && <span className="dot high" title="High">{p.alerts.high}</span>}
                    {p.alerts.medium > 0 && <span className="dot medium" title="Review">{p.alerts.medium}</span>}
                  </span>}
                </button>
              </li>
            ))}
          </ul>
          <p className="disclaimer">Synthetic demo data. The role switch demonstrates role views; it is not sign-in.</p>
        </aside>
      )}

      <main className="main">
        {error && <div className="banner error">{error}</div>}
        {!history ? <div className="loading">Loading history…</div> : (
          <>
            <section className="patient-head">
              <div>
                {mine && <p className="greeting">Your health record</p>}
                <h1>{history.patient.name}</h1>
                <p className="sub">
                  {history.patient.gender === 'M' ? 'Male' : history.patient.gender === 'F' ? 'Female' : history.patient.gender}
                  , {age(history.patient.birth_date, dated.at(-1) ?? null)} at the last record. Born {fmtDate(history.patient.birth_date)}. {history.patient.patient_code}
                </p>
                {mine && (
                  <label className="demo-as">Demo as patient
                    <select value={code} onChange={(e) => setCode(e.target.value)}>
                      {patients.map((p) => <option key={p.patient_code} value={p.patient_code}>{p.name}</option>)}
                    </select>
                  </label>
                )}
              </div>
              <div className="head-side">
                <dl className="stats">
                  <div><dt>Documents</dt><dd>{docs.length}</dd></div>
                  <div><dt>Hospitals</dt><dd>{hospitals}</dd></div>
                  <div><dt>Records from</dt><dd>{dated[0]?.slice(0, 4) ?? '–'} to {dated.at(-1)?.slice(0, 4) ?? '–'}</dd></div>
                  {!mine && layout.alerts && <div className={urgent ? 'urgent' : ''}><dt>Need attention</dt><dd>{urgent}</dd></div>}
                </dl>
                <div className="head-actions">
                <button className="btn ghost add" onClick={() => setAdding(true)}>
                  <svg viewBox="0 0 20 20" aria-hidden><path d="M10 4v12M4 10h12" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
                  {mine ? 'Add my documents' : 'Add documents'}
                </button>
                <a className="btn solid" href={api.reportUrl(code, role)}>
                  <svg viewBox="0 0 20 20" aria-hidden><path d="M10 3v9m0 0-3.5-3.5M10 12l3.5-3.5M4 15h12" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
                  {mine ? 'Download my report' : 'Download report (PDF)'}
                </a>
                </div>
              </div>
            </section>

            <RestrictedBanner history={history} role={role} code={code} onChange={() => setRefresh((n) => n + 1)} />

            {layout.ask && mine && <Ask code={code} role={role} onSource={open} />}
            {layout.summary && history.summary && <Summary data={history.summary as SummaryData} onSource={open} />}
            {layout.ask && !mine && <Ask code={code} role={role} onSource={open} />}
            {mine
              ? <p className="banner restricted">Your care team reviews safety checks such as medicine interactions. Please talk to your doctor about any question on your record.</p>
              : layout.alerts && <AlertList alerts={history.alerts} onSource={open} />}

            <nav className="tabs" role="tablist">
              {tabs.map((t) => (
                <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t}</button>
              ))}
            </nav>
            <section className="panel">
              {tab === 'Timeline' && <Timeline history={history} onSource={open} />}
              {tab === 'Conditions & medicines' && <ListsTab history={history} onSource={open} />}
              {tab === 'Test results' && <LabsTab history={history} onSource={open} />}
              {tab === 'Messages' && <Messages code={code} role={role} onSource={open} />}
              {tab === 'Documents' && <DocumentsTab history={history} onOpen={(d) => setEvidence({ docId: d, page: 1, quote: '' })} />}
            </section>
            <p className="footnote">Decision support only. CLINEXUS organises what the records say, with sources. It does not diagnose or decide.</p>
          </>
        )}
      </main>

      {adding && history && (
        <AddFiles code={code} role={role} patientName={history.patient.name} mine={mine}
          onClose={() => setAdding(false)} onAdded={() => setRefresh((n) => n + 1)} />
      )}
      {evidence && history && (
        <Evidence code={code} role={role} target={evidence} onClose={() => setEvidence(null)} onPage={(page) => setEvidence({ ...evidence, page })} />
      )}
    </div>
  )
}

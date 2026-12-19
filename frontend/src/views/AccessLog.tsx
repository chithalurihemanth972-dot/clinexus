import { useEffect, useState } from 'react'

interface Entry { ts: string; role: string; action: string; patient: string | null; document: string | null; outcome: string; reason: string | null; note: string | null }
interface Log { entries: Entry[]; chain_ok: boolean; total: number }

const ACTION: Record<string, string> = {
  open_record: 'Opened record', open_document: 'Tried to open a document', open_restricted_document: 'Opened a restricted document',
  unlock_restricted: 'Unlocked restricted records', lock_restricted: 'Locked again', ask_question: 'Asked a question',
  download_report: 'Downloaded report', view_message_drafts: 'Viewed message drafts',
}

export function AccessLog() {
  const [log, setLog] = useState<Log | null>(null)
  const [tick, setTick] = useState(0)
  useEffect(() => { fetch('/api/v1/demo/audit').then((r) => r.json()).then(setLog) }, [tick])
  if (!log) return <div className="page"><p className="loading">Loading…</p></div>
  return (
    <div className="page">
      <section className="acc-intro">
        <h2>Who looked at what</h2>
        <p>Every record opened, every restricted record unlocked (with the reason), and every refused attempt. In a real deployment only a privacy officer would see this page; it is open here so the demo can show it.</p>
        <p className={`chain ${log.chain_ok ? 'ok' : 'bad'}`}>
          {log.chain_ok ? '✓ Log chain intact' : '✗ Log chain broken: an earlier entry was changed'}
          <span className="muted"> · {log.total} entries. Each entry carries the hash of the one before it, so editing an earlier line is detected. Deleting the end of the file is not.</span>
        </p>
        <button className="btn ghost small" onClick={() => setTick(tick + 1)}>Refresh</button>
      </section>
      {log.entries.length === 0 ? <p className="muted">Nothing logged yet. Open a record to start.</p> : (
        <table className="tbl log">
          <thead><tr><th>Time</th><th>Role (chosen on screen)</th><th>Action</th><th>Patient</th><th>Result</th><th>Reason</th></tr></thead>
          <tbody>{log.entries.map((e, i) => (
            <tr key={i} className={e.outcome === 'denied' ? 'denied' : e.action.includes('restricted') ? 'restricted-row' : ''}>
              <td>{new Date(e.ts).toLocaleTimeString()}</td><td>{e.role}</td>
              <td>{ACTION[e.action] ?? e.action}{e.document ? ` (${e.document.split('-').pop()})` : ''}</td>
              <td>{e.patient ?? ''}</td>
              <td>{e.outcome === 'denied' ? <span className="tag discontinued">Refused</span> : e.outcome === 'restricted_included' ? <span className="tag restricted-tag">With restricted records</span> : e.outcome === 'ok' ? '' : e.outcome}</td>
              <td>{e.reason}{e.note ? `: ${e.note}` : ''}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  )
}

import { useEffect, useState } from 'react'
import { api, type History, type Role } from '../api'

const REASONS = [
  { id: 'emergency', label: 'Emergency care' },
  { id: 'treating', label: 'Treating this patient now' },
  { id: 'medication_safety', label: 'Medication safety check' },
] as const
const KIND: Record<string, string> = { mental_health: 'mental health', hiv: 'HIV' }

interface Props { history: History; role: Role; code: string; onChange: () => void }

export function RestrictedBanner({ history, role, code, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState<(typeof REASONS)[number]['id']>('treating')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const { lock, hidden_documents: hidden } = history

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  if (!lock.unlocked && hidden === 0) return null

  const submit = async () => {
    setBusy(true); setErr(null)
    try { await api.unlock(code, role, reason, note); setOpen(false); setNote(''); onChange() }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  if (lock.unlocked) {
    return (
      <div className="banner unlocked">
        <svg viewBox="0 0 20 20" aria-hidden><path d="M6 9V7a4 4 0 0 1 7.5-2M5 9h10v8H5z" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
        <span>Restricted records are unlocked for 15 minutes and every use is logged. Demo note: the role is chosen on screen, not verified.</span>
        <button className="link" onClick={async () => { await api.lock(code, role); onChange() }}>Lock again</button>
      </div>
    )
  }

  const kinds = history.hidden_classes?.map((k) => KIND[k] ?? k).join(' and ')
  return (
    <>
      <div className="banner restricted">
        <svg viewBox="0 0 20 20" aria-hidden><path d="M6 9V7a4 4 0 1 1 8 0v2M5 9h10v8H5z" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
        <span>
          {hidden} restricted record{hidden > 1 ? 's are' : ' is'} locked{kinds ? ` (${kinds})` : ''}.
          {lock.can_unlock
            ? ' Alerts, summaries and answers do not include it until you unlock it, so some safety checks may be missing. Unlocking asks for a reason and is logged.'
            : ' Nothing from it is shown, summarised or sent to the answering model in this view.'}
        </span>
        {lock.can_unlock && <button className="btn solid small" onClick={() => setOpen(true)}>Unlock with a reason</button>}
      </div>
      {open && (
        <div className="overlay" onClick={() => setOpen(false)}>
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="unlock-title" onClick={(e) => e.stopPropagation()}>
            <h2 id="unlock-title">Unlock restricted records</h2>
            <p className="muted">This patient has {kinds} records. Opening them is recorded in the access log with your reason. The unlock ends after 15 minutes.</p>
            <fieldset>
              <legend>Reason for access</legend>
              {REASONS.map((r) => (
                <label key={r.id} className="radio"><input type="radio" name="reason" checked={reason === r.id} onChange={() => setReason(r.id)} /> {r.label}</label>
              ))}
            </fieldset>
            <label className="field">Note (optional, kept in the log)
              <input value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="e.g. new chest pain on arrival" />
            </label>
            {err && <p className="warn-text">{err}</p>}
            <div className="dialog-actions">
              <button className="btn ghost" onClick={() => setOpen(false)}>Cancel</button>
              <button className="btn solid" disabled={busy} onClick={() => void submit()}>{busy ? 'Unlocking…' : 'Unlock for 15 minutes'}</button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

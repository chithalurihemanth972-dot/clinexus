export type Role = 'doctor' | 'nurse' | 'patient' | 'reception' | 'billing'
export type Severity = 'critical' | 'high' | 'medium' | 'info'

export interface Source {
  doc_id: string; page: number; date: string | null; document_date: string | null
  hospital: string; quote: string; wording: string; verification: string
}
export interface Alert { type: string; severity: Severity; title: string; detail: string; sources: Source[] }
export interface Row {
  key: string; display: string; first_seen: string | null; last_seen: string | null; hospitals: string[]
  sources: Source[]; sensitive?: string; drug_classes?: string[]; statuses?: string[]; polarity?: string
  date?: string | null; findings?: string[]
  series?: { date: string | null; value: string | null; unit: string | null; flag: string | null; doc_id: string }[]
}
export interface DocRow {
  doc_id: string; hospital: string; doc_type: string; document_date: string | null
  sensitivity: string | null; low_quality: boolean; facts: number
}
export interface PatientInfo { patient_code: string; name: string; birth_date: string; gender: string }
export interface History {
  patient: PatientInfo; documents: DocRow[]; timeline: Record<string, Row[]>; alerts: Alert[]
  unmapped: Source[]; role: Role; hidden_documents: number; summary?: unknown
  lock: { can_unlock: boolean; unlocked: boolean }; hidden_classes: string[]
}
export interface PatientSummary extends PatientInfo {
  documents: number; hospitals: number; first_year: string | null; last_year: string | null
  alerts: Record<Severity, number>
}
export interface Fact {
  fact_type: string; text: string; quote: string; page: number; polarity: string; certainty: string
  status: string | null; value: string | null; unit: string | null; event_date: string | null; verification: string
}
export interface DocumentDetail extends Omit<DocRow, 'facts'> {
  render: string; pages: number; header: Record<string, string | null>; injection_suspected: boolean
  model: string | null; page_text: { page: number; method: string; text: string; confidence: number | null }[]
  facts: Fact[]; rejected_facts: number
}

export interface Draft {
  id: string; kind: string; severity: string; recipient: string; subject: string; short: string; body: string
  channels: string[]; contains_identifiers: boolean; sources: Source[]; status: string; sent: boolean
}

export type UploadStatus = 'queued' | 'reading' | 'extracting' | 'ready' | 'failed'
export interface UploadItem { doc_id: string; status: UploadStatus; error: string | null; pages: number | null; created: string }

const BASE = '/api/v1/demo'

async function get<T>(path: string, role: Role): Promise<T> {
  const r = await fetch(`${BASE}${path}?role=${role}`)
  if (!r.ok) throw new Error(r.status === 404 ? 'Not available in this role view' : `Request failed (${r.status})`)
  return r.json() as Promise<T>
}

export const api = {
  patients: (role: Role) => get<PatientSummary[]>('/patients', role),
  history: (code: string, role: Role) => get<History>(`/patients/${code}`, role),
  document: (code: string, docId: string, role: Role) => get<DocumentDetail>(`/patients/${code}/documents/${docId}`, role),
  pageUrl: (code: string, docId: string, page: number, role: Role) =>
    `${BASE}/patients/${code}/documents/${docId}/pages/${page}?role=${role}`,
  ask: async (code: string, question: string, role: Role) => {
    const r = await fetch(`${BASE}/patients/${code}/ask?role=${role}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }),
    })
    if (!r.ok) {
      const m = (await r.json().catch(() => null)) as { error?: { message?: string } } | null
      throw new Error(m?.error?.message ?? `Could not answer (${r.status})`)
    }
    return r.json()
  },
  unlock: async (code: string, role: Role, reason: string, note: string) => {
    const r = await fetch(`${BASE}/patients/${code}/unlock?role=${role}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reason, note }),
    })
    if (!r.ok) throw new Error('This role cannot unlock restricted records.')
  },
  lock: (code: string, role: Role) => fetch(`${BASE}/patients/${code}/lock?role=${role}`, { method: 'POST' }),
  outbox: (code: string, role: Role) => get<{ drafts: Draft[] }>(`/patients/${code}/outbox`, role),
  uploads: (code: string, role: Role) => get<UploadItem[]>(`/patients/${code}/uploads`, role),
  addFile: async (code: string, role: Role, file: File): Promise<string> => {
    const q = new URLSearchParams({ filename: file.name, synthetic_ack: 'true', role })
    const r = await fetch(`${BASE}/patients/${code}/uploads?${q}`, { method: 'POST', body: file })
    if (!r.ok) throw new Error(((await r.json().catch(() => null)) as { detail?: string } | null)?.detail ?? `Upload failed (${r.status})`)
    return ((await r.json()) as { doc_id: string }).doc_id
  },
  retryFile: (code: string, docId: string) => fetch(`${BASE}/patients/${code}/uploads/${docId}/retry`, { method: 'POST' }),
  reportUrl: (code: string, role: Role) => `${BASE}/patients/${code}/report.pdf?role=${role}`,
  locate: async (code: string, docId: string, page: number, quote: string, role: Role): Promise<number[][]> => {
    const r = await fetch(`${BASE}/patients/${code}/documents/${docId}/pages/${page}/locate?role=${role}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ quote }),
    })
    return r.ok ? ((await r.json()) as { boxes: number[][] }).boxes : []
  },
}

export const DOC_TYPES: Record<string, string> = {
  consultation_note: 'Consultation', follow_up_note: 'Follow-up', prescription: 'Prescription', lab_report: 'Lab report',
  discharge_summary: 'Discharge summary', radiology_report: 'Radiology report', imaging_film: 'Imaging film',
}

export function yearOf(d: string | null | undefined): number | null {
  if (!d) return null
  const [y, m = '1', day = '1'] = d.split('-')
  return Number(y) + (Number(m) - 1) / 12 + (Number(day) - 1) / 365
}

export function fmtDate(d: string | null | undefined): string {
  if (!d) return 'undated'
  const [y, m, day] = d.split('-')
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  if (!m) return y
  return `${day ? Number(day) + ' ' : ''}${months[Number(m) - 1]} ${y}`
}

export function shortDoc(docId: string): string {
  return docId.split('-').pop() ?? docId
}

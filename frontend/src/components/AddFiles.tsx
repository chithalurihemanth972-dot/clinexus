import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Role, type UploadStatus } from '../api'

type State = 'waiting' | 'sending' | UploadStatus
interface Item { id: number; name: string; file: File; docId?: string; state: State; error?: string }

const OK = /\.(pdf|jpe?g|png)$/i
const LABEL: Record<State, string> = {
  waiting: 'Ready to add', sending: 'Sending', queued: 'In line', reading: 'Reading the pages',
  extracting: 'Finding facts', ready: 'Added to the record', failed: 'Not added',
}
let counter = 0

async function filesFrom(dt: DataTransfer): Promise<File[]> {
  const out: File[] = []
  const walk = async (entry: FileSystemEntry): Promise<void> => {
    if (entry.isFile) {
      out.push(await new Promise<File>((res, rej) => (entry as FileSystemFileEntry).file(res, rej)))
    } else if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader()
      for (;;) {
        const batch = await new Promise<FileSystemEntry[]>((res, rej) => reader.readEntries(res, rej))
        if (!batch.length) break
        for (const e of batch) await walk(e)
      }
    }
  }
  const entries = [...dt.items].map((i) => i.webkitGetAsEntry?.()).filter((e): e is FileSystemEntry => !!e)
  if (entries.length) for (const e of entries) await walk(e)
  else out.push(...dt.files)
  return out
}

interface Props { code: string; role: Role; patientName: string; mine: boolean; onClose: () => void; onAdded: () => void }

export function AddFiles({ code, role, patientName, mine, onClose, onAdded }: Props) {
  const [items, setItems] = useState<Item[]>([])
  const [skipped, setSkipped] = useState(0)
  const [ack, setAck] = useState(false)
  const [over, setOver] = useState(false)
  const [started, setStarted] = useState(false)
  const filesRef = useRef<HTMLInputElement>(null)
  const folderRef = useRef<HTMLInputElement>(null)
  const reported = useRef(0)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const add = useCallback((files: File[]) => {
    const good = files.filter((f) => OK.test(f.name))
    setSkipped((n) => n + files.length - good.length)
    setItems((cur) => [...cur, ...good.map((file) => ({ id: ++counter, name: file.webkitRelativePath || file.name, file, state: 'waiting' as State }))])
  }, [])

  const patch = (id: number, p: Partial<Item>) => setItems((cur) => cur.map((i) => (i.id === id ? { ...i, ...p } : i)))

  const start = async () => {
    setStarted(true)
    const queue = items.filter((i) => i.state === 'waiting')
    const worker = async () => {
      for (let it = queue.shift(); it; it = queue.shift()) {
        patch(it.id, { state: 'sending' })
        try { patch(it.id, { state: 'queued', docId: await api.addFile(code, role, it.file) }) }
        catch (e) { patch(it.id, { state: 'failed', error: (e as Error).message }) }
      }
    }
    await Promise.all([worker(), worker()])
  }

  // Follow the background reading of every document that was sent.
  const pending = items.some((i) => i.docId && i.state !== 'ready' && i.state !== 'failed')
  useEffect(() => {
    if (!pending) return
    const t = setInterval(() => {
      api.uploads(code, role).then((list) => {
        setItems((cur) => cur.map((i) => {
          const u = i.docId ? list.find((x) => x.doc_id === i.docId) : undefined
          return u ? { ...i, state: u.status, error: u.error ?? undefined } : i
        }))
      }).catch(() => undefined)
    }, 2000)
    return () => clearInterval(t)
  }, [pending, code, role])

  const ready = items.filter((i) => i.state === 'ready').length
  useEffect(() => {
    if (ready > reported.current && !pending) { reported.current = ready; onAdded() }
  }, [ready, pending, onAdded])

  const waiting = items.filter((i) => i.state === 'waiting').length
  const retry = async (i: Item) => {
    if (!i.docId) return patch(i.id, { state: 'waiting', error: undefined })
    await api.retryFile(code, i.docId)
    patch(i.id, { state: 'queued', error: undefined })
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="dialog wide" role="dialog" aria-modal="true" aria-labelledby="add-title" onClick={(e) => e.stopPropagation()}>
        <header className="dlg-head">
          <div>
            <h2 id="add-title">Add documents</h2>
            <p className="muted">{mine ? 'To your record' : `To the record of ${patientName}`}. PDF, JPG or PNG, up to 15 MB each.</p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close">×</button>
        </header>

        <div className={`drop${over ? ' over' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); void filesFrom(e.dataTransfer).then(add) }}>
          <svg viewBox="0 0 48 48" aria-hidden><path d="M24 33V12m0 0-8 8m8-8 8 8M8 34v5a3 3 0 0 0 3 3h26a3 3 0 0 0 3-3v-5" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          <p><b>Drop files or a whole folder here</b></p>
          <div className="drop-actions">
            <button className="btn solid" onClick={() => filesRef.current?.click()}>Add files</button>
            <button className="btn ghost" onClick={() => folderRef.current?.click()}>Add folder</button>
          </div>
          <input ref={filesRef} type="file" hidden multiple accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = '' }} />
          <input ref={folderRef} type="file" hidden multiple {...{ webkitdirectory: '' }} onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = '' }} />
        </div>
        {skipped > 0 && <p className="muted small">{skipped} file{skipped > 1 ? 's were' : ' was'} skipped because only PDF, JPG and PNG can be added.</p>}

        {items.length > 0 && (
          <ul className="up-list">
            {items.map((i) => (
              <li key={i.id} className={`up ${i.state}`}>
                <span className="up-name" title={i.name}>{i.name}</span>
                <span className="up-state">
                  {(i.state === 'sending' || i.state === 'queued' || i.state === 'reading' || i.state === 'extracting') && <i className="spin" aria-hidden />}
                  {LABEL[i.state]}
                </span>
                {i.state === 'failed' && <span className="up-err">{i.error}</span>}
                {i.state === 'failed' && <button className="link" onClick={() => void retry(i)}>Try again</button>}
                {i.state === 'waiting' && !started && <button className="link" onClick={() => setItems((c) => c.filter((x) => x.id !== i.id))}>Remove</button>}
              </li>
            ))}
          </ul>
        )}

        <label className="ack">
          <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
          <span>These files are <b>synthetic or de-identified</b>. This prototype sends the text it reads to an AI model, so never add a real patient’s record.</span>
        </label>
        <div className="dialog-actions">
          <button className="btn ghost" onClick={onClose}>{ready ? 'Done' : 'Cancel'}</button>
          <button className="btn solid" disabled={!ack || waiting === 0} onClick={() => void start()}>
            {waiting ? `Add ${waiting} file${waiting > 1 ? 's' : ''} to the record` : 'Add to the record'}
          </button>
        </div>
      </div>
    </div>
  )
}

import { useEffect, useMemo, useState } from 'react'
import { api, DOC_TYPES, fmtDate, shortDoc, type DocumentDetail, type Role } from '../api'

export interface EvidenceTarget { docId: string; page: number; quote: string }

interface Props { code: string; role: Role; target: EvidenceTarget; onClose: () => void; onPage: (p: number) => void }

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, ' ')

/** Split text into [before, match, after] around the quote (whitespace/case-insensitive); null if not found. */
function findQuote(text: string, quote: string): [number, number] | null {
  if (!quote) return null
  const map: number[] = []
  let flat = ''
  for (let i = 0; i < text.length; i++) {
    const ch = /\s/.test(text[i]) ? ' ' : text[i].toLowerCase()
    if (ch === ' ' && flat.endsWith(' ')) continue
    flat += ch
    map.push(i)
  }
  const q = norm(quote).trim()
  for (const probe of [q, q.slice(0, 40), q.slice(-30)]) {
    if (probe.length < 4) continue
    const at = flat.indexOf(probe)
    if (at >= 0) return [map[at], map[Math.min(at + probe.length - 1, map.length - 1)] + 1]
  }
  return null
}

export function Evidence({ code, role, target, onClose, onPage }: Props) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [boxes, setBoxes] = useState<number[][]>([])

  useEffect(() => {
    let live = true
    setDoc(null); setError(null)
    api.document(code, target.docId, role).then((d) => live && setDoc(d)).catch((e: Error) => live && setError(e.message))
    return () => { live = false }
  }, [code, target.docId, role])

  useEffect(() => {
    let live = true
    setBoxes([])
    if (target.quote) api.locate(code, target.docId, target.page, target.quote, role).then((b) => live && setBoxes(b))
    return () => { live = false }
  }, [code, target.docId, target.page, target.quote, role])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const pageText = doc?.page_text.find((p) => p.page === target.page)
  const hit = useMemo(() => (pageText ? findQuote(pageText.text, target.quote) : null), [pageText, target.quote])
  const facts = doc?.facts.filter((f) => f.page === target.page) ?? []

  return (
    <aside className="evidence" aria-label="Source document">
      <header>
        <div>
          <span className="eyebrow">Source document {shortDoc(target.docId)}</span>
          <h2>{doc ? `${DOC_TYPES[doc.doc_type] ?? doc.doc_type} · ${fmtDate(doc.document_date)}` : '…'}</h2>
          {doc && <p className="sub">{doc.hospital}</p>}
        </div>
        <button className="close" onClick={onClose} aria-label="Close">×</button>
      </header>
      {error && <div className="banner restricted">{error}</div>}
      {doc && (
        <div className="evidence-body">
          <div className="flags">
            {!doc.document_date && <span className="tag warn">no date on document</span>}
            {doc.low_quality && <span className="tag warn">low-quality scan</span>}
            {doc.sensitivity && <span className="tag restricted-tag">restricted: {doc.sensitivity.replace('_', ' ')}</span>}
            {doc.injection_suspected && <span className="tag warn">contains text addressed to AI (ignored)</span>}
            <span className="tag">{doc.render.replace('_', ' ')}</span>
          </div>

          {target.quote && (
            <blockquote className={hit ? '' : 'unlocated'}>
              “{target.quote}”
              <small>{hit ? 'Highlighted below in the text read from this page.' : 'Exact words cited from this page.'}</small>
            </blockquote>
          )}

          {doc.pages > 1 && (
            <div className="pager">
              {Array.from({ length: doc.pages }, (_, i) => i + 1).map((p) => (
                <button key={p} className={p === target.page ? 'on' : ''} onClick={() => onPage(p)}>Page {p}</button>
              ))}
            </div>
          )}

          <div className="page-img">
            <img src={api.pageUrl(code, target.docId, target.page, role)} alt={`Page ${target.page} of ${target.docId}`} />
            {boxes.map((b, i) => (
              <span key={i} className="hl-box" style={{ left: `${b[0] * 100}%`, top: `${b[1] * 100}%`, width: `${(b[2] - b[0]) * 100}%`, height: `${(b[3] - b[1]) * 100}%` }} />
            ))}
          </div>

          {pageText && (
            <details open={!!hit}>
              <summary>Text read from this page ({pageText.method === 'ocr' ? `OCR, confidence ${Math.round((pageText.confidence ?? 0) * 100)}%` : 'digital text'})</summary>
              <pre className="ocr">
                {hit ? <>{pageText.text.slice(0, hit[0])}<mark>{pageText.text.slice(hit[0], hit[1])}</mark>{pageText.text.slice(hit[1])}</> : pageText.text}
              </pre>
            </details>
          )}

          <details>
            <summary>{facts.length} verified facts on this page{doc.rejected_facts ? ` · ${doc.rejected_facts} rejected (quote not found)` : ''}</summary>
            <ul className="facts">
              {facts.map((f, i) => (
                <li key={i}>
                  <span className="tag">{f.fact_type.replace('_', ' ')}</span> {f.text}
                  {f.polarity === 'negative' && <span className="tag">absent</span>}
                  {f.certainty !== 'documented' && <span className="tag warn">{f.certainty.replaceAll('_', ' ')}</span>}
                  <span className={`verify ${f.verification}`}>{f.verification === 'exact' ? 'quote verified' : 'quote verified (OCR noise)'}</span>
                </li>
              ))}
            </ul>
          </details>
        </div>
      )}
    </aside>
  )
}

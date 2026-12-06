import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { requestJson } from '../../api/client'

export interface BaseCard {
  id: string
  label: string
  filename: string
  exists: boolean
  has_pdf: boolean
  pages: number
  facts_count: number
  last_compiled: string | null
  last_modified: string | null
  pdf_is_stale?: boolean
  is_authoritative?: boolean
  template?: { template_name?: string; template?: string } | null
  can_tailor: boolean
  compiles: boolean
  parses_facts: boolean
  flag_reasons?: Record<string, string>
  warnings?: { line: number; message: string; hint?: string }[]
}

interface CompileResult {
  success: boolean
  message: string
  first_run_note?: string
}

const BUTTON =
  'px-3 py-1.5 border border-border rounded-md text-xs font-medium text-text bg-surface hover:bg-surface-raised disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'

function Flag({ ok, label, reason }: { ok: boolean; label: string; reason?: string }) {
  return (
    <li className="flex items-start gap-2">
      <span
        className={`shrink-0 rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
          ok ? 'bg-success-soft text-on-success-soft border-success/40' : 'bg-warning-soft text-on-warning-soft border-warning/40'
        }`}
      >
        {ok ? '✓' : '✕'} {label}
      </span>
      <span className="text-text-muted">{reason}</span>
    </li>
  )
}

/** Read-only .tex viewer: line numbers, warning lines highlighted, copy button. */
export function TexViewer({ baseId, scrollToLine }: { baseId: string; scrollToLine?: number | null }) {
  const [text, setText] = useState<string | null>(null)
  const [warnings, setWarnings] = useState<{ line: number; message: string }[]>([])
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const lineRefs = useRef<Record<number, HTMLDivElement | null>>({})

  useEffect(() => {
    let alive = true
    requestJson<{ text: string; warnings: { line: number; message: string }[] }>(`/api/resumes/bases/${encodeURIComponent(baseId)}/tex`)
      .then((res) => {
        if (!alive) return
        setText(res.text)
        setWarnings(res.warnings ?? [])
      })
      .catch((err: any) => alive && setError(err?.message || 'Could not load the .tex file.'))
    return () => {
      alive = false
    }
  }, [baseId])

  useEffect(() => {
    if (scrollToLine && text !== null) lineRefs.current[scrollToLine]?.scrollIntoView?.({ block: 'center' })
  }, [scrollToLine, text])

  if (error) return <p className="text-xs text-on-danger-soft bg-danger-soft border border-danger/40 rounded-lg p-3">{error}</p>
  if (text === null) return <p className="text-xs text-text-muted">Loading the .tex file…</p>
  const flagged = new Map(warnings.map((w) => [w.line, w.message]))
  const lines = text.split('\n')
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs text-text-muted">Read-only. {lines.length} lines.</span>
        <button type="button" onClick={copy} className={BUTTON}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <div
        role="region"
        aria-label=".tex source"
        tabIndex={0}
        className="max-h-96 overflow-auto rounded-lg border border-border bg-surface-raised font-mono text-[11px] leading-5 text-text"
      >
        {lines.map((line, index) => {
          const number = index + 1
          const warning = flagged.get(number)
          return (
            <div
              key={number}
              ref={(el) => {
                lineRefs.current[number] = el
              }}
              title={warning}
              className={`flex gap-3 px-2 ${warning || scrollToLine === number ? 'bg-warning-soft text-on-warning-soft' : ''}`}
            >
              <span className="w-8 shrink-0 select-none text-right text-text-muted">{number}</span>
              <span className="whitespace-pre">{line || ' '}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function BaseResumeCard({ card, onChanged }: { card: BaseCard; onChanged: () => void }) {
  const [view, setView] = useState<'none' | 'pdf' | 'tex'>('none')
  const [line, setLine] = useState<number | null>(null)
  const [compiling, setCompiling] = useState(false)
  const [compile, setCompile] = useState<CompileResult | null>(null)
  const [pdfVersion, setPdfVersion] = useState(0)
  const [pendingFile, setPendingFile] = useState<File | null>(null)
  const [replaceMessage, setReplaceMessage] = useState<string | null>(null)
  const base = `/api/resumes/bases/${encodeURIComponent(card.id)}`

  const compileNow = async () => {
    setCompiling(true)
    setCompile(null)
    try {
      const res = await requestJson<CompileResult>(`${base}/compile`, { method: 'POST', body: '{}' })
      setCompile(res)
      if (res.success) setPdfVersion((v) => v + 1)
      onChanged()
    } catch (err: any) {
      setCompile({ success: false, message: err?.message || 'Compilation could not start.' })
    } finally {
      setCompiling(false)
    }
  }

  const replace = async () => {
    if (!pendingFile) return
    const form = new FormData()
    form.append('file', pendingFile)
    try {
      await requestJson(`${base}/replace`, { method: 'POST', body: form })
      setReplaceMessage('New version stored. The previous file was copied to data/trash/resumes.')
      setPendingFile(null)
      onChanged()
    } catch (err: any) {
      setReplaceMessage(err?.message || 'The upload failed.')
    }
  }

  const download = (kind: 'tex' | 'pdf') => window.open(`${base}/download?kind=${kind}`, '_blank', 'noopener')

  return (
    <article aria-label={`Base resume ${card.label}`} className="rounded-xl border border-border bg-surface-raised/30 p-4 space-y-3 text-xs text-text">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-text">
            {card.label}
            {card.is_authoritative ? <span className="ml-2 text-[11px] font-semibold text-accent">authoritative</span> : null}
          </h3>
          <p className="font-mono text-text-muted">{card.filename}</p>
        </div>
        {!card.exists ? (
          <span className="rounded-md border border-danger/40 bg-danger-soft px-2 py-0.5 font-semibold text-on-danger-soft">File missing</span>
        ) : (
          <span className="text-text-muted">Template: {card.template?.template_name ?? card.template?.template ?? 'unknown'}</span>
        )}
      </header>

      {card.exists ? (
        <>
          <ul className="space-y-1.5" aria-label="Capabilities">
            <Flag ok={card.compiles} label="compiles" reason={card.flag_reasons?.compiles} />
            <Flag ok={card.parses_facts} label="parses facts" reason={card.flag_reasons?.parses_facts} />
            <Flag ok={card.can_tailor} label="can tailor" reason={card.flag_reasons?.can_tailor} />
          </ul>

          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div>
              <dt className="text-text-muted">Pages</dt>
              <dd className="font-semibold">{card.has_pdf ? card.pages : '—'}</dd>
            </div>
            <div>
              <dt className="text-text-muted">Facts</dt>
              <dd className="font-semibold">{card.facts_count}</dd>
            </div>
            <div>
              <dt className="text-text-muted">Last compiled</dt>
              <dd className="font-semibold">{card.last_compiled ? card.last_compiled.replace('T', ' ').slice(0, 16) + ' UTC' : 'never'}</dd>
            </div>
            <div>
              <dt className="text-text-muted">PDF</dt>
              <dd className="font-semibold">{!card.has_pdf ? 'not compiled' : card.pdf_is_stale ? 'older than the .tex' : 'up to date'}</dd>
            </div>
          </dl>

          {(card.warnings ?? []).length > 0 ? (
            <div className="rounded-lg border border-warning/40 bg-warning-soft p-2 text-on-warning-soft">
              <p className="font-semibold">Parse warnings</p>
              <ul className="mt-1 space-y-1">
                {(card.warnings ?? []).map((w, index) => (
                  <li key={`${w.line}-${index}`}>
                    <button
                      type="button"
                      className="font-mono font-semibold underline cursor-pointer"
                      onClick={() => {
                        setView('tex')
                        setLine(w.line)
                      }}
                    >
                      line {w.line}
                    </button>{' '}
                    {w.message}
                    {w.hint ? <span className="opacity-80"> — {w.hint}</span> : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={BUTTON} onClick={() => setView(view === 'pdf' ? 'none' : 'pdf')} aria-expanded={view === 'pdf'}>
              View PDF
            </button>
            <button type="button" className={BUTTON} onClick={() => setView(view === 'tex' ? 'none' : 'tex')} aria-expanded={view === 'tex'}>
              View .tex
            </button>
            <button type="button" className={BUTTON} onClick={() => { download('tex'); if (card.has_pdf) download('pdf') }}>
              Download both
            </button>
            <button type="button" className={BUTTON} onClick={compileNow} disabled={compiling}>
              {compiling ? 'Compiling…' : 'Compile again'}
            </button>
            <Link className="font-semibold text-accent hover:underline" to={`/settings?tab=facts&resume=${encodeURIComponent(card.id)}`}>
              Facts from this resume
            </Link>
          </div>

          {compiling ? (
            <div role="status" className="rounded-lg border border-info/40 bg-info-soft p-2 text-on-info-soft">
              Compiling… The first compile can take a minute or two while the PDF engine downloads LaTeX packages once; later compiles take seconds.
            </div>
          ) : null}
          {compile ? (
            <div
              role="status"
              className={`rounded-lg border p-2 ${compile.success ? 'border-success/40 bg-success-soft text-on-success-soft' : 'border-danger/40 bg-danger-soft text-on-danger-soft'}`}
            >
              {compile.message}
            </div>
          ) : null}

          {view === 'pdf' ? (
            card.has_pdf || compile?.success ? (
              <iframe
                title={`${card.label} PDF`}
                src={`${base}/pdf?v=${pdfVersion}`}
                className="h-[32rem] w-full rounded-lg border border-border bg-surface"
              />
            ) : (
              <div className="rounded-lg border border-border bg-surface p-3">
                <p className="text-text-muted">This resume has no PDF yet.</p>
                <button type="button" className={`${BUTTON} mt-2`} onClick={compileNow} disabled={compiling}>
                  Compile now
                </button>
              </div>
            )
          ) : null}
          {view === 'tex' ? <TexViewer baseId={card.id} scrollToLine={line} /> : null}
        </>
      ) : (
        <p className="text-text-muted">{card.flag_reasons?.compiles ?? 'The file is missing on disk.'}</p>
      )}

      <div className="border-t border-border pt-3 space-y-2">
        <label className="block font-semibold text-text-muted" htmlFor={`replace-${card.id}`}>
          Upload a new version (.tex)
        </label>
        <input
          id={`replace-${card.id}`}
          type="file"
          accept=".tex"
          onChange={(e) => {
            setReplaceMessage(null)
            setPendingFile(e.target.files?.[0] ?? null)
          }}
          className="text-xs text-text file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-border file:bg-surface-raised file:text-text file:text-xs file:font-medium file:cursor-pointer"
        />
        {pendingFile ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-text-muted">
              Replace {card.filename} with {pendingFile.name}? The old version is copied to data/trash first.
            </span>
            <button type="button" className="px-3 py-1 rounded-md bg-accent text-on-accent font-semibold cursor-pointer" onClick={replace}>
              Replace
            </button>
            <button type="button" className={BUTTON} onClick={() => setPendingFile(null)}>
              Cancel
            </button>
          </div>
        ) : null}
        {replaceMessage ? <p role="status" className="text-text-muted">{replaceMessage}</p> : null}
      </div>
    </article>
  )
}

export function ResumesTab() {
  const [cards, setCards] = useState<BaseCard[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [addMessage, setAddMessage] = useState<string | null>(null)
  const load = useCallback(() => {
    requestJson<{ bases: BaseCard[] }>('/api/resumes/bases')
      .then((res) => {
        setCards((res.bases ?? []).filter((b) => b.filename !== undefined || b.id !== undefined))
        setError(null)
      })
      .catch((err: any) => setError(err?.message || 'Could not load the base resumes.'))
  }, [])
  useEffect(load, [load])

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-bold text-text">Base Resumes (.tex)</h2>
        <p className="text-xs text-text-muted mt-1">
          Your LaTeX sources under <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/resumes/</code>.
          Everything here is read-only until you press a button.
        </p>
      </div>
      {error ? <p className="text-xs text-on-danger-soft bg-danger-soft border border-danger/40 rounded-lg p-3">{error}</p> : null}
      {cards === null && !error ? <p className="text-xs text-text-muted">Loading…</p> : null}
      {(cards ?? []).map((card) => (
        <BaseResumeCard key={card.id} card={card} onChanged={load} />
      ))}
      {cards && cards.length === 0 ? <p className="text-xs text-text-muted">No base resumes are registered yet.</p> : null}
      <div className="border-t border-border pt-4 space-y-2">
        <label className="text-xs font-semibold uppercase text-text-muted block" htmlFor="add-base-resume">
          Add another base resume (.tex)
        </label>
        <input
          id="add-base-resume"
          type="file"
          accept=".tex"
          onChange={async (e) => {
            const file = e.target.files?.[0]
            if (!file) return
            const form = new FormData()
            form.append('file', file)
            form.append('base_id', file.name.replace(/\.tex$/i, ''))
            try {
              await requestJson('/api/resumes/upload', { method: 'POST', body: form })
              setAddMessage('Uploaded and validated. Check its card above.')
              load()
            } catch (err: any) {
              setAddMessage(err?.message || 'Upload failed')
            }
          }}
          className="text-xs text-text file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-border file:bg-surface-raised file:text-text file:text-xs file:font-medium file:cursor-pointer"
        />
        {addMessage ? <p role="status" className="text-xs text-text-muted">{addMessage}</p> : null}
      </div>
    </div>
  )
}

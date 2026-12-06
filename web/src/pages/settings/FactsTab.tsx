import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { requestJson } from '../../api/client'
import { FACT_SECTIONS, FactForm, type FactEntryOption } from './FactForm'

interface FactRow {
  id: string
  kind: string
  text: string
  ticked: boolean
  edited?: boolean
  source: 'base_tex' | 'user_added'
  section: string
  entry_name?: string
  entry_id?: string
  keywords?: string[]
  metric?: string
  tags?: string[]
  priority?: string
  must_keep?: boolean
  variants?: string[]
  archived: boolean
  used_in: number
  history?: { at: string; text: string }[]
}

interface FactsResponse {
  facts: FactRow[]
  entries?: FactEntryOption[]
  facts_hash?: string
  total_count?: number
  ticked_count?: number
  archived_count?: number
}

const BUTTON =
  'px-2.5 py-1 text-xs border border-border rounded-md bg-surface text-text hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring font-medium'
const FIELD =
  'p-1.5 border border-border rounded-md text-xs bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring'

export function FactsTab() {
  const [searchParams] = useSearchParams()
  const [data, setData] = useState<FactsResponse>({ facts: [] })
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null)
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<FactRow | null>(null)
  const [editingBaseId, setEditingBaseId] = useState<string | null>(null)
  const [baseText, setBaseText] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [filters, setFilters] = useState({
    q: '',
    section: '',
    entry: '',
    tag: '',
    used: '',
    source: '',
    archived: false,
    resume: searchParams.get('resume') ?? '',
  })

  const query = useMemo(() => {
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(filters)) {
      if (key === 'archived') {
        if (value) params.set('include_archived', 'true')
      } else if (value) params.set(key, String(value))
    }
    return params.toString()
  }, [filters])

  const load = useCallback(() => {
    requestJson<FactsResponse>(`/api/facts${query ? `?${query}` : ''}`)
      .then(setData)
      .catch((err: any) => setMessage({ text: err?.message || 'Could not load the facts.', ok: false }))
  }, [query])
  useEffect(load, [load])

  const act = async (path: string, body: unknown, okText?: string) => {
    try {
      await requestJson(path, { method: 'POST', body: JSON.stringify(body) })
      if (okText) setMessage({ text: okText, ok: true })
      load()
    } catch (err: any) {
      setMessage({ text: err?.message || 'That did not work.', ok: false })
    }
  }

  const facts = data.facts ?? []
  const sources = (row: FactRow) => (row.source === 'user_added' ? 'added by you' : 'from your .tex')

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap justify-between items-start gap-3">
        <div>
          <h2 className="text-lg font-bold text-text">Facts</h2>
          <p className="text-xs text-text-muted mt-1 max-w-prose">
            Facts parsed from your resumes live in{' '}
            <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/profile/facts_tex.md</code>; facts you add
            live in <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/profile/facts_user.yaml</code>. Only
            ticked facts may be used. Nothing is ever deleted: archive hides a fact, restore brings it back.
          </p>
          <p className="text-xs text-text-muted mt-1">
            {data.total_count ?? facts.length} active · {data.ticked_count ?? 0} ticked · {data.archived_count ?? 0} archived
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" className={BUTTON} onClick={() => setAdding(true)}>
            Add fact
          </button>
          <button type="button" className={BUTTON} onClick={() => act('/api/facts/bulk-tick', { ticked: true })}>
            Tick All
          </button>
          <button type="button" className={BUTTON} onClick={() => act('/api/facts/bulk-tick', { ticked: false })}>
            Untick All
          </button>
        </div>
      </div>

      {message ? (
        <p role="status" className={`rounded-lg border p-2 text-xs ${message.ok ? 'border-success/40 bg-success-soft text-on-success-soft' : 'border-danger/40 bg-danger-soft text-on-danger-soft'}`}>
          {message.text}
        </p>
      ) : null}

      {adding || editing ? (
        <FactForm
          entries={data.entries ?? []}
          initial={editing ? (editing as any) : null}
          onCancel={() => {
            setAdding(false)
            setEditing(null)
          }}
          onSaved={() => {
            setMessage({ text: editing ? 'Fact updated.' : 'Fact added. It is ticked and ready to use.', ok: true })
            setAdding(false)
            setEditing(null)
            load()
          }}
        />
      ) : null}

      <div className="flex flex-wrap items-end gap-2" role="search" aria-label="Filter facts">
        <input aria-label="Search facts" placeholder="Search…" className={FIELD} value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
        <select aria-label="Section" className={FIELD} value={filters.section} onChange={(e) => setFilters({ ...filters, section: e.target.value })}>
          <option value="">All sections</option>
          {FACT_SECTIONS.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
        <select aria-label="Entry" className={FIELD} value={filters.entry} onChange={(e) => setFilters({ ...filters, entry: e.target.value })}>
          <option value="">All entries</option>
          {(data.entries ?? []).map((entry) => (
            <option key={entry.id} value={entry.name}>{entry.name}</option>
          ))}
        </select>
        <input aria-label="Tag or keyword" placeholder="Tag / keyword" className={FIELD} value={filters.tag} onChange={(e) => setFilters({ ...filters, tag: e.target.value })} />
        <select aria-label="Used" className={FIELD} value={filters.used} onChange={(e) => setFilters({ ...filters, used: e.target.value })}>
          <option value="">Used and unused</option>
          <option value="used">Used in a tailored resume</option>
          <option value="unused">Never used</option>
        </select>
        <select aria-label="Source" className={FIELD} value={filters.source} onChange={(e) => setFilters({ ...filters, source: e.target.value })}>
          <option value="">Any source</option>
          <option value="base_tex">From my .tex</option>
          <option value="user_added">Added by me</option>
        </select>
        <label className="flex items-center gap-1.5 text-xs text-text">
          <input type="checkbox" className="size-4 accent-accent" checked={filters.archived} onChange={(e) => setFilters({ ...filters, archived: e.target.checked })} />
          Show archived
        </label>
        {filters.resume ? (
          <button type="button" className={BUTTON} onClick={() => setFilters({ ...filters, resume: '' })}>
            From resume “{filters.resume}” ✕
          </button>
        ) : null}
      </div>

      <div className="max-h-[32rem] overflow-y-auto space-y-2 border border-border p-3 rounded-xl bg-surface-raised/20">
        {facts.length === 0 ? <p className="text-xs text-text-muted">No facts match.</p> : null}
        {facts.map((fact) => (
          <div key={fact.id} className={`p-2.5 border border-border rounded-lg flex items-start gap-3 text-xs text-text ${fact.archived ? 'bg-surface-raised opacity-80' : 'bg-surface'}`}>
            <input
              type="checkbox"
              aria-label={`Use fact ${fact.id}`}
              checked={fact.ticked}
              disabled={fact.archived}
              onChange={() => act('/api/facts/tick', { fact_ids: [fact.id], ticked: !fact.ticked })}
              className="mt-1 size-4 rounded accent-accent cursor-pointer"
            />
            <div className="flex-1 min-w-0">
              {editingBaseId === fact.id ? (
                <div className="space-y-2">
                  <textarea value={baseText} onChange={(e) => setBaseText(e.target.value)} className={`${FIELD} w-full`} rows={3} aria-label="Edit fact text" />
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="px-3 py-1 bg-accent text-on-accent rounded-md text-[11px] font-semibold cursor-pointer"
                      onClick={async () => {
                        await act('/api/facts/edit', { fact_id: fact.id, text: baseText }, 'Fact edited. The previous wording is kept in its history.')
                        setEditingBaseId(null)
                      }}
                    >
                      Save Edit
                    </button>
                    <button type="button" className="px-2 py-1 text-text-muted text-[11px] cursor-pointer" onClick={() => setEditingBaseId(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-[10px] bg-surface-raised border border-border-subtle px-1 py-0.5 rounded text-text-muted">{fact.id}</span>
                    <span className="rounded-md border border-border bg-surface-raised px-1.5 py-0.5 text-[10px] text-text-muted">{fact.section ?? fact.kind}</span>
                    <span className="rounded-md border border-border bg-surface-raised px-1.5 py-0.5 text-[10px] text-text-muted">{sources(fact)}</span>
                    {fact.entry_name ? <span className="text-[10px] text-text-muted">under {fact.entry_name}</span> : null}
                    <span className="text-[10px] text-text-muted">used in {fact.used_in ?? 0} tailored resume{(fact.used_in ?? 0) === 1 ? '' : 's'}</span>
                    {fact.priority === 'high' ? <span className="text-[10px] font-semibold text-accent">high priority</span> : null}
                    {fact.must_keep ? <span className="text-[10px] font-semibold text-accent">must keep</span> : null}
                    {fact.edited ? <span className="text-[10px] text-accent font-semibold">(edited by you)</span> : null}
                    {fact.archived ? <span className="text-[10px] font-semibold text-warning">archived</span> : null}
                  </div>
                  <p className="mt-1 text-text">{fact.text}</p>
                  {(fact.keywords ?? []).length > 0 ? <p className="mt-0.5 text-[11px] text-text-muted">Keywords: {(fact.keywords ?? []).join(', ')}</p> : null}
                  {(fact.history ?? []).length > 0 ? (
                    <div className="mt-1">
                      <button type="button" className="text-[11px] underline text-accent cursor-pointer" onClick={() => setExpanded(expanded === fact.id ? null : fact.id)}>
                        {expanded === fact.id ? 'Hide history' : `History (${fact.history?.length})`}
                      </button>
                      {expanded === fact.id ? (
                        <ul className="mt-1 space-y-0.5 text-[11px] text-text-muted">
                          {(fact.history ?? []).map((h, index) => (
                            <li key={index}>
                              {h.at.replace('T', ' ').slice(0, 16)} UTC: “{h.text}”
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  ) : null}
                </>
              )}
            </div>
            {editingBaseId !== fact.id ? (
              <div className="flex shrink-0 gap-1">
                {!fact.archived ? (
                  <button
                    type="button"
                    className="text-text-muted hover:text-text p-1 cursor-pointer"
                    aria-label={`Edit fact ${fact.id}`}
                    onClick={() => {
                      if (fact.source === 'user_added') {
                        setAdding(false)
                        setEditing(fact)
                      } else {
                        setEditingBaseId(fact.id)
                        setBaseText(fact.text)
                      }
                    }}
                  >
                    ✎
                  </button>
                ) : null}
                <button
                  type="button"
                  className="text-text-muted hover:text-text p-1 text-[11px] cursor-pointer"
                  aria-label={`${fact.archived ? 'Restore' : 'Archive'} fact ${fact.id}`}
                  onClick={() => act('/api/facts/archive', { fact_id: fact.id, archived: !fact.archived }, fact.archived ? 'Fact restored.' : 'Fact archived. Restore it any time.')}
                >
                  {fact.archived ? 'Restore' : 'Archive'}
                </button>
              </div>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  )
}

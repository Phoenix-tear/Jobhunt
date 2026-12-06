import { useEffect, useState } from 'react'
import { ApiError, requestJson } from '../../api/client'

export const FACT_SECTIONS = ['experience', 'project', 'education', 'skill', 'achievement', 'certification', 'other'] as const

export interface FactEntryOption {
  id: string
  name: string
}

export interface EditableFact {
  id: string
  text: string
  section: string
  entry_id?: string
  keywords?: string[]
  metric?: string
  tags?: string[]
  priority?: string
  must_keep?: boolean
  variants?: string[]
}

interface Validation {
  cleaned_text: string
  characters: number
  max: number
  line_hint: number
  problems: string[]
  duplicate: { id: string; text: string; ratio: number } | null
  suggested_keywords: string[]
}

const INPUT =
  'w-full p-2 border border-border rounded-md text-xs bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring'
const LABEL = 'text-xs font-semibold uppercase text-text-muted block mb-1'
const NEW_ENTRY = '__new__'

function ChipInput({ label, values, onChange, suggestions = [] }: { label: string; values: string[]; onChange: (v: string[]) => void; suggestions?: string[] }) {
  const [draft, setDraft] = useState('')
  const add = (raw: string) => {
    const value = raw.trim()
    if (value && !values.some((v) => v.toLowerCase() === value.toLowerCase())) onChange([...values, value])
    setDraft('')
  }
  const fresh = suggestions.filter((s) => !values.some((v) => v.toLowerCase() === s.toLowerCase()))
  return (
    <div>
      <label className={LABEL} htmlFor={`chips-${label}`}>{label}</label>
      <div className="flex flex-wrap gap-1.5 mb-1.5">
        {values.map((value) => (
          <span key={value} className="inline-flex items-center gap-1 rounded-md border border-border bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-on-accent-soft">
            {value}
            <button type="button" aria-label={`Remove ${value}`} className="cursor-pointer" onClick={() => onChange(values.filter((v) => v !== value))}>
              ×
            </button>
          </span>
        ))}
      </div>
      <input
        id={`chips-${label}`}
        value={draft}
        className={INPUT}
        placeholder="Type and press Enter"
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault()
            add(draft)
          }
        }}
        onBlur={() => draft && add(draft)}
      />
      {fresh.length > 0 ? (
        <p className="mt-1 text-[11px] text-text-muted">
          Suggested:{' '}
          {fresh.map((s) => (
            <button key={s} type="button" className="mr-1.5 underline cursor-pointer text-accent" onClick={() => add(s)}>
              {s}
            </button>
          ))}
        </p>
      ) : null}
    </div>
  )
}

/** Add a fact (or edit one you added). Used by Settings > Facts and by the wizard's Facts step. */
export function FactForm({
  entries,
  initial,
  prefill,
  notice,
  onSaved,
  onCancel,
}: {
  entries: FactEntryOption[]
  initial?: EditableFact | null
  /** Starting values for a NEW fact (for example the keyword of an evidence gap); unlike `initial` this is not an edit. */
  prefill?: Partial<EditableFact> | null
  notice?: string
  onSaved: (fact: any) => void
  onCancel?: () => void
}) {
  const seed: Partial<EditableFact> | null | undefined = initial ?? prefill
  const [text, setText] = useState(seed?.text ?? '')
  const [section, setSection] = useState(seed?.section ?? 'project')
  const [entryChoice, setEntryChoice] = useState(seed?.entry_id ?? '')
  const [newEntry, setNewEntry] = useState({ name: '', role: '', dates: '', links: '' })
  const [keywords, setKeywords] = useState<string[]>(seed?.keywords ?? [])
  const [metric, setMetric] = useState(seed?.metric ?? '')
  const [tags, setTags] = useState<string[]>(seed?.tags ?? [])
  const [priority, setPriority] = useState(seed?.priority ?? 'normal')
  const [mustKeep, setMustKeep] = useState(seed?.must_keep ?? false)
  const [variants, setVariants] = useState<string[]>(seed?.variants ?? [])
  const [validation, setValidation] = useState<Validation | null>(null)
  const [serverProblems, setServerProblems] = useState<string[]>([])
  const [duplicate, setDuplicate] = useState<{ text: string } | null>(null)
  const [saving, setSaving] = useState(false)

  const body = (confirmDuplicate: boolean) => ({
    ...(initial ? { fact_id: initial.id } : {}),
    text,
    section,
    entry_id: entryChoice && entryChoice !== NEW_ENTRY ? entryChoice : null,
    new_entry:
      entryChoice === NEW_ENTRY
        ? { name: newEntry.name, role: newEntry.role, dates: newEntry.dates, links: newEntry.links.split(/[\s,]+/).filter(Boolean) }
        : null,
    keywords,
    metric,
    tags,
    priority,
    must_keep: mustKeep,
    variants: variants.filter((v) => v.trim()),
    confirm_duplicate: confirmDuplicate,
  })

  useEffect(() => {
    if (!text.trim()) {
      setValidation(null)
      return
    }
    const handle = window.setTimeout(() => {
      requestJson<Validation>('/api/facts/validate', { method: 'POST', body: JSON.stringify(body(false)) })
        .then(setValidation)
        .catch(() => setValidation(null))
    }, 300)
    return () => window.clearTimeout(handle)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const submit = async (confirmDuplicate: boolean) => {
    setSaving(true)
    setServerProblems([])
    try {
      const res = await requestJson<{ fact: any }>(initial ? '/api/facts/update' : '/api/facts/add', {
        method: 'POST',
        body: JSON.stringify(body(confirmDuplicate)),
      })
      setDuplicate(null)
      onSaved(res.fact)
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 409) {
        const found = (err.detail as { duplicate?: { text: string } } | undefined)?.duplicate
        setDuplicate(found ?? { text: '' })
      } else {
        setServerProblems([err?.message || 'The fact could not be saved.'])
      }
    } finally {
      setSaving(false)
    }
  }

  const count = validation?.characters ?? text.trim().length
  const max = validation?.max ?? 220
  const problems = validation?.problems ?? []

  return (
    <form
      aria-label={initial ? 'Edit fact' : 'Add a fact'}
      className="space-y-4 rounded-xl border border-border bg-surface-raised/30 p-4"
      onSubmit={(e) => {
        e.preventDefault()
        void submit(false)
      }}
    >
      {notice ? (
        <p role="note" className="rounded-md border border-accent/30 bg-accent-soft p-2 text-xs text-on-accent-soft">
          {notice}
        </p>
      ) : null}
      <div>
        <label className={LABEL} htmlFor="fact-text">Fact (one claim, plain text)</label>
        <textarea
          id="fact-text"
          rows={3}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className={INPUT}
          placeholder="Built a REST API that cut report time from 40 to 6 seconds"
        />
        <p className={`mt-1 text-[11px] ${count > max ? 'text-on-danger-soft font-semibold' : 'text-text-muted'}`} data-testid="fact-counter">
          {count}/{max} characters
          {validation && validation.line_hint > 0 ? ` · about ${validation.line_hint} resume line${validation.line_hint > 1 ? 's' : ''}` : ''}
        </p>
        {problems.length > 0 ? (
          <ul role="alert" className="mt-1 rounded-md border border-danger/40 bg-danger-soft p-2 text-[11px] text-on-danger-soft">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        ) : null}
        {validation?.duplicate && !duplicate ? (
          <p className="mt-1 rounded-md border border-warning/40 bg-warning-soft p-2 text-[11px] text-on-warning-soft">
            Very similar to an existing fact: “{validation.duplicate.text}”
          </p>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className={LABEL} htmlFor="fact-section">Section</label>
          <select id="fact-section" value={section} onChange={(e) => setSection(e.target.value)} className={INPUT}>
            {FACT_SECTIONS.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>
        <div>
          <label className={LABEL} htmlFor="fact-entry">Parent entry</label>
          <select id="fact-entry" value={entryChoice} onChange={(e) => setEntryChoice(e.target.value)} className={INPUT}>
            <option value="">(none)</option>
            {entries.map((entry) => (
              <option key={entry.id} value={entry.id}>{entry.name}</option>
            ))}
            <option value={NEW_ENTRY}>New entry…</option>
          </select>
        </div>
      </div>

      {entryChoice === NEW_ENTRY ? (
        <fieldset className="grid grid-cols-1 gap-3 rounded-lg border border-border p-3 sm:grid-cols-2">
          <legend className="px-1 text-xs font-semibold text-text-muted">New entry</legend>
          {(['name', 'role', 'dates'] as const).map((field) => (
            <div key={field}>
              <label className={LABEL} htmlFor={`entry-${field}`}>{field}</label>
              <input id={`entry-${field}`} className={INPUT} value={newEntry[field]} onChange={(e) => setNewEntry({ ...newEntry, [field]: e.target.value })} />
            </div>
          ))}
          <div>
            <label className={LABEL} htmlFor="entry-links">links (https://…, space separated)</label>
            <input id="entry-links" className={INPUT} value={newEntry.links} onChange={(e) => setNewEntry({ ...newEntry, links: e.target.value })} />
          </div>
          <p className="sm:col-span-2 text-[11px] text-text-muted">
            A new entry is usable by cover letters, answers and summaries. Putting it on a resume needs the v18 block renderer.
          </p>
        </fieldset>
      ) : null}

      <ChipInput label="Skills / keywords" values={keywords} onChange={setKeywords} suggestions={validation?.suggested_keywords ?? []} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className={LABEL} htmlFor="fact-metric">Metric (optional)</label>
          <input id="fact-metric" className={INPUT} value={metric} onChange={(e) => setMetric(e.target.value)} placeholder="e.g. 40s to 6s" />
        </div>
        <div>
          <label className={LABEL} htmlFor="fact-priority">Priority</label>
          <select id="fact-priority" value={priority} onChange={(e) => setPriority(e.target.value)} className={INPUT}>
            <option value="normal">normal</option>
            <option value="high">high</option>
          </select>
        </div>
      </div>

      <ChipInput label="Role-family tags" values={tags} onChange={setTags} />

      <label className="flex items-center gap-2 text-xs text-text">
        <input type="checkbox" checked={mustKeep} onChange={(e) => setMustKeep(e.target.checked)} className="size-4 rounded accent-accent" />
        Must keep (always include when it fits)
      </label>

      <div>
        <p className={LABEL}>Short variants (optional, up to 3)</p>
        {variants.map((variant, index) => (
          <input
            key={index}
            aria-label={`Short variant ${index + 1}`}
            className={`${INPUT} mb-1.5`}
            value={variant}
            onChange={(e) => setVariants(variants.map((v, i) => (i === index ? e.target.value : v)))}
          />
        ))}
        {variants.length < 3 ? (
          <button type="button" className="text-xs underline text-accent cursor-pointer" onClick={() => setVariants([...variants, ''])}>
            Add a short variant
          </button>
        ) : null}
      </div>

      {duplicate ? (
        <div role="alert" className="rounded-lg border border-warning/40 bg-warning-soft p-3 text-xs text-on-warning-soft">
          <p className="font-semibold">A very similar fact already exists:</p>
          <p className="mt-1">“{duplicate.text}”</p>
          <div className="mt-2 flex gap-2">
            <button type="button" onClick={() => void submit(true)} className="px-3 py-1 rounded-md bg-accent text-on-accent font-semibold cursor-pointer">
              Add it anyway
            </button>
            <button type="button" onClick={() => setDuplicate(null)} className="px-3 py-1 rounded-md border border-border bg-surface text-text cursor-pointer">
              Go back
            </button>
          </div>
        </div>
      ) : null}
      {serverProblems.length > 0 ? (
        <p role="alert" className="rounded-md border border-danger/40 bg-danger-soft p-2 text-xs text-on-danger-soft">{serverProblems.join(' ')}</p>
      ) : null}

      <div className="flex gap-2">
        <button
          type="submit"
          disabled={saving || !text.trim() || problems.length > 0}
          className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
        >
          {initial ? 'Save changes' : 'Add fact'}
        </button>
        {onCancel ? (
          <button type="button" onClick={onCancel} className="px-3 py-1.5 border border-border rounded-md text-xs text-text bg-surface hover:bg-surface-raised cursor-pointer">
            Cancel
          </button>
        ) : null}
      </div>
    </form>
  )
}

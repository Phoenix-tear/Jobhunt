import { useEffect, useState } from 'react'
import { requestJson } from '../api/client'
import { useCompareTailoring, useEvidenceGaps, useTailorJob } from '../api/hooks'
import type { CompareSide, DynamicSelectedFact, DynamicSelection, EvidenceGap } from '../api/types'
import { FactForm, type FactEntryOption } from '../pages/settings/FactForm'
import { useToast } from './Toast'
import { Chip } from './ui'

const BUTTON =
  'rounded-md border border-border bg-surface px-2 py-0.5 text-[11px] font-medium text-text hover:bg-surface-raised disabled:opacity-50 cursor-pointer transition-colors shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring'
const TOGGLE_ON = 'border-accent bg-accent-soft text-on-accent-soft'

const GAP_NOTE = 'The resume will not claim a requirement until an approved fact supports it. Add a fact to change that.'

function partsText(fact: DynamicSelectedFact): string {
  return Object.entries(fact.score.parts)
    .map(([name, value]) => `${name} ${value.toFixed(2)}`)
    .join(' · ')
}

function Toggle({ pressed, label, onClick }: { pressed: boolean; label: string; onClick: () => void }) {
  return (
    <button type="button" aria-pressed={pressed} className={`${BUTTON} ${pressed ? TOGGLE_ON : ''}`} onClick={onClick}>
      {label}
    </button>
  )
}

/** Evidence gaps: requirements the page does not show. "Add a fact" opens the fact form with the term filled in. */
export function EvidenceGaps({ gaps, note = GAP_NOTE, onFactAdded }: { gaps: EvidenceGap[]; note?: string; onFactAdded?: () => void }) {
  const [adding, setAdding] = useState<EvidenceGap | null>(null)
  const [entries, setEntries] = useState<FactEntryOption[]>([])
  useEffect(() => {
    if (!adding) return
    requestJson<{ entries?: FactEntryOption[] }>('/api/facts')
      .then((data) => setEntries(data.entries ?? []))
      .catch(() => setEntries([]))
  }, [adding])
  if (gaps.length === 0) return <p className="text-xs text-text-muted">Every top requirement of this job is shown on the page.</p>
  return (
    <div className="space-y-2" data-testid="evidence-gaps">
      <p className="text-xs text-text-muted">{note}</p>
      <ul className="space-y-1">
        {gaps.map((gap) => (
          <li key={gap.term} className="flex flex-wrap items-center gap-2 text-xs">
            <strong className="text-text">{gap.term}</strong>
            {gap.in_title ? <Chip tone="warn">in the job title</Chip> : null}
            <span className="text-text-muted">
              {gap.evidence_in_pool
                ? 'You have an approved fact for this; it did not fit this page.'
                : gap.listed_in_skills
                  ? 'Only listed in your skills, no fact shows it.'
                  : 'No approved fact shows it.'}
            </span>
            <button type="button" className={BUTTON} aria-label={`Add a fact for ${gap.term}`} onClick={() => setAdding(gap)}>
              Add a fact
            </button>
          </li>
        ))}
      </ul>
      {adding ? (
        <FactForm
          entries={entries}
          prefill={{ section: 'project', keywords: [adding.term] }}
          notice={`Adding a fact about “${adding.term}”. ${note}`}
          onCancel={() => setAdding(null)}
          onSaved={() => {
            setAdding(null)
            onFactAdded?.()
          }}
        />
      ) : null}
    </div>
  )
}

function SideSummary({ side }: { side: CompareSide }) {
  const label = side.engine === 'classic' ? 'Classic' : 'Dynamic'
  if (side.status === 'unavailable') {
    return (
      <div className="rounded-lg border border-border p-3 text-xs">
        <h4 className="font-semibold text-text">{label}</h4>
        <p className="text-warning">{side.message}</p>
      </div>
    )
  }
  return (
    <div className="space-y-1 rounded-lg border border-border p-3 text-xs" data-testid={`compare-${side.engine}`}>
      <h4 className="font-semibold text-text">{label}</h4>
      <p className="text-text-muted">
        {side.pages ?? '?'} page · fill {Math.round((side.fill ?? 0) * 100)}% · {side.bullets ?? '?'} bullets ·{' '}
        {side.validator_ok ? 'validated ✓' : 'validator failed'}
      </p>
      <p>
        Requirement coverage: <strong>{side.coverage === null || side.coverage === undefined ? 'n/a' : `${Math.round(side.coverage * 100)}%`}</strong>
      </p>
      <p className="break-words">Projects: {(side.projects ?? []).join(', ') || 'none'}</p>
      {side.pdf ? <iframe title={`${label} resume`} src={side.pdf} className="h-80 w-full rounded border border-border bg-white" /> : <p className="text-text-muted">No PDF.</p>}
    </div>
  )
}

/** "Compare with classic": builds both versions as dry runs (nothing is stored) and shows them side by side. */
export function ComparePanel({ jobId, locks, excludes }: { jobId: number; locks?: string[]; excludes?: string[] }) {
  const compare = useCompareTailoring()
  return (
    <div className="space-y-2">
      <button type="button" className={BUTTON} disabled={compare.isPending} onClick={() => compare.mutate({ jobId, locks, excludes })}>
        {compare.isPending ? 'Building both…' : 'Compare with classic'}
      </button>
      {compare.isError ? <p className="text-xs text-warning">Could not compare: {compare.error.message}</p> : null}
      {compare.data ? (
        <div className="grid gap-3 md:grid-cols-2">
          <SideSummary side={compare.data.classic} />
          <SideSummary side={compare.data.dynamic} />
        </div>
      ) : null}
    </div>
  )
}

/**
 * The dynamic engine's selection: every shown fact with its reason, score parts and covered terms; Lock / Exclude per
 * fact; near-miss alternatives; fill and page count; evidence gaps; and "Re-tailor with these choices".
 */
export function SelectionPanel({ jobId, dynamic, pages }: { jobId: number; dynamic: DynamicSelection; pages?: number }) {
  const [locks, setLocks] = useState<string[]>(dynamic.locks)
  const [excludes, setExcludes] = useState<string[]>(dynamic.excludes)
  const tailor = useTailorJob()
  const { notify } = useToast()
  const flip = (list: string[], set: (v: string[]) => void, id: string) =>
    set(list.includes(id) ? list.filter((x) => x !== id) : [...list, id])
  const lock = (id: string) => {
    setExcludes(excludes.filter((x) => x !== id))
    flip(locks, setLocks, id)
  }
  const exclude = (id: string) => {
    setLocks(locks.filter((x) => x !== id))
    flip(excludes, setExcludes, id)
  }
  const changed = locks.join() !== dynamic.locks.join() || excludes.join() !== dynamic.excludes.join()
  const retailor = () =>
    tailor.mutate(
      { jobId, mode: 'dynamic', force: true, locks, excludes },
      {
        onSuccess: (result) =>
          notify(result.status === 'failed' ? `Re-tailoring failed: ${result.message ?? ''}` : 'Created a new version with your choices.',
            result.status === 'failed' ? 'error' : 'info'),
        onError: (error) => notify(`Could not tailor: ${error.message}`, 'error'),
      },
    )
  const plan = dynamic.plan
  return (
    <section aria-label="Selection" className="min-w-0 space-y-3 rounded-lg border border-border bg-surface-raised/30 p-3 break-words">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Why these facts</h3>
        <p className="text-xs text-text-muted" data-testid="fill-line">
          Page fill {Math.round(dynamic.fill * 100)}%{pages !== undefined ? ` · ${pages} page${pages === 1 ? '' : 's'}` : ''} · {dynamic.pool.facts} approved facts in{' '}
          {dynamic.pool.projects} projects
        </p>
      </div>
      <p className="text-xs text-text-muted">
        Every line is the exact text of a fact you approved; the model never writes resume text.{' '}
        {plan.used ? 'The model plan was merged as a small boost.' : plan.reason ? `Plan: ${plan.reason}.` : ''}
      </p>
      {dynamic.entries.map((entry) => (
        <div key={entry.entry_id} className="space-y-1">
          <h4 className="text-sm font-semibold text-text">
            {entry.title} <Chip>{entry.kind}</Chip> {entry.flagship ? <Chip tone="brand">flagship</Chip> : null}
          </h4>
          <ul className="space-y-1.5">
            {entry.facts.map((fact) => (
              <li key={fact.fact_id} className="rounded-md border border-border-subtle bg-surface p-2 text-xs">
                <p className="break-words text-text">{fact.text}</p>
                <p className="mt-0.5 text-text-muted">Why: {fact.reason}</p>
                <p className="text-text-muted">Score {fact.score.total.toFixed(2)}: {partsText(fact)}</p>
                {fact.score.covered.length ? (
                  <p className="mt-0.5 flex flex-wrap gap-1">
                    {fact.score.covered.map((term) => (
                      <Chip key={term} tone="brand">
                        {term}
                      </Chip>
                    ))}
                  </p>
                ) : null}
                <p className="mt-1 flex gap-1.5">
                  <Toggle pressed={locks.includes(fact.fact_id) || fact.pinned} label="Lock" onClick={() => lock(fact.fact_id)} />
                  <Toggle pressed={excludes.includes(fact.fact_id)} label="Exclude" onClick={() => exclude(fact.fact_id)} />
                </p>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {dynamic.alternatives.length ? (
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Near misses</h4>
          <ul className="mt-1 space-y-1">
            {dynamic.alternatives.map((alt) => (
              <li key={alt.fact_id} className="flex flex-wrap items-center gap-2 text-xs">
                <span className="min-w-0 flex-1 break-words">
                  <strong>{alt.entry}</strong>: {alt.text} <span className="text-text-muted">({alt.reason})</span>
                </span>
                <Toggle pressed={locks.includes(alt.fact_id)} label="Lock" onClick={() => lock(alt.fact_id)} />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={`${BUTTON} font-semibold`} disabled={tailor.isPending || !changed} onClick={retailor}>
          {tailor.isPending ? 'Tailoring…' : 'Re-tailor with these choices'}
        </button>
        {!changed ? <span className="text-xs text-text-muted">Lock or exclude a fact to change the page.</span> : null}
      </div>
      <div>
        <h4 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Evidence gaps</h4>
        <EvidenceGaps gaps={dynamic.gaps} />
      </div>
      <ComparePanel jobId={jobId} locks={locks} excludes={excludes} />
    </section>
  )
}

/** For a classic version: the gaps and the comparison, fetched on demand. */
export function ClassicExtras({ jobId }: { jobId: number }) {
  const [open, setOpen] = useState(false)
  const gaps = useEvidenceGaps(jobId, open)
  return (
    <section aria-label="Dynamic tailoring" className="space-y-2 rounded-lg border border-border bg-surface-raised/30 p-3">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Dynamic tailoring (optional)</h3>
      <p className="text-xs text-text-muted">This version was made in classic mode. See what dynamic mode would show, without changing anything.</p>
      <ComparePanel jobId={jobId} />
      <button type="button" className={BUTTON} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        {open ? 'Hide evidence gaps' : 'Show evidence gaps'}
      </button>
      {open && gaps.data ? (
        gaps.data.ready ? (
          <EvidenceGaps gaps={gaps.data.gaps} note={gaps.data.note} />
        ) : (
          <p className="text-xs text-text-muted">Dynamic mode is not available for this resume: {gaps.data.reasons.join('; ')}</p>
        )
      ) : null}
    </section>
  )
}

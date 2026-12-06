import { useState } from 'react'
import { useSkillGaps } from '../api/hooks'
import type { TailoringStrength } from '../api/types'
import { Chip, ErrorState, Spinner } from './ui'

/** Low / Medium / High with the numbers on hover. "Unknown" when the comparison with the base was not recorded. */
export function StrengthChip({ strength }: { strength: TailoringStrength | undefined }) {
  if (!strength) return <span className="text-xs text-text-muted">–</span>
  const tone = strength.level === 'High' ? 'brand' : strength.level === 'Low' ? 'warn' : 'neutral'
  return (
    <span title={strength.text} data-testid="strength-chip">
      <Chip tone={tone}>{strength.level}</Chip>
      {strength.coverage != null ? <span className="ml-1 text-xs tabular-nums text-text-muted font-mono">{Math.round(strength.coverage * 100)}% JD</span> : null}
    </span>
  )
}

/** The honest explanation under a version: numbers, why it is Low, and what would help. */
export function StrengthDetail({ strength }: { strength: TailoringStrength }) {
  const parts = Object.entries(strength.parts)
  return (
    <div className="rounded-lg border border-border bg-surface-raised/40 p-3 text-sm text-text" aria-label="Tailoring strength">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Tailoring strength</h3>
        <StrengthChip strength={strength} />
        {strength.score != null ? <span className="text-xs tabular-nums text-text-muted font-mono">score {strength.score.toFixed(2)}</span> : null}
      </div>
      {parts.length > 0 ? (
        <p className="mt-1 text-xs text-text-muted">
          Different from the base resume in:{' '}
          {parts.map(([name, changed], index) => (
            <span key={name}>
              {index > 0 ? ' · ' : ''}
              {name} {changed ? '✓' : '–'}
            </span>
          ))}
        </p>
      ) : null}
      {strength.why.map((line, index) => (
        <p key={index} className="mt-1 text-xs text-warning font-medium">
          {line[0]?.toUpperCase()}
          {line.slice(1)}.
        </p>
      ))}
      {strength.help ? <p className="mt-1 text-xs text-text-muted">What would help: {strength.help}.</p> : null}
      {strength.level === 'Unknown' ? <p className="mt-1 text-xs text-text-muted">{strength.text}</p> : null}
    </div>
  )
}

/** Health: the job concepts my relevant jobs ask for that none of my ticked facts mention. Read-only, loaded on click. */
export function SkillGapsSection() {
  const [open, setOpen] = useState(false)
  const gaps = useSkillGaps(open)
  return (
    <section aria-label="Skill gaps" className="min-w-0 rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Skill gaps across your relevant jobs</h2>
      <p className="mb-3 text-xs text-text-muted">
        The 25 concepts that your relevant open jobs ask for and none of your ticked facts mention. Read-only: nothing here is ever added to a resume. Use it to
        decide which real experience to add as facts.
      </p>
      {!open ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text hover:bg-surface-raised cursor-pointer transition-colors shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
        >
          Show skill gaps
        </button>
      ) : gaps.isPending ? (
        <Spinner label="Reading the postings" />
      ) : gaps.isError ? (
        <ErrorState message={gaps.error.message} onRetry={() => void gaps.refetch()} />
      ) : (
        <div>
          <p className="mb-2 text-xs text-text-muted">
            <span className="font-mono font-medium text-text">{gaps.data.jobs_checked.toLocaleString()}</span> relevant open jobs checked (best-scored first, at most {gaps.data.job_limit.toLocaleString()}).
          </p>
          <div className="w-full overflow-x-auto rounded-lg border border-border bg-surface">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead className="bg-surface-raised border-b border-border">
                <tr className="text-xs uppercase tracking-wide text-text-muted font-semibold">
                  <th className="py-2 px-3">Concept</th>
                  <th className="py-2 px-3">Jobs asking</th>
                  <th className="py-2 px-3">Example titles</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {gaps.data.items.map((item) => (
                  <tr key={item.concept} className="align-top hover:bg-surface-raised/40 transition-colors">
                    <td className="py-2 px-3 font-semibold text-text">{item.label}</td>
                    <td className="py-2 px-3 tabular-nums font-mono text-text">{item.jobs}</td>
                    <td className="py-2 px-3 text-xs text-text-muted">{item.examples.join(' · ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  )
}

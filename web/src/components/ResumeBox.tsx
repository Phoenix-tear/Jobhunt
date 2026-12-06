import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useResumes, useTailorEstimate, useTailorJob } from '../api/hooks'
import type { JobDetail, TailorEstimate } from '../api/types'
import { formatDate } from '../lib/format'
import { useToast } from './Toast'
import { StrengthChip } from './TailoringStrength'
import { Chip, Spinner } from './ui'

export function EstimateLine({ estimate }: { estimate: TailorEstimate | undefined }) {
  if (!estimate) return <span className="text-xs text-text-muted">Checking the estimate…</span>
  return (
    <span className="text-xs text-text-muted" data-testid="tailor-estimate">
      {estimate.blocked
        ? `${estimate.message}. It will use the free deterministic path (no model).`
        : estimate.will_use_model
          ? `Estimated ≈ $${estimate.estimated_usd.toFixed(3)} (${estimate.model}).`
          : 'Deterministic path (no model, $0).'}{' '}
      Interactive calls today: {estimate.interactive_calls_today}/{estimate.interactive_call_cap}.
    </span>
  )
}

/** Explicit confirm step for "Re-tailor": shows the cost and the interactive counter, then one POST on confirm. */
export function RetailorConfirm({ job, base, onDone }: { job: { id: number }; base?: 'ai' | 'fullstack' | 'backend'; onDone: () => void }) {
  const estimate = useTailorEstimate(job.id, true)
  const tailor = useTailorJob()
  const { notify } = useToast()
  const run = () =>
    tailor.mutate(
      { jobId: job.id, base, force: true },
      {
        onSuccess: (result) => {
          notify(
            result.status === 'failed'
              ? `Re-tailoring failed: ${result.message ?? 'see the Resumes page'}`
              : `Created a new version (${result.mode === 'advised' ? 'Gemini advised' : 'deterministic'}). Old versions are kept.`,
            result.status === 'failed' ? 'error' : 'info',
          )
          onDone()
        },
        onError: (error) => notify(`Could not tailor: ${error.message}`, 'error'),
      },
    )
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-border bg-surface p-3" role="group" aria-label="Confirm re-tailor">
      <EstimateLine estimate={estimate.data} />
      <button
        type="button"
        onClick={run}
        disabled={tailor.isPending || !estimate.data}
        className="rounded-md bg-accent px-2.5 py-1 text-xs font-semibold text-on-accent hover:opacity-90 disabled:opacity-50 cursor-pointer transition-colors shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
      >
        {tailor.isPending ? 'Tailoring…' : 'Confirm re-tailor (new version)'}
      </button>
      <button type="button" onClick={onDone} className="text-xs font-medium text-text-muted hover:text-text underline cursor-pointer">
        Cancel
      </button>
    </div>
  )
}

/**
 * The job panel's resume box. Opening a job never tailors and never downloads: this box only reads the list of
 * versions. Tailoring is the button below (a POST), downloading is the Download link (a separate endpoint).
 */
export function ResumeBox({ job }: { job: JobDetail }) {
  const versions = useResumes({ jobId: job.id, includeSuperseded: true })
  const tailor = useTailorJob()
  const { notify } = useToast()
  const [base, setBase] = useState<'' | 'ai' | 'fullstack'>('')
  const [confirming, setConfirming] = useState(false)
  const items = versions.data?.items ?? []
  const latest = items[0]
  const estimate = useTailorEstimate(job.id, !versions.isPending && !latest)
  const recommended = job.best_profile ?? 'ai'

  const first = () =>
    tailor.mutate(
      { jobId: job.id, base: base || undefined },
      {
        onSuccess: (result) =>
          notify(result.status === 'failed' ? `Tailoring failed: ${result.message ?? ''}` : 'Resume created. Open “View” to see it.',
            result.status === 'failed' ? 'error' : 'info'),
        onError: (error) => notify(`Could not tailor this resume: ${error.message}`, 'error'),
      },
    )

  return (
    <section aria-label="Resume" className="rounded-xl border border-border bg-surface-raised/30 p-4 text-text shadow-xs">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Resume</h3>
      {versions.isPending ? <Spinner label="Checking versions" /> : null}
      {latest ? (
        <div className="mt-2 space-y-2 text-sm">
          <p className="flex flex-wrap items-center gap-1.5">
            <strong className="text-text">{latest.code}</strong> v{latest.version}{' '}
            <span className="text-text-muted">(created {formatDate(latest.created_at)})</span>{' '}
            <Chip>{latest.lifecycle}</Chip>
            <StrengthChip strength={latest.tailoring_strength} />
            {latest.stale_profile ? <Chip tone="warn">your facts changed since</Chip> : null}
          </p>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            <Link className="font-semibold text-accent hover:underline" to={`/resumes?resume=${latest.id}`}>
              View
            </Link>
            {latest.has_pdf ? (
              <a className="font-semibold text-accent hover:underline" href={`/api/resumes/${latest.id}/download`}>
                Download
              </a>
            ) : (
              <span className="text-text-muted opacity-80">No PDF file</span>
            )}
            <button type="button" className="font-semibold text-accent hover:underline cursor-pointer" onClick={() => setConfirming((v) => !v)} aria-expanded={confirming}>
              Re-tailor
            </button>
            <Link className="font-semibold text-accent hover:underline" to={`/resumes?job=${job.id}&all=1`}>
              All versions ({items.length})
            </Link>
          </p>
          <p className="text-xs text-text-muted">
            {latest.advice_source === 'gemini'
              ? `Gemini advised (${latest.model}, $${latest.cost_usd.toFixed(3)})`
              : 'Deterministic path (no model)'}
            . Resume text is never written by the model.
          </p>
          {latest.model_failure ? (
            <p role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-warning-soft p-2 text-xs text-on-warning-soft">
              <span>{latest.model_failure.text}</span>
              <button type="button" className="font-semibold underline cursor-pointer" onClick={() => setConfirming(true)}>
                Retry
              </button>
            </p>
          ) : null}
          {confirming ? <RetailorConfirm job={job} base={latest.base} onDone={() => setConfirming(false)} /> : null}
        </div>
      ) : versions.isPending ? null : (
        <div className="mt-2 space-y-2 text-sm">
          <p className="text-xs text-text-muted">No resume for this job yet. Nothing is created until you click Tailor.</p>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 text-xs">
              <span className="text-text-muted font-medium">Base</span>
              <select
                value={base}
                onChange={(event) => setBase(event.target.value as '' | 'ai' | 'fullstack')}
                className="rounded border border-border bg-surface px-2 py-1 text-xs text-text focus:ring-2 focus:ring-focus-ring"
              >
                <option value="">Recommended ({recommended === 'ai' ? 'AI / ML' : 'Full-stack'})</option>
                <option value="ai">AI / ML</option>
                <option value="fullstack">Full-stack</option>
              </select>
            </label>
            <button
              type="button"
              onClick={first}
              disabled={tailor.isPending}
              className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent hover:opacity-90 disabled:opacity-50 cursor-pointer transition-colors shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
            >
              {tailor.isPending ? 'Tailoring…' : 'Tailor'}
            </button>
            <EstimateLine estimate={estimate.data} />
          </div>
        </div>
      )}
    </section>
  )
}

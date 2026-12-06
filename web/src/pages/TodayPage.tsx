import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMarkOpened, useMarkSeen, useTailorJob, useToday } from '../api/hooks'
import type { TodayJob } from '../api/types'
import { DecisionControls } from '../components/DecisionDialogs'
import { useToast } from '../components/Toast'
import { CautionDot, Chip, EmptyState, ErrorState, HelpDialog, LocationBadge, ScoreBadge, SeniorityBadge, Spinner } from '../components/ui'
import { formatDate, sourceLabel, timeAgo } from '../lib/format'
import { isSafeHttpUrl } from '../components/JobDetailPanel'

const buttonClass =
  'rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-raised disabled:opacity-50 cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'

interface RowProps {
  job: TodayJob
  /** Extra line under the title (deadline, "closed after you opened it", ...). */
  note?: string
  showFirstSeen?: boolean
}

function TodayRow({ job, note, showFirstSeen = false }: RowProps) {
  const opened = useMarkOpened()
  const tailor = useTailorJob()
  const { notify } = useToast()

  return (
    <li className="rounded-xl border border-border bg-surface p-3 text-text shadow-xs" data-job-id={job.id}>
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
        <div className="min-w-0 flex-1">
          <Link to={`/jobs?job=${job.id}`} className="block truncate font-semibold text-text hover:underline" title={job.title}>
            {job.title}
            <span className="ml-1.5 inline-block align-middle">
              <CautionDot show={job.has_caution_signal} />
            </span>
          </Link>
          <p className="truncate text-xs text-text-muted">
            {job.company_name || 'Unknown company'}
            {job.location ? <span className="opacity-80"> · {job.location}</span> : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {job.likely_ineligible ? <Chip tone="warn">{job.likely_ineligible}</Chip> : null}
          {job.applied_company_warning ? <Chip tone="warn">{job.applied_company_warning}</Chip> : null}
          <ScoreBadge score={job.match_score} llm={job.llm_scored} />
          <LocationBadge fit={job.location_fit} reason={job.location_reason} matched={job.location_matched} />
          <SeniorityBadge level={job.seniority_level} evidence={job.seniority_evidence} />
          {job.sources.map((source) => (
            <Chip key={source}>{sourceLabel(source)}</Chip>
          ))}
          {showFirstSeen ? <Chip>first seen {timeAgo(job.first_seen_at)}</Chip> : null}
          {job.opened_at ? <Chip tone="brand">opened {timeAgo(job.opened_at)}</Chip> : null}
        </div>
      </div>
      {note ? <p className="mt-1 text-xs text-text-muted">{note}</p> : null}
      <div className="mt-2.5 flex flex-wrap items-center gap-1.5 pt-2 border-t border-border-subtle">
        {isSafeHttpUrl(job.apply_url) ? (
          <a
            href={job.apply_url}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => opened.mutate(job.id)}
            className="rounded-md bg-accent px-2.5 py-1 text-xs font-semibold text-on-accent hover:opacity-90 shadow-xs cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            Open apply page ↗
          </a>
        ) : (
          <span className="text-xs text-text-muted opacity-80">No apply link</span>
        )}
        <button
          type="button"
          className={buttonClass}
          disabled={tailor.isPending}
          onClick={() =>
            tailor.mutate(
              { jobId: job.id },
              {
                onSuccess: (result) =>
                  notify(
                    result.status === 'failed'
                      ? `Tailoring “${job.title}” failed: ${result.message ?? 'see the job panel'}`
                      : `Tailored a resume for “${job.title}” (${result.mode}, ${result.pages} page).`,
                    result.status === 'failed' ? 'error' : 'info',
                  ),
                onError: (error) => notify(`Could not tailor: ${error.message}`, 'error'),
              },
            )
          }
        >
          {tailor.isPending ? 'Tailoring…' : 'Tailor'}
        </button>
        <DecisionControls job={job} compact />
      </div>
    </li>
  )
}

function Section({
  title,
  count,
  hint,
  children,
}: {
  title: string
  count: number
  hint?: string
  children: React.ReactNode
}) {
  return (
    <section aria-label={title} className="space-y-2">
      <div className="flex items-baseline gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-text-muted">{title}</h2>
        <span className="text-xs font-mono font-medium text-text-muted">({count})</span>
        {hint ? <span className="text-xs text-text-muted opacity-80">· {hint}</span> : null}
      </div>
      {count === 0 ? (
        <p className="rounded-xl border border-dashed border-border bg-surface-raised/30 px-4 py-4 text-xs text-text-muted text-center">
          Nothing here right now.
        </p>
      ) : (
        <ul className="space-y-2.5">{children}</ul>
      )}
    </section>
  )
}

const TODAY_SHORTCUTS = [
  { key: 'j / k', description: 'Move selection up / down' },
  { key: 's', description: 'Save current job' },
  { key: 'a', description: 'Open Applied dialog' },
  { key: 'x', description: 'Open Not applying dialog' },
  { key: '?', description: 'Show keyboard shortcuts' },
]

export function TodayPage() {
  const today = useToday()
  const seen = useMarkSeen()
  const [hideCaution, setHideCaution] = useState(false)
  const [showIneligible, setShowIneligible] = useState(false) // likely-ineligible jobs are hidden unless asked for
  const [showHelp, setShowHelp] = useState(false)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      const tag = target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) return
      if (event.key === '?') {
        event.preventDefault()
        setShowHelp((prev) => !prev)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const raw = today.data
  const keep = (jobs: TodayJob[]) =>
    jobs.filter((job) => (!hideCaution || !job.has_caution_signal) && (showIneligible || !job.likely_ineligible))
  const data = raw
    ? {
        ...raw,
        new_total: Math.max(0, raw.new_total - (raw.new_jobs.length - keep(raw.new_jobs).length)),
        new_jobs: keep(raw.new_jobs),
        top: keep(raw.top),
        closing_soon: keep(raw.closing_soon),
        approved_not_applied: keep(raw.approved_not_applied),
      }
    : undefined

  return (
    <div className="space-y-6 text-text">
      <div className="flex flex-wrap items-baseline justify-between gap-3 border-b border-border pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-text">Today</h1>
            <button
              type="button"
              onClick={() => setShowHelp(true)}
              className="rounded-full border border-border bg-surface px-2 py-0.5 text-xs font-semibold text-text-muted hover:bg-surface-raised hover:text-text cursor-pointer transition-colors shadow-xs"
              title="Keyboard shortcuts (?)"
              aria-label="Keyboard shortcuts"
            >
              ?
            </button>
          </div>
          <p className="mt-1 text-xs text-text-muted">
            Your morning overview of new matching postings, follow-up deadlines, and pipeline activity.
          </p>
        </div>
        {data ? (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-text-muted">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" className="accent-accent" checked={!showIneligible} onChange={(event) => setShowIneligible(!event.target.checked)} />
              <span>Hide likely-ineligible jobs</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" className="accent-accent" checked={hideCaution} onChange={(event) => setHideCaution(event.target.checked)} />
              <span>Hide jobs with a posting caution</span>
            </label>
            <span>
              Since last visit ({timeAgo(data.since)}) ·{' '}
              <button type="button" className="font-semibold text-accent underline hover:opacity-85 cursor-pointer" onClick={() => seen.mutate()}>
                Mark everything seen
              </button>
            </span>
          </div>
        ) : null}
      </div>

      {today.isPending ? <Spinner label="Building your day" /> : null}
      {today.isError ? <ErrorState message={today.error.message} onRetry={() => void today.refetch()} /> : null}

      {data ? (
        <>
          {data.week ? (
            <div aria-label="This week" className="rounded-xl border border-border bg-surface p-3.5 text-sm text-text shadow-xs">
              <strong className="text-text">This week:</strong> <span className="font-mono">{data.week.applied}</span> applied, <span className="font-mono">{data.week.saved}</span> saved, <span className="font-mono">{data.week.not_applying}</span> not applying, follow-ups due <span className="font-mono font-semibold text-warning">{data.week.follow_ups_due}</span>
            </div>
          ) : null}
          <section aria-label="Counts per source" className="flex flex-wrap gap-2">
            {data.sources.length === 0 ? (
              <EmptyState title="No sources have produced jobs yet">Run an ingest, or wait for the scheduled one.</EmptyState>
            ) : (
              data.sources.map((source) => (
                <span
                  key={source.source}
                  className="rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-text shadow-xs"
                  title={`${source.open_total.toLocaleString()} open in total`}
                >
                  <strong className="font-semibold">{sourceLabel(source.source)}</strong>{' '}
                  <span className="tabular-nums font-mono text-text-muted">
                    {source.new_today} new today · {source.relevant_today} relevant
                  </span>
                </span>
              ))
            )}
          </section>

          <div className="grid gap-6 xl:grid-cols-2">
            <div className="space-y-6">
              <Section
                title="New relevant jobs"
                count={data.new_total}
                hint={data.new_total > data.new_jobs.length ? `showing ${data.new_jobs.length}, best score first` : 'best score first'}
              >
                {data.new_jobs.map((job) => (
                  <TodayRow key={job.id} job={job} showFirstSeen />
                ))}
              </Section>
              <Section title="Top 15 by score" count={data.top.length} hint="not dismissed, not applied">
                {data.top.map((job) => (
                  <TodayRow key={job.id} job={job} />
                ))}
              </Section>
            </div>
            <div className="space-y-6">
              <Section title="Follow up" count={data.follow_ups.length} hint="applied 7+ days ago with no status change">
                {data.follow_ups.map((job) => (
                  <TodayRow
                    key={job.id}
                    job={job}
                    note={`Applied ${job.applied_at ? formatDate(job.applied_at) : 'earlier'} · ${job.days_since_change ?? 0} days without a change${
                      job.follow_up_at ? ` · reminder ${formatDate(job.follow_up_at)}` : ''
                    }${job.contact_name ? ` · contact ${job.contact_name}` : ''}`}
                  />
                ))}
              </Section>
              <Section title="Interviews coming up" count={data.interviews.length}>
                {data.interviews.map((job) => (
                  <TodayRow
                    key={job.id}
                    job={job}
                    note={job.next_date ? `Next date ${formatDate(job.next_date)}` : 'No date set: add one in the tracker'}
                  />
                ))}
              </Section>
              <Section title="Resume approved, not applied" count={data.approved_not_applied.length}>
                {data.approved_not_applied.map((job) => (
                  <TodayRow key={job.id} job={job} note="You approved a tailored resume for this job but have not applied yet." />
                ))}
              </Section>
              <Section title="Closing soon" count={data.closing_soon.length} hint="only where the posting states a deadline">
                {data.closing_soon.map((job) => (
                  <TodayRow key={job.id} job={job} note={job.deadline_at ? `Closes ${formatDate(job.deadline_at)}` : undefined} />
                ))}
              </Section>
              <Section title="Disappeared since you opened them" count={data.disappeared.length}>
                {data.disappeared.map((job) => (
                  <TodayRow
                    key={job.id}
                    job={job}
                    note={`Closed ${job.closed_at ? timeAgo(job.closed_at) : 'recently'} at the source${
                      job.opened_at ? `; you opened it ${timeAgo(job.opened_at)}` : ''
                    }.`}
                  />
                ))}
              </Section>
            </div>
          </div>
        </>
      ) : null}

      <HelpDialog
        open={showHelp}
        onClose={() => setShowHelp(false)}
        title="Today page keyboard shortcuts"
        shortcuts={TODAY_SHORTCUTS}
      />
    </div>
  )
}

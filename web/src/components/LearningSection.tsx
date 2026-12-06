import { useLearning, useLearningActions } from '../api/hooks'
import { formatDate } from '../lib/format'
import { useToast } from './Toast'
import { Chip, ErrorState, Spinner } from './ui'

const button = 'rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-raised cursor-pointer disabled:opacity-50 transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'

const LABEL_NAMES: Record<string, string> = {
  applied: 'Applied (strong positive)',
  saved: 'Saved (positive)',
  not_applying_role_fit: 'Not applying: wrong role / too senior / wrong domain (role-fit negative)',
  not_applying_other_reasons: 'Not applying: other reasons (not used as role-fit labels)',
  older_like_dismiss_clicks: 'Older like / dismiss clicks without a decision',
}

/** What the system has learned from my decisions, the ranker's state, and the rules I can approve, reject or remove. */
export function LearningSection() {
  const learning = useLearning()
  const actions = useLearningActions()
  const { notify } = useToast()
  if (learning.isPending) return <Spinner label="Loading what was learned" />
  if (learning.isError) return <ErrorState message={learning.error.message} onRetry={() => void learning.refetch()} />
  const data = learning.data
  const ranker = data.ranker
  const decision = ranker.last_decision
  return (
    <section aria-label="Learning" className="min-w-0 rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Learning from your decisions</h2>
      <p className="mb-2 text-xs text-text-muted" data-testid="learning-honesty">
        You have made <strong className="text-text">{data.human_labels}</strong> role-fit decisions so far. {data.honesty}
      </p>
      <ul className="mb-3 grid gap-x-6 gap-y-1 text-xs md:grid-cols-2">
        {Object.entries(data.labels).map(([key, value]) => (
          <li key={key} className="flex justify-between gap-2 border-b border-border-subtle py-0.5">
            <span className="text-text-muted">{LABEL_NAMES[key] ?? key}</span>
            <span className="tabular-nums font-mono font-semibold text-text">{value}</span>
          </li>
        ))}
      </ul>
      <p className="mb-3 text-xs text-text" data-testid="ranker-state">
        Ranker: trained {ranker.trained_at ? formatDate(ranker.trained_at) : 'never'}
        {ranker.rows ? ` on ${ranker.rows} labels` : ''}
        {ranker.cv_spearman !== null ? `, cross-validated Spearman ${ranker.cv_spearman} (raw similarity alone: ${ranker.similarity_only_spearman ?? 'n/a'})` : ''}
        {ranker.in_use ? ` · model in use: ${ranker.in_use}` : ''}.
        {decision ? ` Last check: ${decision.action.replace('_', ' ')}${decision.reason ? ` (${decision.reason})` : ''}.` : ''}
      </p>

      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Suggested rules</h3>
      {data.proposals.length === 0 ? (
        <p className="mb-3 text-xs text-text-muted">Nothing to suggest yet. A suggestion needs evidence from at least 5 of your decisions.</p>
      ) : (
        <ul className="mb-3 space-y-2" aria-label="Suggested rules">
          {data.proposals.map((proposal) => (
            <li key={proposal.key} className="rounded-lg border border-border bg-surface-raised/30 p-3 text-xs">
              <p>
                <strong className="text-text">{proposal.kind === 'title_phrase' ? 'Title word' : 'Eligibility phrase'}: “{proposal.phrase}”</strong>{' '}
                <span className="text-text-muted">
                  {proposal.count} of your decisions ({proposal.reason}); {proposal.kept} similar jobs you did not mark; jobs {proposal.job_ids.slice(0, 8).join(', ')}
                </span>
              </p>
              <p className="text-text-muted mt-0.5">If approved it can only move such jobs from target to maybe and subtract a few score points; it never excludes. {proposal.examples.join(' · ')}</p>
              <div className="mt-2 flex gap-2 border-t border-border-subtle pt-2">
                <button
                  type="button"
                  className="rounded-md bg-accent text-on-accent px-2.5 py-1 text-xs font-semibold hover:opacity-90 cursor-pointer"
                  disabled={actions.approve.isPending}
                  onClick={() =>
                    actions.approve.mutate(proposal.key, {
                      onSuccess: () => notify(`Rule approved: “${proposal.phrase}”. It applies at the next relevance run.`, 'info'),
                      onError: (error) => notify(`Could not approve: ${error.message}`, 'error'),
                    })
                  }
                >
                  Approve
                </button>
                <button type="button" className={button} disabled={actions.reject.isPending} onClick={() => actions.reject.mutate(proposal.key)}>
                  Reject
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Active learned rules</h3>
      {data.rules.length === 0 ? (
        <p className="text-xs text-text-muted">None. {data.applies}</p>
      ) : (
        <ul className="space-y-1.5" aria-label="Active learned rules">
          {data.rules.map((rule) => (
            <li key={rule.id} className="flex flex-wrap items-center gap-2 text-xs border border-border-subtle rounded-md p-2 bg-surface">
              <Chip>{rule.id}</Chip>
              <span className="text-text flex-1">
                “{rule.phrase}” ({rule.kind === 'title_phrase' ? 'title' : 'posting text'}; {rule.demote ? 'target to maybe' : ''}
                {rule.penalty ? `, -${rule.penalty} points` : ''}; evidence {rule.count} jobs, approved {rule.created})
              </span>
              <button type="button" className={button} disabled={actions.remove.isPending} onClick={() => actions.remove.mutate(rule.id)}>
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

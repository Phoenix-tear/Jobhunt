import { useState } from 'react'
import { useCompanyRuleActions, useCompanyRules } from '../api/hooks'
import type { CompanyRule } from '../api/types'
import { useToast } from './Toast'
import { ErrorState, Spinner } from './ui'

const button = 'rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-raised cursor-pointer disabled:opacity-50 transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'

function List({ label, values }: { label: string; values: string[] }) {
  if (values.length === 0) return null
  return (
    <p className="mt-0.5">
      <span className="text-text-muted font-medium">{label}:</span> <span className="text-text">{values.join(', ')}</span>
    </p>
  )
}

/** My company grade rules (data/profile/company_rules.yaml): what is open to me per employer, with Remove. */
export function CompanyRulesSection() {
  const rules = useCompanyRules()
  const { remove } = useCompanyRuleActions()
  const { notify } = useToast()
  const [confirming, setConfirming] = useState<number | null>(null)
  if (rules.isPending) return <Spinner label="Loading company rules" />
  if (rules.isError) return <ErrorState message={rules.error.message} onRetry={() => void rules.refetch()} />
  const doRemove = (rule: CompanyRule) =>
    remove.mutate(rule.index, {
      onSuccess: () => {
        setConfirming(null)
        notify(`Removed the rule for ${rule.company}. It stops applying at the next relevance run.`, 'info')
      },
      onError: (error) => notify(`Could not remove it: ${error.message}`, 'error'),
    })
  return (
    <section aria-label="Company rules" className="min-w-0 break-words rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Company grade rules</h2>
      <p className="mb-3 text-xs text-text-muted">
        Employers that hire by grade. A denied title or grade code excludes the job; a company with allow rules where none match is at best “maybe”. Edit{' '}
        <code className="font-mono bg-surface-raised px-1 py-0.5 rounded border border-border">{rules.data.path}</code> by hand, or use Not applying → “Ineligible: grade / level” → “Remember for this company”. Changes apply at the next relevance
        run.
      </p>
      {rules.data.rules.length === 0 ? (
        <p className="text-xs text-text-muted">No company rules configured.</p>
      ) : (
        <ul className="space-y-2.5" aria-label="Rules">
          {rules.data.rules.map((rule) => (
            <li key={rule.index} className="rounded-lg border border-border bg-surface-raised/30 p-3 text-xs" data-company-rule={rule.company}>
              <p className="font-bold text-text text-sm">{rule.company}</p>
              <List label="Also matches" values={rule.aliases} />
              <List label="Open titles / roles" values={rule.allow_title_patterns} />
              <List label="Open grade codes" values={rule.allow_level_codes} />
              <List label="Denied titles" values={rule.deny_title_patterns} />
              <List label="Denied grade codes" values={rule.deny_level_codes} />
              <List label="Denied phrases in the posting" values={rule.deny_text_patterns} />
              {rule.note ? <p className="italic text-text-muted mt-1">{rule.note}</p> : null}
              <div className="mt-2 flex items-center gap-2 border-t border-border-subtle pt-2">
                {confirming === rule.index ? (
                  <>
                    <span className="text-text-muted">
                      Remove {rule.entry_indexes.length > 1 ? 'the first entry' : 'this entry'} from the file?
                    </span>
                    <button type="button" className="rounded-md bg-danger text-on-danger px-2.5 py-1 text-xs font-semibold hover:opacity-90 cursor-pointer" disabled={remove.isPending} onClick={() => doRemove(rule)}>
                      Yes, remove
                    </button>
                    <button type="button" className={button} onClick={() => setConfirming(null)}>
                      Keep
                    </button>
                  </>
                ) : (
                  <button type="button" className={button} onClick={() => setConfirming(rule.index)}>
                    Remove
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

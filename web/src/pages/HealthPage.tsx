import { Link, NavLink } from 'react-router-dom'
import { ScheduleSection } from '../components/ScheduleSection'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { requestJson } from '../api/client'
import { useHealth, useRunTriageNow, useTailoringStatus } from '../api/hooks'
import { CompanyRulesSection } from '../components/CompanyRulesSection'
import { FreshnessSection } from '../components/FreshnessSection'
import { LearningSection } from '../components/LearningSection'
import { SkillGapsSection } from '../components/TailoringStrength'
import type { Health, SourceHealth, ReadinessChecklist, DoctorResult } from '../api/types'
import { STAGE_LABELS, STAGES } from '../api/types'
import { Chip, ErrorState, Spinner } from '../components/ui'
import { formatDate, sourceLabel, timeAgo } from '../lib/format'

const WARNING_HINTS: Record<string, string> = {
  user_agent_contact_missing: 'Set user_agent_contact in config.yaml (a URL or email).',
  gmail_token_missing: 'Follow SETUP.md, then run: .\\.venv\\Scripts\\python.exe -m jobhunt gmail-auth',
  gmail_scope_unexpected: 'Delete .secrets/token.json and run: .\\.venv\\Scripts\\python.exe -m jobhunt gmail-auth',
  source_stale: 'Run: .\\.venv\\Scripts\\python.exe -m jobhunt ingest (or check the scheduled task).',
  source_never_run: 'Run: .\\.venv\\Scripts\\python.exe -m jobhunt ingest',
  source_errors: 'Open the source row below for the first error.',
  gemini_billing_error: 'Credits must be added in Google AI Studio or Cloud billing (or switch to a free-tier key in Settings > Gemini).',
  gemini_quota_error: 'Wait a few minutes or lower daily call caps in Settings > Budget.',
  app_stale_code: 'Stop the running server (Ctrl+C) and restart with .\\scripts\\start.ps1 (Windows) or ./scripts/start.sh (macOS/Linux).',
}

function Tile({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl border border-border bg-surface px-4 py-3 shadow-xs">
      <p className="text-xs font-semibold uppercase tracking-wide text-text-muted">{label}</p>
      <p className="mt-0.5 text-2xl font-bold tabular-nums text-text font-mono">{value}</p>
      {hint ? <p className="mt-0.5 text-xs text-text-muted">{hint}</p> : null}
    </div>
  )
}

function StatusDot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className={`size-2.5 rounded-full ${ok ? 'bg-success ring-2 ring-success/20' : 'bg-warning ring-2 ring-warning/20'}`} />
      <span className="text-text">{label}</span>
    </span>
  )
}

function sourceStatus(source: SourceHealth): { tone: 'brand' | 'warn' | 'neutral'; label: string } {
  if (!source.enabled) return { tone: 'neutral', label: 'Disabled' }
  if (source.needs_setup) return { tone: 'neutral', label: 'Needs setup' }
  if (source.never_run) return { tone: 'neutral', label: 'Never run' }
  if (source.stale) return { tone: 'warn', label: 'Stale' }
  if (source.last_success_at === null) return { tone: 'warn', label: 'No success yet' }
  return { tone: 'brand', label: 'OK' }
}

function SourceRow({ source }: { source: SourceHealth }) {
  const status = sourceStatus(source)
  const run = source.last_run
  return (
    <tr className="border-t border-border align-top hover:bg-surface-raised/40 transition-colors" data-source={source.source}>
      <th scope="row" className="py-2.5 pr-3 text-left font-semibold text-text">
        {sourceLabel(source.source)}
        <span className="ml-2 text-xs font-normal text-text-muted font-mono">{source.kind}</span>
      </th>
      <td className="py-2.5 pr-3">
        <Chip tone={status.tone}>{status.label}</Chip>
        {source.needs_setup && source.setup_reason ? (
          <span className="mt-1 block text-xs text-text-muted">{source.setup_reason}</span>
        ) : null}
      </td>
      <td className="py-2.5 pr-3 text-sm text-text">
        {source.last_success_at ? (
          <>
            <span>{timeAgo(source.last_success_at)}</span>
            <span className="block text-xs text-text-muted font-mono">{formatDate(source.last_success_at)}</span>
          </>
        ) : (
          <span className="text-text-muted">never</span>
        )}
      </td>
      <td className="py-2.5 pr-3 text-sm tabular-nums text-text">
        {run ? (
          <>
            <span>{run.jobs_seen.toLocaleString()} seen · {run.jobs_new.toLocaleString()} new · {run.jobs_closed.toLocaleString()} closed</span>
            {run.companies_checked ? <span className="block text-xs text-text-muted font-mono">{run.companies_checked.toLocaleString()} boards checked</span> : null}
          </>
        ) : (
          <span className="text-text-muted">—</span>
        )}
      </td>
      <td className="py-2.5 text-sm">
        {run && run.error_count > 0 ? (
          <span className="text-on-danger-soft font-medium">
            {run.error_count} error{run.error_count === 1 ? '' : 's'}
            {run.first_error ? <span className="block max-w-md truncate text-xs font-mono" title={run.first_error}>{run.first_error}</span> : null}
          </span>
        ) : (
          <span className="text-text-muted">none</span>
        )}
      </td>
    </tr>
  )
}

function UsageBar({ label, used, cap, format }: { label: string; used: number; cap: number; format: (value: number) => string }) {
  const share = cap > 0 ? Math.min(1, used / cap) : 0
  return (
    <li>
      <div className="flex justify-between text-sm text-text">
        <span>{label}</span>
        <span className="tabular-nums font-mono text-text-muted">
          {format(used)} of {format(cap)}
        </span>
      </div>
      <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-surface-raised border border-border-subtle" role="presentation">
        <div className={`h-full rounded-full transition-all ${share >= 0.9 ? 'bg-warning' : 'bg-accent'}`} style={{ width: `${share * 100}%` }} />
      </div>
    </li>
  )
}

function MatchingSection({ matching }: { matching: NonNullable<Health['matching']> }) {
  const { usage } = matching
  return (
    <section aria-label="Matching" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-text-muted">Matching &amp; AI budget</h2>
      <ul className="grid gap-4 md:grid-cols-2">
        <UsageBar label="AI spend this month" used={usage.usd_month} cap={usage.monthly_usd_cap} format={(value) => `$${value.toFixed(2)}`} />
        <UsageBar label="Pipeline AI calls today (score, classify)" used={usage.calls_today} cap={usage.daily_call_cap} format={(value) => value.toLocaleString()} />
        <UsageBar label={`Interactive AI calls today (tailor, letters, answers; ${usage.reset_note || 'resets 05:30 IST'})`} used={usage.interactive_calls_today ?? 0} cap={usage.interactive_call_cap ?? 40} format={(value) => value.toLocaleString()} />
        <UsageBar label="Embeddings today" used={usage.embedded_texts_today} cap={usage.daily_embedding_cap} format={(value) => value.toLocaleString()} />
        <UsageBar
          label={`Embedding coverage (${matching.embedded.toLocaleString()} of ${matching.embeddable.toLocaleString()} jobs)`}
          used={Math.round(matching.embedding_coverage * 100)}
          cap={100}
          format={(value) => `${value}%`}
        />
      </ul>
      {matching.budget_forecast ? (
        <div className="mt-4 rounded-lg border border-border bg-surface-raised/40 p-3 text-xs text-text" data-testid="budget-forecast">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-semibold text-text">Budget forecast: </span>
              <span>Month-to-date <strong className="font-mono">${matching.budget_forecast.month_to_date_usd.toFixed(2)}</strong></span>
              <span> &bull; 7-day avg <strong className="font-mono">${matching.budget_forecast.avg_daily_usd_7d.toFixed(2)}</strong>/day</span>
              <span> &bull; Projected month total <strong className="font-mono">${matching.budget_forecast.projected_month_usd.toFixed(2)}</strong> (cap: ${matching.budget_forecast.cap_usd.toFixed(2)})</span>
              {matching.budget_forecast.cap_hit_date ? (
                <span> &bull; Cap hit day: <strong className="font-mono">{matching.budget_forecast.cap_hit_date}</strong></span>
              ) : null}
            </div>
            {matching.budget_forecast.warning ? (
              <span className="rounded-md border border-warning/40 bg-warning-soft px-2 py-0.5 font-semibold text-on-warning-soft" data-testid="budget-forecast-warning">
                Warning: Projected spend exceeds monthly cap!
              </span>
            ) : null}
          </div>
        </div>
      ) : null}
      {matching.projection ? (
        <p className="mt-3 text-sm text-text" data-testid="projection">
          Projected Gemini cost: <strong className="font-mono">${matching.projection.usd_per_month.toFixed(2)}</strong> / month at{' '}
          <span className="font-mono">{matching.projection.calls_per_day}</span> jobs a day ({matching.projection.model}, ~
          <span className="font-mono">{matching.projection.avg_input_tokens.toLocaleString()}</span> input tokens per job)
          {matching.projection.price_change_on ? (
            <>
              {' '}
              and <strong className="font-mono">${matching.projection.usd_per_month_after_price_change.toFixed(2)}</strong> after the price change on{' '}
              <span className="font-mono">{matching.projection.price_change_on}</span>
            </>
          ) : null}
          .
        </p>
      ) : null}
      {matching.local_stages.length > 0 ? (
        <ul className="mt-3 grid gap-1.5 text-xs text-text-muted md:grid-cols-3" aria-label="Local stages">
          {matching.local_stages.map((stage) => (
            <li key={stage.stage} className="rounded border border-border-subtle bg-surface-raised/20 p-2">
              <strong className="font-semibold text-text">{stage.stage}</strong>:{' '}
              {stage.last_run_at
                ? `${stage.status ?? 'ok'}, ${timeAgo(stage.last_run_at)}, ${stage.seconds ?? 0}s, ${stage.items ?? 0} items${stage.model ? ` (${stage.model})` : ''}`
                : 'has not run'}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="mt-3 text-xs text-text-muted">
        {matching.scored_jobs.toLocaleString()} jobs scored by the AI · spent today ${usage.usd_today.toFixed(2)} · last relevance run{' '}
        {matching.last_relevance_run_at ? timeAgo(matching.last_relevance_run_at) : 'never'} · last AI call{' '}
        {matching.last_llm_call_at ? timeAgo(matching.last_llm_call_at) : 'never'}
        {matching.profiles.length === 0 ? ' · no resume profiles built yet (run profile-build)' : ''}
      </p>
    </section>
  )
}

function TriageSection({ triage }: { triage: NonNullable<Health['triage']> }) {
  const percent = (value: number | null | undefined) => (value === null || value === undefined ? 'n/a' : `${(value * 100).toFixed(1)}%`)
  const tierMix = triage.tier_mix_7d ?? {}
  const heads = triage.heads_status ?? {}
  const runTriage = useRunTriageNow()

  return (
    <section aria-label="LLM triage" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-text-muted">LLM Triage</h2>
          {triage.coverage_visible_relevant_pct != null ? (
            <span className="rounded-md border border-info/40 bg-info-soft px-2 py-0.5 text-xs font-medium text-on-info-soft">
              Coverage: {triage.coverage_visible_relevant_judged ?? 0} of {triage.coverage_visible_relevant_total ?? 0} visible Relevant ({triage.coverage_visible_relevant_pct.toFixed(1)}%) · Gemini: {triage.coverage_gemini ?? 0} · Local only: {triage.coverage_local_only ?? 0} · None: {triage.coverage_none ?? 0}
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          {triage.gemini_calls_saved_7d != null && triage.gemini_calls_saved_7d > 0 ? (
            <span className="rounded-md border border-success/40 bg-success-soft px-2 py-0.5 text-xs font-medium text-on-success-soft">
              {triage.gemini_calls_saved_7d} Gemini calls saved (7d)
            </span>
          ) : null}
          <button
            type="button"
            disabled={runTriage.isPending}
            onClick={() => runTriage.mutate()}
            className="rounded-md border border-border bg-surface-raised px-3 py-1.5 text-xs font-medium text-text hover:bg-surface-raised/80 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            {runTriage.isPending ? 'Judging...' : 'Run triage now'}
          </button>
        </div>
      </div>
      <ul className="grid gap-1.5 md:grid-cols-2 text-text">
        <li>
          Verdicts: <strong className="font-mono">{triage.verdicts.toLocaleString()}</strong> ({triage.model}, rubric {triage.rubric_version}
          {triage.enabled ? '' : ', switched off'})
        </li>
        <li>
          Calls today: <strong className="font-mono">{triage.calls_today}</strong> of {triage.daily_calls_cap}
        </li>
        <li data-testid="triage-hallucinated">
          Evidence not verbatim in posting: <strong className="font-mono">{percent(triage.not_verbatim_rate ?? triage.hallucinated_evidence_rate)}</strong> ({triage.not_verbatim_fields ?? triage.hallucinated_fields} claims)
        </li>
        <li data-testid="triage-irrelevant">
          Irrelevant evidence rate: <strong className="font-mono">{percent(triage.irrelevant_evidence_rate)}</strong> ({triage.irrelevant_fields ?? 0} claims)
        </li>
        <li data-testid="triage-leak">
          Leak rate, last {triage.judged_in_window} judged: <strong className="font-mono">{percent(triage.leak_rate_last_100)}</strong> ({triage.leaked_in_window} still in Relevant)
        </li>
        <li data-testid="triage-demoted">
          Demoted this week: <strong>{triage.demoted_week_llm}</strong> by the LLM · <strong>{triage.demoted_week_classifier}</strong> by the classifier ·{' '}
          <strong>{triage.demoted_week_rules}</strong> by rules
        </li>
        <li data-testid="triage-agreement">
          My agreement: <strong className="font-mono">{percent(triage.agreement)}</strong> ({triage.verdict_wrong_marked} of {triage.verdicts_that_acted} acting verdicts marked wrong)
        </li>
        <li>
          Queue length: <strong className="font-mono">{triage.queue_length ?? 0}</strong> unjudged · Last `jobhunt-triage` run: <strong>{triage.last_jobhunt_triage_run ? timeAgo(triage.last_jobhunt_triage_run) : (triage.last_run_duration_seconds != null ? `${triage.last_run_duration_seconds.toFixed(1)}s` : 'never')}</strong>
        </li>
        <li>
          Disagreement audit progress: <strong className="font-mono">{triage.audit_progress ?? 'imported 0 of 60'}</strong>{' '}
          ·{' '}
          <Link
            to="/audit"
            className="font-semibold text-accent underline hover:opacity-80"
          >
            Review audit (clicks) →
          </Link>
        </li>
        <li>
          Gemini confirmations: <strong className="font-mono">{triage.gemini_confirmations_used ?? 0}</strong> · Models disagree: <strong className="font-mono">{triage.models_disagree_count ?? 0}</strong>
        </li>
      </ul>

      {triage.acting_rules && triage.acting_rules.length > 0 ? (
        <div className="mt-4 border-t border-border pt-3" data-testid="acting-rules-table">
          <p className="text-xs font-semibold uppercase tracking-wide text-text-muted mb-2">Acting Rules Table (Consensus Guard &amp; Wilson 95% Intervals)</p>
          <div className="overflow-x-auto rounded-lg border border-border bg-surface">
            <table className="w-full text-left text-xs">
              <thead className="bg-surface-raised border-b border-border">
                <tr className="text-text-muted">
                  <th className="py-2 px-2.5 font-semibold">Field</th>
                  <th className="py-2 px-2.5 font-semibold">Target Class</th>
                  <th className="py-2 px-2.5 font-semibold">Mode</th>
                  <th className="py-2 px-2.5 font-semibold">Rule</th>
                  <th className="py-2 px-2.5 font-semibold">N (Human)</th>
                  <th className="py-2 px-2.5 font-semibold">Precision (95% CI)</th>
                  <th className="py-2 px-2.5 font-semibold">Recall</th>
                  <th className="py-2 px-2.5 font-semibold">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle text-text">
                {triage.acting_rules.map((rule) => (
                  <tr key={`${rule.field}-${rule.target_class}`} className="hover:bg-surface-raised/40 transition-colors">
                    <td className="py-2 px-2.5 font-mono">{rule.field}</td>
                    <td className="py-2 px-2.5 font-mono">{rule.target_class}</td>
                    <td className="py-2 px-2.5">
                      <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${rule.mode === 'gemini_alone' ? 'bg-success-soft text-on-success-soft border-success/40' : 'bg-warning-soft text-on-warning-soft border-warning/40'}`}>
                        {rule.mode}
                      </span>
                    </td>
                    <td className="py-2 px-2.5 text-[11px] text-text-muted font-mono">{rule.rule_desc || 'consensus'}</td>
                    <td className="py-2 px-2.5 font-mono">{rule.sample_count}</td>
                    <td className="py-2 px-2.5 font-semibold">
                      {percent(rule.precision)}
                      {rule.ci_lower != null && rule.ci_upper != null ? (
                        <span className="block text-[10px] font-normal text-text-muted font-mono">
                          [{percent(rule.ci_lower)}, {percent(rule.ci_upper)}]
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2 px-2.5 font-mono">{percent(rule.recall)}</td>
                    <td className="py-2 px-2.5 text-text-muted truncate max-w-xs">{rule.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {Object.keys(tierMix).length > 0 ? (
        <div className="mt-3 border-t border-border pt-2 text-xs text-text-muted">
          <span className="font-semibold text-text">Cascade tier mix (7d): </span>
          Rules: <strong className="text-text font-mono">{tierMix.rules ?? 0}</strong> · Classifier: <strong className="text-text font-mono">{tierMix.classifier ?? 0}</strong> · Local LLM: <strong className="text-text font-mono">{tierMix.local_llm ?? 0}</strong> · Gemini: <strong className="text-text font-mono">{tierMix.gemini ?? 0}</strong>
        </div>
      ) : null}

      {Object.keys(heads).length > 0 ? (
        <div className="mt-3 border-t border-border pt-2">
          <p className="text-xs font-semibold uppercase tracking-wide text-text-muted mb-2">Heads status (Background)</p>
          <div className="grid gap-2 sm:grid-cols-3">
            {Object.entries(heads).map(([name, h]) => (
              <div key={name} className="rounded-lg border border-border bg-surface-raised/30 p-2.5 text-xs">
                <div className="flex items-center justify-between font-medium">
                  <span className="capitalize font-semibold text-text">{name}</span>
                  <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${h.mode === 'active' ? 'bg-success-soft text-on-success-soft border-success/40' : 'bg-warning-soft text-on-warning-soft border-warning/40'}`}>
                    {h.mode}
                  </span>
                </div>
                <p className="mt-1 text-text-muted">
                  Labels: <span className="font-mono text-text">{h.n_pos}</span> pos / <span className="font-mono text-text">{h.n_neg}</span> neg
                </p>
                {h.precision != null ? (
                  <p className="text-text-muted">
                    Precision: <strong className="text-text font-mono">{percent(h.precision)}</strong> · Coverage: <strong className="text-text font-mono">{percent(h.coverage)}</strong>
                  </p>
                ) : null}
                {h.needs_hint ? (
                  <p className="mt-1 text-[11px] text-warning font-medium">
                    {h.needs_hint}
                  </p>
                ) : null}
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {triage.last_trained_at ? (
        <p className="mt-2 text-xs text-text-muted font-mono">
          Last model training: {triage.last_trained_at} · Labels: {triage.label_counts?.human ?? 0} human, {triage.label_counts?.verified ?? 0} verified, {triage.label_counts?.weak ?? 0} weak
        </p>
      ) : null}

      {Object.keys(triage.by_level).length > 0 ? (
        <p className="mt-2 text-xs text-text-muted">
          By level: {Object.entries(triage.by_level).map(([level, count]) => `${level.replace('_', ' ')} ${count}`).join(' · ')}
        </p>
      ) : null}
    </section>
  )
}

function TailoringSection() {
  const status = useTailoringStatus()
  if (!status.data) return null
  const data = status.data
  return (
    <section aria-label="Tailoring" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Resume tailoring</h2>
      <ul className="grid gap-2 md:grid-cols-2 text-text">
        <li>
          <StatusDot ok={Boolean(data.engine)} label={data.engine ? `LaTeX engine: ${data.engine}` : 'No LaTeX engine (the .tex is written, the PDF is not compiled)'} />
        </li>
        <li className="text-xs text-text-muted">
          <span className="font-mono text-text">{data.runs_today}</span> run(s) today · <span className="font-mono text-text">${data.usd_today.toFixed(4)}</span> today · <span className="font-mono text-text">${data.usd_month.toFixed(4)}</span> this month
        </li>
        <li className="text-xs text-text-muted">
          Validator rejected <span className="font-mono text-text">{data.validator_rejections}</span> of <span className="font-mono text-text">{data.llm_runs}</span> model plan(s) ({Math.round(data.validator_failure_rate * 100)}%)
        </li>
        <li className="text-xs text-text-muted"><span className="font-mono text-text">{data.failed}</span> failed run(s)</li>
      </ul>
    </section>
  )
}

function ReadinessSection({ readiness }: { readiness?: ReadinessChecklist | null }) {
  if (!readiness) return null
  const items = [
    readiness.key_set,
    readiness.resume_validated,
    readiness.facts_ticked,
    readiness.profile_complete,
    readiness.sources_chosen,
    readiness.first_ingest_done,
    readiness.first_match_done,
  ].filter(Boolean)

  const passedCount = items.filter((i) => i.passed).length

  return (
    <section aria-label="Readiness Checklist" className="rounded-xl border border-border bg-surface p-4 shadow-xs text-text">
      <div className="flex items-center justify-between mb-3 border-b border-border pb-2.5">
        <h2 className="text-xs font-semibold tracking-wide uppercase text-text-muted">
          Setup Readiness Checklist ({passedCount}/{items.length} Ready)
        </h2>
        <span className={`text-xs px-2.5 py-0.5 rounded-full font-semibold border ${readiness.ready ? 'bg-success-soft text-on-success-soft border-success/40' : 'bg-warning-soft text-on-warning-soft border-warning/40'}`}>
          {readiness.ready ? 'All Systems Ready' : 'Setup Incomplete'}
        </span>
      </div>
      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((item) => (
          <div key={item.id} className="flex items-start gap-2.5 p-2.5 rounded-lg border border-border bg-surface-raised/40">
            <span className={`mt-0.5 size-4 rounded-full flex items-center justify-center text-[10px] font-bold shrink-0 ${item.passed ? 'bg-success text-on-success' : 'bg-warning text-on-warning'}`}>
              {item.passed ? '✓' : '!'}
            </span>
            <div className="flex-1 min-w-0">
              <div className="flex items-center justify-between gap-1">
                <span className="text-xs font-semibold text-text truncate">{item.label}</span>
                <NavLink to={item.link} className="text-[11px] text-accent hover:underline shrink-0 font-medium">
                  Configure →
                </NavLink>
              </div>
              <p className="text-[11px] text-text-muted mt-0.5 line-clamp-2">{item.guidance}</p>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

function SystemCheckSection() {
  const [data, setData] = useState<DoctorResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const runCheck = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await requestJson<DoctorResult>('/api/health/doctor')
      setData(res)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'System check failed')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void runCheck()
  }, [runCheck])

  return (
    <section aria-label="System check" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-text-muted">System check (Jobhunt Doctor)</h2>
        <button
          type="button"
          onClick={() => void runCheck()}
          disabled={loading}
          className="rounded-md border border-border bg-surface px-3 py-1 text-xs font-medium text-text hover:bg-surface-raised disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
        >
          {loading ? 'Checking...' : 'Re-run check'}
        </button>
      </div>

      {loading && !data ? <p className="text-xs text-text-muted">Running diagnostic checks...</p> : null}
      {error ? <p className="text-xs text-on-danger-soft font-medium">Error: {error}</p> : null}

      {data ? (
        <div className="space-y-2">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {data.checks.map((chk) => {
              const tone = chk.status === 'pass' ? 'emerald' : chk.status === 'warn' ? 'amber' : 'rose'
              return (
                <div key={chk.id} className="min-w-0 rounded-lg border border-border bg-surface-raised/30 p-2.5">
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-semibold text-xs text-text">{chk.name}</span>
                    <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                      tone === 'emerald' ? 'bg-success-soft text-on-success-soft border-success/40' :
                      tone === 'amber' ? 'bg-warning-soft text-on-warning-soft border-warning/40' :
                      'bg-danger-soft text-on-danger-soft border-danger/40'
                    }`}>
                      {chk.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-text-muted truncate" title={chk.message}>{chk.message}</p>
                  {chk.hint ? <p className="mt-1 text-[11px] text-warning font-mono break-words">{chk.hint}</p> : null}
                </div>
              )
            })}
          </div>
        </div>
      ) : null}
    </section>
  )
}

function HealthBody({ health, onRefetch }: { health: Health; onRefetch?: () => void }) {
  const enabledSources = health.sources.filter((source) => source.enabled || !source.never_run)
  const trackedTotal = Object.values(health.applications_by_stage).reduce((sum, count) => sum + count, 0)
  const billing = health.gemini_billing
  const showBillingBanner = Boolean(billing && (billing.recent_error_24h || billing.status !== 'ok'))
  const [recheckBusy, setRecheckBusy] = useState(false)
  const [recheckFeedback, setRecheckFeedback] = useState<{ ok: boolean; message: string; detail?: string | null } | null>(null)

  const handleRecheckBilling = async () => {
    setRecheckBusy(true)
    setRecheckFeedback(null)
    try {
      const res = await requestJson<{ ok: boolean; message: string; detail?: string | null }>('/api/settings/gemini-billing/recheck', {
        method: 'POST',
        body: '{}',
      })
      setRecheckFeedback({ ok: res.ok, message: res.message, detail: res.detail })
      onRefetch?.()
    } catch (err: unknown) {
      setRecheckFeedback({ ok: false, message: err instanceof Error ? err.message : 'Billing re-check failed.' })
    } finally {
      setRecheckBusy(false)
    }
  }

  return (
    <div className="min-w-0 space-y-6">
      {showBillingBanner && billing ? (
        <div
          role="alert"
          data-testid="gemini-billing-banner"
          className={`rounded-xl border px-4 py-3 text-sm shadow-xs ${
            billing.status === 'billing'
              ? 'border-danger/50 bg-danger-soft text-on-danger-soft'
              : 'border-warning/50 bg-warning-soft text-on-warning-soft'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">
              Gemini API: {billing.label}
              {billing.recent_error_24h && billing.recent_code ? ` (HTTP ${billing.recent_code} in last 24h)` : ''}
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => void handleRecheckBilling()}
                disabled={recheckBusy}
                className="rounded-md border border-current/30 bg-surface px-2.5 py-1 text-xs font-semibold text-text hover:bg-surface-raised disabled:opacity-50 cursor-pointer transition-colors"
              >
                {recheckBusy ? 'Checking…' : 'Re-check Gemini billing now'}
              </button>
              <Link to="/settings?tab=gemini" className="text-xs font-semibold underline hover:opacity-80">
                Settings &gt; Gemini →
              </Link>
            </div>
          </div>
          <p className="mt-1 text-xs">{billing.message}</p>
          {billing.detail ? (
            <p className="mt-1 text-xs font-mono opacity-90 break-words">Google message: {billing.detail}</p>
          ) : null}
          {recheckFeedback ? (
            <p className="mt-1.5 text-xs font-medium">
              {recheckFeedback.ok ? '✓' : '✕'} {recheckFeedback.message}
              {recheckFeedback.detail ? ` (${recheckFeedback.detail})` : ''}
            </p>
          ) : null}
        </div>
      ) : null}

      {health.build?.stale ? (
        <div role="alert" data-testid="stale-build-banner" className="rounded-xl border border-danger/50 bg-danger-soft px-4 py-3 text-sm text-on-danger-soft shadow-xs">
          <p className="font-semibold">The app is running old code: restart it</p>
          <p className="mt-1 text-xs font-mono">
            Running commit {health.build.running_commit ?? 'unknown'} (v{health.build.version}, started {timeAgo(health.build.started_at)}) · On disk: {health.build.disk_commit ?? 'unknown'}
          </p>
          <p className="mt-1 text-xs">{health.build.restart_hint}</p>
        </div>
      ) : null}

      <ReadinessSection readiness={health.readiness} />

      <SystemCheckSection />

      {health.warnings.length === 0 ? (
        <p role="status" className="rounded-xl border border-success/50 bg-success-soft px-4 py-3 text-sm font-medium text-on-success-soft shadow-xs">
          Everything looks healthy: sources are fresh and the configuration is complete.
        </p>
      ) : (
        <ul aria-label="Warnings" className="space-y-2">
          {health.warnings.map((warning, index) => (
            <li key={`${warning.code}-${index}`} role="alert" className="rounded-xl border border-warning/50 bg-warning-soft px-4 py-3 text-sm text-on-warning-soft shadow-xs">
              <p className="font-semibold">{warning.message}</p>
              {WARNING_HINTS[warning.code] ? <p className="mt-0.5 text-xs opacity-90">{WARNING_HINTS[warning.code]}</p> : null}
            </li>
          ))}
        </ul>
      )}

      <section aria-label="Totals" className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Tile label="Open jobs" value={health.jobs_open.toLocaleString()} />
        <Tile label="Closed jobs" value={health.jobs_closed.toLocaleString()} />
        <Tile label="Boards active" value={health.companies_active.toLocaleString()} />
        <Tile label="Boards unverified" value={health.companies_unverified.toLocaleString()} hint="probed nightly" />
        <Tile label="Boards inactive" value={health.companies_inactive.toLocaleString()} />
        <Tile
          label="Tracked"
          value={trackedTotal}
          hint={STAGES.filter((stage) => health.applications_by_stage[stage]).map((stage) => `${health.applications_by_stage[stage]} ${STAGE_LABELS[stage].toLowerCase()}`).join(' · ') || undefined}
        />
      </section>

      {health.last_morning_check ? (
        <section aria-label="Morning check" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs" data-testid="morning-check-card">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Last morning check</h2>
          <pre className="max-h-64 overflow-auto rounded-lg border border-border bg-surface-raised/40 p-3 font-mono text-xs text-text whitespace-pre-wrap">
            {health.last_morning_check}
          </pre>
        </section>
      ) : null}

      {health.schedule ? <ScheduleSection schedule={health.schedule} /> : null}
      {health.matching ? <MatchingSection matching={health.matching} /> : null}
      {health.freshness ? <FreshnessSection data={health.freshness} /> : null}
      {health.triage ? <TriageSection triage={health.triage} /> : null}
      <TailoringSection />
      <SkillGapsSection />
      <LearningSection />
      <CompanyRulesSection />

      <section aria-label="Sources" className="min-w-0">
        <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Sources</h2>
        <div className="w-full overflow-x-auto rounded-xl border border-border bg-surface px-4 shadow-xs">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="border-b border-border">
              <tr className="text-xs uppercase tracking-wide text-text-muted">
                <th className="py-2.5 pr-3 font-semibold">Source</th>
                <th className="py-2.5 pr-3 font-semibold">Status</th>
                <th className="py-2.5 pr-3 font-semibold">Last success</th>
                <th className="py-2.5 pr-3 font-semibold">Last run</th>
                <th className="py-2.5 font-semibold">Errors</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {enabledSources.map((source) => (
                <SourceRow key={source.source} source={source} />
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2">
        <section aria-label="Gmail" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Gmail alerts</h2>
          <ul className="space-y-1.5">
            <li>
              <StatusDot ok={health.gmail.credentials_file_exists} label={health.gmail.credentials_file_exists ? 'credentials.json present' : 'credentials.json missing'} />
            </li>
            <li>
              <StatusDot ok={health.gmail.token_file_exists} label={health.gmail.token_file_exists ? 'token.json present' : 'token.json missing (run gmail-auth)'} />
            </li>
            <li>
              <StatusDot
                ok={health.gmail.read_only_scope}
                label={health.gmail.read_only_scope ? 'read-only scope (gmail.readonly)' : health.gmail.token_file_exists ? 'unexpected scopes on token' : 'no token to check'}
              />
            </li>
            {health.gmail.account_configured ? <li className="text-xs text-text-muted font-mono">Mailbox: {health.gmail.account_configured}</li> : null}
          </ul>
          <p className="mt-3 text-xs text-text-muted">Checked from local files only; Google is not contacted.</p>
        </section>

        <section aria-label="Configuration" className="rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Configuration</h2>
          <ul className="space-y-1.5">
            <li>
              <StatusDot ok={health.user_agent_contact_set} label={health.user_agent_contact_set ? 'user_agent_contact is set' : 'user_agent_contact is empty'} />
            </li>
            <li className="text-xs text-text-muted font-mono">Database schema version {health.schema_version}</li>
            {health.build ? (
              <li className="text-xs text-text-muted font-mono" data-testid="running-build-info">
                Build {health.build.version} · running {health.build.running_commit ?? 'unknown'} · on disk{' '}
                {health.build.disk_commit ?? 'unknown'} · started {timeAgo(health.build.started_at)}
              </li>
            ) : null}
            <li className="text-xs text-text-muted space-y-1.5" data-testid="gemini-billing-status">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <StatusDot
                  ok={!health.gemini_billing || health.gemini_billing.status === 'ok'}
                  label={`Gemini billing: ${health.gemini_billing?.label ?? 'OK'}`}
                />
                <button
                  type="button"
                  onClick={() => void handleRecheckBilling()}
                  disabled={recheckBusy}
                  className="rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-raised disabled:opacity-50 cursor-pointer shadow-xs transition-colors"
                >
                  {recheckBusy ? 'Checking…' : 'Re-check Gemini billing now'}
                </button>
              </div>
              {health.gemini_billing?.detail && health.gemini_billing.status !== 'ok' ? (
                <p className="font-mono text-[11px] break-words">Google message: {health.gemini_billing.detail}</p>
              ) : null}
              {recheckFeedback && !showBillingBanner ? (
                <p className={`text-xs font-medium ${recheckFeedback.ok ? 'text-success' : 'text-on-danger-soft'}`}>
                  {recheckFeedback.ok ? '✓' : '✕'} {recheckFeedback.message}
                  {recheckFeedback.detail ? ` (${recheckFeedback.detail})` : ''}
                </p>
              ) : null}
            </li>
            <li className="text-xs text-text-muted font-mono">Report generated {timeAgo(health.generated_at)}</li>
          </ul>
        </section>
      </div>
    </div>
  )
}

export function HealthPage() {
  const health = useHealth()
  return (
    <div className="min-w-0 space-y-4 text-text">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-text">Health</h1>
        <p className="text-xs text-text-muted mt-0.5">System diagnostics, source connection health, scheduler status, and company rules.</p>
      </div>
      {health.isPending ? <Spinner label="Checking" /> : null}
      {health.isError ? <ErrorState message={health.error.message} onRetry={() => void health.refetch()} /> : null}
      {health.data ? <HealthBody health={health.data} onRefetch={() => void health.refetch()} /> : null}
    </div>
  )
}

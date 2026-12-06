import type { FreshnessHealth } from '../api/types'
import { sourceLabel, timeAgo } from '../lib/format'
import { Chip } from './ui'

const BAND_LABELS: Record<string, string> = { fresh: 'fresh', aging: 'aging', unknown: 'age unknown', stale: 'stale' }

/** Health: age bands, what was auto-hidden (per source) and the per-source "closed / too old" reports with proposals. */
export function FreshnessSection({ data }: { data: FreshnessHealth }) {
  const proposals = data.source_reports.filter((report) => report.proposal)
  return (
    <section aria-label="Freshness" className="min-w-0 rounded-xl border border-border bg-surface p-4 text-sm text-text shadow-xs">
      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-text-muted">Freshness and closed jobs</h2>
      <p className="mb-2 text-xs text-text-muted">
        Fresh = posted {data.fresh_days} days ago or less, stale = older than {data.stale_after_days} days (config <code className="font-mono bg-surface-raised border border-border px-1 py-0.5 rounded">freshness:</code>). Stale and closed jobs
        move to the <strong>Auto-hidden</strong> tab with a one-click Restore; nothing is deleted.
        {data.last_check ? ` Last "still open?" check: ${timeAgo(data.last_check)}.` : ' No "still open?" check has run yet.'}
      </p>
      <p className="mb-3 text-xs text-text" data-testid="auto-hidden-line">
        <strong className="tabular-nums font-mono">{data.auto_hidden_total.toLocaleString()}</strong> auto-hidden
        {data.auto_hidden_by_source.length > 0 ? (
          <>
            {' '}
            by source:{' '}
            {data.auto_hidden_by_source.map((item, index) => (
              <span key={item.value}>
                {index > 0 ? ', ' : ''}
                {sourceLabel(item.value)} <span className="tabular-nums font-mono font-medium">{item.count.toLocaleString()}</span>
              </span>
            ))}
            .
          </>
        ) : null}
        {data.auto_hidden_by_reason.length > 0
          ? ` (${data.auto_hidden_by_reason.map((item) => `${item.value === 'auto_stale' ? 'too old' : 'closed'}: ${item.count.toLocaleString()}`).join(', ')})`
          : ''}
      </p>
      {data.bands.length > 0 ? (
        <p className="mb-3 flex flex-wrap items-center gap-1.5 text-xs text-text">
          Open jobs by age:
          {data.bands.map((band) => (
            <Chip key={band.value}>
              {BAND_LABELS[band.value] ?? band.value} {band.count.toLocaleString()}
            </Chip>
          ))}
        </p>
      ) : null}

      <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-text-muted">Closed / too old reports per source</h3>
      {data.source_reports.length === 0 ? (
        <p className="text-xs text-text-muted">No reports yet. Use “Not applying → Closed or no longer available / Too old” on a job.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border bg-surface">
          <table className="w-full text-left text-xs" aria-label="Source reports">
            <thead className="bg-surface-raised text-text-muted border-b border-border font-semibold">
              <tr>
                <th className="py-2 px-3">Source</th>
                <th className="py-2 px-3">Closed</th>
                <th className="py-2 px-3">Too old</th>
                <th className="py-2 px-3">Shown</th>
                <th className="py-2 px-3">Auto-hidden</th>
                <th className="py-2 px-3">Stale after</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {data.source_reports.map((report) => (
                <tr key={report.source} className="hover:bg-surface-raised/40 transition-colors" data-source-report={report.source}>
                  <th scope="row" className="py-2 px-3 font-semibold text-text">
                    {sourceLabel(report.source)}
                  </th>
                  <td className="py-2 px-3 tabular-nums font-mono">{report.reported_closed}</td>
                  <td className="py-2 px-3 tabular-nums font-mono">{report.reported_too_old}</td>
                  <td className="py-2 px-3 tabular-nums font-mono">{report.shown.toLocaleString()}</td>
                  <td className="py-2 px-3 tabular-nums font-mono">{report.auto_hidden.toLocaleString()}</td>
                  <td className="py-2 px-3 tabular-nums font-mono">{report.current_stale_after_days} days</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {proposals.length > 0 ? (
        <ul aria-label="Proposals" className="mt-3 space-y-1 rounded-lg border border-warning/40 bg-warning-soft p-3 text-xs text-on-warning-soft">
          {proposals.map((report) => (
            <li key={report.source} className="font-medium">Proposal: {report.proposal}</li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

import { useState } from 'react'
import { useRunMissedTasks } from '../api/hooks'
import type { ScheduleHealth } from '../api/types'
import { formatDate, timeAgo } from '../lib/format'

function statusTone(status: string | null): string {
  if (status === 'ok') return 'text-success font-semibold'
  if (status === 'failed' || status === 'timeout') return 'text-on-danger-soft font-semibold'
  return 'text-text-muted'
}

/** Scheduled tasks: last run, status, duration, next run, and a warning when more than 2 runs were missed. */
export function ScheduleSection({ schedule }: { schedule: ScheduleHealth }) {
  const backendName = schedule.backend || 'windows_task_scheduler'
  const missedList = schedule.missed_runs || []
  const runMissed = useRunMissedTasks()
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [catchupMessage, setCatchupMessage] = useState<string | null>(null)

  const handleConfirmCatchup = () => {
    setConfirmOpen(false)
    setCatchupMessage(null)
    runMissed.mutate(undefined, {
      onSuccess: (res) => setCatchupMessage(res.reason || (res.started ? 'Catch-up started.' : 'No missed tasks to run.')),
      onError: (err) => setCatchupMessage(err instanceof Error ? err.message : 'Failed to start catch-up.'),
    })
  }

  return (
    <section aria-label="Scheduled tasks" className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Scheduled tasks</h2>
        <div className="flex items-center gap-2">
          {missedList.length > 0 ? (
            confirmOpen ? (
              <span className="inline-flex items-center gap-1.5 rounded-md border border-warning/40 bg-warning-soft px-2 py-1 text-xs text-on-warning-soft">
                <span>Run missed non-paid tasks now?</span>
                <button
                  type="button"
                  onClick={handleConfirmCatchup}
                  className="rounded bg-accent px-2 py-0.5 font-semibold text-on-accent hover:opacity-90 cursor-pointer"
                >
                  Confirm
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmOpen(false)}
                  className="rounded border border-border bg-surface px-2 py-0.5 font-medium text-text hover:bg-surface-raised cursor-pointer"
                >
                  Cancel
                </button>
              </span>
            ) : (
              <button
                type="button"
                disabled={runMissed.isPending}
                onClick={() => setConfirmOpen(true)}
                className="rounded-md border border-border bg-surface-raised px-3 py-1 text-xs font-medium text-text hover:bg-surface-raised/80 disabled:opacity-50 cursor-pointer shadow-xs"
              >
                {runMissed.isPending ? 'Starting…' : 'Run missed tasks now'}
              </button>
            )
          ) : null}
          <span className="rounded-md border border-border bg-surface-raised px-2 py-0.5 text-xs text-text">
            Backend: <code className="font-mono font-medium">{backendName}</code>
          </span>
        </div>
      </div>
      {catchupMessage ? (
        <p className="rounded-lg border border-border bg-surface-raised/40 px-3 py-2 text-xs text-text" role="status">
          {catchupMessage}
        </p>
      ) : null}
      {missedList.length > 0 ? (
        <div role="alert" className="rounded-xl border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-on-warning-soft shadow-xs">
          <p className="font-semibold text-warning">Missed runs detected ({missedList.length}):</p>
          <ul className="mt-1 list-inside list-disc text-xs space-y-0.5">
            {missedList.map((m) => (
              <li key={m.task}>{m.name}: {m.missed_runs} missed run(s)</li>
            ))}
          </ul>
        </div>
      ) : null}
      {schedule.gmail_auth_expired ? (
        <div role="alert" className="rounded-xl border border-danger/40 bg-danger-soft px-4 py-3 text-sm text-on-danger-soft shadow-xs">
          <p className="font-semibold text-on-danger-soft">
            {schedule.gmail_message || "Gmail authorization expired. Run `jobhunt gmail-auth` (see SETUP.md; projects in Google's Testing mode get 7-day tokens)"}
          </p>
          {schedule.gmail_auth_reason ? <p className="mt-1 text-xs">Reason: {schedule.gmail_auth_reason}</p> : null}
          <p className="mt-1.5 text-xs">
            Re-authorize with: <code className="rounded bg-surface px-1.5 py-0.5 font-mono border border-border">{schedule.gmail_reauth_command}</code>
          </p>
        </div>
      ) : null}
      <div className="w-full overflow-x-auto rounded-xl border border-border bg-surface shadow-xs">
        <table className="w-full min-w-[760px] text-left text-sm">
          <thead className="bg-surface-raised border-b border-border">
            <tr className="text-xs uppercase tracking-wide text-text-muted font-semibold">
              <th className="py-2.5 px-4 font-semibold">Task</th>
              <th className="py-2.5 px-4 font-semibold">Last run</th>
              <th className="py-2.5 px-4 font-semibold">Status</th>
              <th className="py-2.5 px-4 font-semibold">Duration</th>
              <th className="py-2.5 px-4 font-semibold">Next run</th>
              <th className="py-2.5 px-4 font-semibold">Missed</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-subtle">
            {schedule.tasks.map((task) => (
              <tr key={task.task} className="align-top hover:bg-surface-raised/40 transition-colors" data-missed={task.missed_warning}>
                <td className="py-2.5 px-4">
                  <span className="font-semibold text-text">{task.name}</span>
                  <span className="block text-xs text-text-muted font-mono">{task.schedule}</span>
                </td>
                <td className="py-2.5 px-4 text-text">{task.last_run_at ? timeAgo(task.last_run_at) : 'never'}</td>
                <td className={`py-2.5 px-4 ${statusTone(task.last_status)}`}>
                  {task.last_status ?? '-'}
                  {task.last_detail ? <span className="block text-xs text-text-muted">{task.last_detail}</span> : null}
                </td>
                <td className="py-2.5 px-4 tabular-nums font-mono text-text">
                  {task.last_duration_seconds !== null ? `${Math.round(task.last_duration_seconds)} s` : '-'}
                </td>
                <td className="py-2.5 px-4 text-text font-mono text-xs">{task.next_run_at ? formatDate(task.next_run_at) + ' ' + task.next_run_at.slice(11, 16) + ' UTC' : '-'}</td>
                <td className="py-2.5 px-4">
                  {task.skipped_reason ? (
                    <span className="text-xs text-text-muted">skipped</span>
                  ) : task.missed_warning ? (
                    <span role="alert" className="rounded-full bg-danger-soft border border-danger/40 px-2 py-0.5 text-xs font-semibold text-on-danger-soft">
                      missed {task.missed_runs}
                    </span>
                  ) : (
                    <span className="text-xs text-text-muted font-mono">{task.missed_runs}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

import React, { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useLabelAuditItem, useTriageAudit, useUndoAuditItem } from '../api/hooks'
import type { AuditItem } from '../api/types'
import { HelpDialog } from '../components/ui'

const CUE_REGEX =
  /\b(\d+\+?\s*(?:-\s*\d+\+?\s*)?(?:years?|yrs?)|US only|United States only|USA only|remote in US|remote - US|must reside in the US|must be based in the US|North America only|India|Bangalore|Bengaluru|Hyderabad|Pune|Mumbai|Delhi|Noida|Gurgaon|intern|internship|graduate|new grad|entry level|junior|associate|senior|lead|principal|staff|director|avp|vp)\b/gi

function renderHighlightedSnippet(snippet: string): React.ReactNode {
  if (!snippet) return <span className="italic text-text-muted">No snippet text</span>
  const parts: React.ReactNode[] = []
  let lastIndex = 0
  let match: RegExpExecArray | null

  CUE_REGEX.lastIndex = 0
  while ((match = CUE_REGEX.exec(snippet)) !== null) {
    if (match.index > lastIndex) {
      parts.push(snippet.slice(lastIndex, match.index))
    }
    parts.push(
      <mark
        key={match.index}
        className="rounded-sm bg-warning-soft px-1 font-semibold text-on-warning-soft border border-warning/40"
      >
        {match[0]}
      </mark>
    )
    lastIndex = match.index + match[0].length
  }
  if (lastIndex < snippet.length) {
    parts.push(snippet.slice(lastIndex))
  }
  return <>{parts}</>
}

const AUDIT_SHORTCUTS = [
  { key: '1', description: 'Vote Local Right' },
  { key: '2', description: 'Vote Gemini Right' },
  { key: '3', description: 'Vote Both Wrong' },
  { key: '4', description: 'Vote Unsure' },
  { key: '5', description: 'Vote Both Right' },
  { key: '←', description: 'Previous item' },
  { key: '→', description: 'Next item / Skip' },
  { key: 'u', description: 'Undo verdict on current/previous item' },
  { key: '?', description: 'Open keyboard shortcuts help' },
]

export function TriageAuditPage() {
  const { data: auditState, isLoading, error } = useTriageAudit()
  const labelMutation = useLabelAuditItem()
  const undoMutation = useUndoAuditItem()

  const [currentIndex, setCurrentIndex] = useState<number | null>(null)
  const [noteText, setNoteText] = useState('')
  const [helpOpen, setHelpOpen] = useState(false)

  // Sync index once loaded
  useEffect(() => {
    if (auditState && currentIndex === null) {
      setCurrentIndex(auditState.current_index)
    }
  }, [auditState, currentIndex])

  const items = auditState?.items ?? []
  const activeIndex = currentIndex ?? 0
  const currentItem: AuditItem | undefined = items[activeIndex]

  // Clear note input when moving to a new item, or populate with existing note
  useEffect(() => {
    if (currentItem) {
      setNoteText(currentItem.my_note || '')
    }
  }, [currentItem])

  const handleVote = (verdict: string) => {
    if (!currentItem) return
    labelMutation.mutate({
      jobId: currentItem.job_id,
      myVerdict: verdict,
      myNote: noteText.trim(),
    })
    if (activeIndex < items.length - 1) {
      setCurrentIndex(activeIndex + 1)
    }
  }

  const handleUndo = () => {
    if (!currentItem) return
    if (currentItem.my_verdict) {
      undoMutation.mutate(currentItem.job_id)
    } else if (activeIndex > 0) {
      const prevItem = items[activeIndex - 1]
      setCurrentIndex(activeIndex - 1)
      if (prevItem?.my_verdict) {
        undoMutation.mutate(prevItem.job_id)
      }
    }
  }

  const handlePrev = () => {
    if (activeIndex > 0) {
      setCurrentIndex(activeIndex - 1)
    }
  }

  const handleNext = () => {
    if (activeIndex < items.length - 1) {
      setCurrentIndex(activeIndex + 1)
    }
  }

  // Keyboard shortcut listener
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      // Ignore if user is currently focused on an input or textarea
      const tag = (e.target as HTMLElement)?.tagName?.toLowerCase()
      if (tag === 'input' || tag === 'textarea') return

      if (e.key === '?') {
        e.preventDefault()
        setHelpOpen((prev) => !prev)
      } else if (e.key === '1') {
        e.preventDefault()
        handleVote('local_right')
      } else if (e.key === '2') {
        e.preventDefault()
        handleVote('gemini_right')
      } else if (e.key === '3') {
        e.preventDefault()
        handleVote('both_wrong')
      } else if (e.key === '4') {
        e.preventDefault()
        handleVote('unsure')
      } else if (e.key === '5') {
        e.preventDefault()
        handleVote('both_right')
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault()
        handlePrev()
      } else if (e.key === 'ArrowRight') {
        e.preventDefault()
        handleNext()
      } else if (e.key.toLowerCase() === 'u') {
        e.preventDefault()
        handleUndo()
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  })

  const progressPct = useMemo(() => {
    if (!auditState || auditState.total_items === 0) return 0
    return Math.round((auditState.answered_count / auditState.total_items) * 100)
  }, [auditState])

  if (isLoading) {
    return (
      <div className="mx-auto max-w-4xl p-6 text-text-muted">
        Loading triage audit data...
      </div>
    )
  }

  if (error || !auditState) {
    return (
      <div className="mx-auto max-w-4xl p-6 text-on-danger-soft font-medium">
        Failed to load audit items: {String(error)}
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-4 py-6 text-text">
      {/* Top Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight text-text">
              Triage Audit Review
            </h1>
            <span className="rounded-md bg-accent-soft px-2 py-0.5 text-xs font-semibold text-on-accent-soft border border-accent/30">
              Clicks instead of CSV
            </span>
          </div>
          <p className="mt-1 text-xs text-text-muted">
            Review LLM triage classification decisions against human labels to calibrate accuracy and acting rules.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setHelpOpen(true)}
            className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs font-semibold text-text hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
            title="Keyboard shortcuts (?)"
            aria-label="Keyboard shortcuts"
          >
            ?
          </button>
          <Link
            to="/health"
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text shadow-xs hover:bg-surface-raised cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            ← Back to Health
          </Link>
          <Link
            to="/settings"
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text shadow-xs hover:bg-surface-raised cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            Settings
          </Link>
        </div>
      </div>

      {/* Progress & Overview Bar */}
      <div className="rounded-xl border border-border bg-surface p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <div className="font-semibold text-text">
            Row {activeIndex + 1} of {auditState.total_items}
          </div>
          <div className="text-xs text-text-muted">
            <span className="font-mono">{auditState.answered_count}</span> answered ({progressPct}%) ·{' '}
            <span className="text-success font-semibold font-mono">
              Gemini acc: {(auditState.gemini_accuracy * 100).toFixed(1)}% [
              {(auditState.gemini_ci[0] * 100).toFixed(0)}%–{(auditState.gemini_ci[1] * 100).toFixed(0)}%]
            </span>{' '}
            ·{' '}
            <span className="text-accent font-semibold font-mono">
              Local acc: {(auditState.local_accuracy * 100).toFixed(1)}% [
              {(auditState.local_ci[0] * 100).toFixed(0)}%–{(auditState.local_ci[1] * 100).toFixed(0)}%]
            </span>
          </div>
        </div>
        <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-surface-raised border border-border-subtle">
          <div
            className="h-full bg-accent transition-all duration-300 rounded-full"
            style={{ width: `${progressPct}%` }}
          />
        </div>
      </div>

      {/* Active Item Card */}
      {currentItem ? (
        <div className="space-y-4 rounded-xl border border-border bg-surface p-6 shadow-xs text-text">
          {/* Item Meta */}
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-semibold uppercase tracking-wider text-text-muted">
                  {currentItem.company}
                </span>
                <span className="rounded-md bg-surface-raised border border-border-subtle px-1.5 py-0.5 text-[11px] font-mono text-text-muted">
                  via {currentItem.source}
                </span>
                <span className="rounded-md bg-info-soft border border-info/40 px-1.5 py-0.5 text-[11px] font-semibold text-on-info-soft">
                  {currentItem.category}
                </span>
                {currentItem.my_verdict && (
                  <span className="rounded-md bg-success-soft border border-success/40 px-2 py-0.5 text-[11px] font-semibold text-on-success-soft">
                    Labeled: {currentItem.my_verdict}
                  </span>
                )}
              </div>
              <h2 className="mt-1 text-lg font-bold text-text">
                {currentItem.title}
              </h2>
            </div>
            <a
              href={`/jobs?q=${encodeURIComponent(currentItem.company)}`}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
            >
              Open in Jobs ↗
            </a>
          </div>

          {/* Snippet with Highlighted Cues */}
          <div className="rounded-xl border border-border bg-surface-raised/40 p-4">
            <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-text-muted">
              Posting Snippet (cue words highlighted)
            </div>
            <p className="text-sm leading-relaxed text-text">
              {renderHighlightedSnippet(currentItem.snippet)}
            </p>
          </div>

          {/* Model Verdicts Comparison */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {/* Gemini */}
            <div className="rounded-xl border border-success/40 bg-success-soft/30 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-success">
                  Gemini (Teacher)
                </span>
                <span className="rounded-md bg-success-soft border border-success/40 px-2 py-0.5 text-xs font-semibold text-on-success-soft">
                  {currentItem.gemini_verdict}
                </span>
              </div>
              <div className="mt-2 text-xs italic text-text">
                &ldquo;{currentItem.gemini_quote || 'No quote provided'}&rdquo;
              </div>
            </div>

            {/* Local LLM */}
            <div className="rounded-xl border border-info/40 bg-info-soft/30 p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-info">
                  Local LLM (Student)
                </span>
                <span className="rounded-md bg-info-soft border border-info/40 px-2 py-0.5 text-xs font-semibold text-on-info-soft">
                  {currentItem.local_verdict}
                </span>
              </div>
              <div className="mt-2 text-xs italic text-text">
                &ldquo;{currentItem.local_quote || 'No quote provided'}&rdquo;
              </div>
            </div>
          </div>

          {/* Deterministic Hint (Rule of Thumb) */}
          {currentItem.deterministic_hint && (
            <div className="flex items-start gap-2.5 rounded-xl border border-warning/40 bg-warning-soft p-3.5 text-xs text-on-warning-soft shadow-xs">
              <span className="text-base leading-none">💡</span>
              <div>
                <strong className="font-semibold">Deterministic hint (never auto-applied):</strong>{' '}
                {currentItem.deterministic_hint}
              </div>
            </div>
          )}

          {/* Optional Note */}
          <div>
            <label
              htmlFor="audit-note"
              className="block text-xs font-semibold uppercase tracking-wider text-text-muted mb-1"
            >
              Optional Note / Rationale
            </label>
            <input
              id="audit-note"
              type="text"
              placeholder="e.g. Explicit 5+ years requirement in requirements list..."
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              className="w-full rounded-md border border-border bg-surface px-3 py-1.5 text-sm text-text placeholder:text-text-muted shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
            />
          </div>

          {/* Buttons: 1-5 Verdicts */}
          <div className="border-t border-border pt-4">
            <div className="mb-2 text-xs font-semibold text-text-muted">
              Record Verdict (Press 1–5 or click button):
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
              <button
                type="button"
                onClick={() => handleVote('local_right')}
                className={`flex flex-col items-center justify-center rounded-xl border p-2.5 text-center transition-all cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  currentItem.my_verdict === 'local_right'
                    ? 'border-accent bg-accent-soft text-on-accent-soft font-bold'
                    : 'border-border bg-surface hover:bg-surface-raised text-text'
                }`}
              >
                <span className="rounded bg-accent/20 px-1.5 py-0.5 text-xs font-bold font-mono text-accent">
                  [1]
                </span>
                <span className="mt-1 text-xs font-medium">
                  Local Right
                </span>
              </button>

              <button
                type="button"
                onClick={() => handleVote('gemini_right')}
                className={`flex flex-col items-center justify-center rounded-xl border p-2.5 text-center transition-all cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  currentItem.my_verdict === 'gemini_right'
                    ? 'border-success bg-success-soft text-on-success-soft font-bold'
                    : 'border-border bg-surface hover:bg-surface-raised text-text'
                }`}
              >
                <span className="rounded bg-success/20 px-1.5 py-0.5 text-xs font-bold font-mono text-success">
                  [2]
                </span>
                <span className="mt-1 text-xs font-medium">
                  Gemini Right
                </span>
              </button>

              <button
                type="button"
                onClick={() => handleVote('both_wrong')}
                className={`flex flex-col items-center justify-center rounded-xl border p-2.5 text-center transition-all cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  currentItem.my_verdict === 'both_wrong'
                    ? 'border-danger bg-danger-soft text-on-danger-soft font-bold'
                    : 'border-border bg-surface hover:bg-surface-raised text-text'
                }`}
              >
                <span className="rounded bg-danger-soft px-1.5 py-0.5 text-xs font-bold font-mono text-on-danger-soft">
                  [3]
                </span>
                <span className="mt-1 text-xs font-medium">
                  Both Wrong
                </span>
              </button>

              <button
                type="button"
                onClick={() => handleVote('unsure')}
                className={`flex flex-col items-center justify-center rounded-xl border p-2.5 text-center transition-all cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  currentItem.my_verdict === 'unsure'
                    ? 'border-warning bg-warning-soft text-on-warning-soft font-bold'
                    : 'border-border bg-surface hover:bg-surface-raised text-text'
                }`}
              >
                <span className="rounded bg-warning-soft px-1.5 py-0.5 text-xs font-bold font-mono text-on-warning-soft">
                  [4]
                </span>
                <span className="mt-1 text-xs font-medium">
                  Unsure
                </span>
              </button>

              <button
                type="button"
                onClick={() => handleVote('both_right')}
                className={`flex flex-col items-center justify-center rounded-xl border p-2.5 text-center transition-all cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  currentItem.my_verdict === 'both_right'
                    ? 'border-info bg-info-soft text-on-info-soft font-bold'
                    : 'border-border bg-surface hover:bg-surface-raised text-text'
                }`}
              >
                <span className="rounded bg-info/20 px-1.5 py-0.5 text-xs font-bold font-mono text-info">
                  [5]
                </span>
                <span className="mt-1 text-xs font-medium">
                  Both Right
                </span>
              </button>
            </div>
          </div>

          {/* Navigation Controls: Back/Undo, Skip, Prev, Next */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handlePrev}
                disabled={activeIndex === 0}
                className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text disabled:opacity-40 hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Previous
              </button>
              <button
                type="button"
                onClick={handleUndo}
                className="rounded-md border border-danger/40 bg-danger-soft px-3 py-1.5 text-xs font-semibold text-on-danger-soft hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Undo Verdict [U]
              </button>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleNext}
                disabled={activeIndex >= items.length - 1}
                className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text disabled:opacity-40 hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Skip / Next →
              </button>
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-border bg-surface p-8 text-center text-text-muted">
          <p>No audit items found in evaluation file.</p>
        </div>
      )}

      {/* Acting Rules Section */}
      <div className="rounded-xl border border-border bg-surface p-6 shadow-xs text-text">
        <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">
          Acting Rules ({auditState.acting_rules.length})
        </h3>
        <p className="mt-1 text-xs text-text-muted">
          Calibrated acting rules derived from human audit verdicts. Updated immediately on every vote.
        </p>

        {auditState.acting_rules.length > 0 ? (
          <div className="mt-4 overflow-x-auto rounded-lg border border-border bg-surface">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-surface-raised text-text-muted">
                <tr>
                  <th className="px-3 py-2 font-semibold">Field</th>
                  <th className="px-3 py-2 font-semibold">Condition</th>
                  <th className="px-3 py-2 font-semibold">Target</th>
                  <th className="px-3 py-2 font-semibold">Weight</th>
                  <th className="px-3 py-2 font-semibold">Sample</th>
                  <th className="px-3 py-2 font-semibold">Precision</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle text-text">
                {auditState.acting_rules.map((rule, idx) => (
                  <tr key={idx} className="hover:bg-surface-raised/40 transition-colors">
                    <td className="px-3 py-2 font-mono font-semibold">{rule.field}</td>
                    <td className="px-3 py-2 font-mono">
                      {rule.operator} {rule.threshold}
                    </td>
                    <td className="px-3 py-2 font-mono">{rule.target_class}</td>
                    <td className="px-3 py-2 font-mono">{rule.weight}</td>
                    <td className="px-3 py-2 font-mono">{rule.sample_size ?? '—'}</td>
                    <td className="px-3 py-2 font-semibold font-mono">
                      {rule.precision != null ? `${(rule.precision * 100).toFixed(0)}%` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="mt-3 text-xs text-text-muted">
            No acting rules active yet. Vote on conflicting audit items to generate calibrating rules.
          </div>
        )}
      </div>

      <HelpDialog
        open={helpOpen}
        onClose={() => setHelpOpen(false)}
        title="Triage Audit Shortcuts"
        shortcuts={AUDIT_SHORTCUTS}
      />
    </div>
  )
}

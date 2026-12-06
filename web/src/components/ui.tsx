import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from 'react'
import type { JobSummary, Stage } from '../api/types'
import { STAGE_LABELS } from '../api/types'

// Semantic stage styles reaching WCAG AA in both light and dark themes
const STAGE_STYLES: Record<Stage, string> = {
  saved: 'bg-surface-raised text-text-muted border border-border',
  applied: 'bg-info-soft text-on-info-soft border border-info/40',
  oa_interview: 'bg-warning-soft text-on-warning-soft border border-warning/40',
  offer: 'bg-success-soft text-on-success-soft border border-success/40',
  rejected: 'bg-danger-soft text-on-danger-soft border border-danger/40',
}

export function StageBadge({ stage }: { stage: Stage }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold ${STAGE_STYLES[stage]}`}>
      {STAGE_LABELS[stage]}
    </span>
  )
}

export interface ChipProps extends HTMLAttributes<HTMLSpanElement> {
  children: ReactNode
  tone?: 'neutral' | 'brand' | 'accent' | 'warn' | 'warning' | 'danger' | 'success' | 'info'
  selected?: boolean
  onClick?: () => void
  disabled?: boolean
}

export function Chip({ children, tone = 'neutral', selected = false, onClick, disabled = false, className = '', ...rest }: ChipProps) {
  const tones = {
    neutral: 'bg-surface-raised text-text border border-border-subtle',
    brand: 'bg-accent-soft text-on-accent-soft border border-accent/40',
    accent: 'bg-accent-soft text-on-accent-soft border border-accent/40',
    warn: 'bg-warning-soft text-on-warning-soft border border-warning/40',
    warning: 'bg-warning-soft text-on-warning-soft border border-warning/40',
    danger: 'bg-danger-soft text-on-danger-soft border border-danger/40',
    success: 'bg-success-soft text-on-success-soft border border-success/40',
    info: 'bg-info-soft text-on-info-soft border border-info/40',
  }

  // Selected chip always uses accent-soft with visible border, high-contrast text and a checkmark
  const selectedStyle = 'bg-accent-soft text-on-accent-soft border-2 border-accent font-semibold shadow-xs'

  const interactiveStyle = onClick
    ? 'cursor-pointer hover:opacity-90 active:scale-[0.98] transition-all'
    : ''

  const disabledStyle = disabled ? 'opacity-50 cursor-not-allowed pointer-events-none' : ''

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-pressed={selected}
        className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring ${
          selected ? selectedStyle : tones[tone]
        } ${interactiveStyle} ${disabledStyle} ${className}`}
        {...(rest as any)}
      >
        {selected ? (
          <span aria-hidden="true" className="font-bold">
            ✓
          </span>
        ) : null}
        {children}
      </button>
    )
  }

  return (
    <span
      className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs ${
        selected ? selectedStyle : tones[tone]
      } ${className}`}
      {...rest}
    >
      {selected ? (
        <span aria-hidden="true" className="font-bold">
          ✓
        </span>
      ) : null}
      {children}
    </span>
  )
}

/** Unified Button Component */
export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost'
  size?: 'xs' | 'sm' | 'md'
  loading?: boolean
}

export function Button({
  children,
  variant = 'secondary',
  size = 'sm',
  loading = false,
  disabled,
  className = '',
  type = 'button',
  ...props
}: ButtonProps) {
  const base =
    'inline-flex items-center justify-center font-medium transition-colors rounded-md focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:outline-none disabled:opacity-50 disabled:cursor-not-allowed disabled:pointer-events-none cursor-pointer'

  const variants = {
    primary: 'bg-accent text-on-accent hover:opacity-90 active:scale-[0.99] font-semibold border border-transparent shadow-xs',
    secondary: 'bg-surface border border-border text-text hover:bg-surface-raised active:bg-surface-hover shadow-xs',
    danger: 'bg-danger text-on-danger hover:opacity-90 active:scale-[0.99] font-semibold border border-transparent shadow-xs',
    ghost: 'text-text-muted hover:text-text hover:bg-surface-raised active:bg-surface-hover border border-transparent',
  }

  const sizes = {
    xs: 'px-2 py-0.5 text-xs gap-1',
    sm: 'px-3 py-1.5 text-xs gap-1.5',
    md: 'px-4 py-2 text-sm gap-2',
  }

  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`${base} ${variants[variant]} ${sizes[size]} ${className}`}
      {...props}
    >
      {loading ? (
        <span className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden="true" />
      ) : null}
      {children}
    </button>
  )
}

/** Unified Card Component */
export function Card({
  children,
  className = '',
  as: Component = 'div',
  ...props
}: HTMLAttributes<HTMLDivElement> & { as?: any }) {
  return (
    <Component
      className={`rounded-xl border border-border bg-surface p-5 shadow-xs text-text ${className}`}
      {...props}
    >
      {children}
    </Component>
  )
}

/** A small amber dot shown next to a job when it carries a caution-level posting signal. */
export function CautionDot({ show }: { show?: boolean }) {
  if (!show) return null
  return (
    <span
      role="img"
      aria-label="Has a posting caution signal"
      title="Posting caution: open the job to see the facts"
      className="inline-block size-2 shrink-0 rounded-full bg-warning ring-2 ring-warning-soft"
    />
  )
}

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return (
    <span role="status" className="inline-flex items-center gap-2 text-sm text-text-muted">
      <span className="size-4 animate-spin rounded-full border-2 border-border border-t-accent" aria-hidden="true" />
      <span>{label}…</span>
    </span>
  )
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string
  children?: ReactNode
  action?: { label: string; onClick: () => void }
}) {
  return (
    <div className="rounded-xl border border-dashed border-border bg-surface-raised/40 px-6 py-10 text-center">
      <p className="font-semibold text-text">{title}</p>
      {children ? <div className="mt-1 text-sm text-text-muted max-w-md mx-auto">{children}</div> : null}
      {action ? (
        <div className="mt-4">
          <Button variant="secondary" onClick={action.onClick}>
            {action.label}
          </Button>
        </div>
      ) : null}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-danger/40 bg-danger-soft px-4 py-3 text-sm text-on-danger-soft shadow-xs"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-on-danger-soft">Something went wrong</p>
          <p className="mt-1 break-words text-xs">{message}</p>
          <p className="mt-1 text-xs opacity-90">Please check your configuration or try again.</p>
        </div>
        {onRetry ? (
          <Button variant="danger" size="xs" onClick={onRetry} className="shrink-0">
            Try again
          </Button>
        ) : null}
      </div>
    </div>
  )
}

export function SkeletonRows({ count = 6 }: { count?: number }) {
  return (
    <ul aria-hidden className="space-y-px">
      {Array.from({ length: count }, (_, index) => (
        <li key={index} className="animate-pulse rounded-lg bg-surface px-4 py-4 border border-border-subtle">
          <div className="h-4 w-2/3 rounded bg-surface-raised" />
          <div className="mt-2 h-3 w-1/3 rounded bg-surface-raised/70" />
        </li>
      ))}
    </ul>
  )
}

const LOCATION_BADGES: Record<string, [string, 'brand' | 'warn' | 'neutral']> = {
  india: ['India', 'brand'],
  remote_open_to_india: ['Remote · open to India', 'brand'],
  remote_unclear: ['Remote · check scope', 'warn'],
  abroad_unknown_workplace: ['Abroad', 'neutral'],
  wrong_location: ['Other location', 'neutral'],
}

/** Where the job is, per the location policy. `unknown` shows nothing. */
export function LocationBadge({
  fit,
  reason,
  matched,
}: {
  fit: string | null
  reason?: string | null
  matched?: string | null
}) {
  const entry = fit ? LOCATION_BADGES[fit] : undefined
  if (!entry) return null
  return (
    <span title={[reason, matched ? `matched: ${matched}` : null].filter(Boolean).join(' · ') || undefined}>
      <Chip tone={entry[1]}>{entry[0]}</Chip>
    </span>
  )
}

const SENIORITY_LABELS: Record<string, string> = {
  junior: 'Junior',
  caution: 'May be above entry level',
  mid: 'Mid-level',
  senior: 'Senior',
  executive: 'Executive',
}

/** Rule-based seniority from the title; `unspecified` shows nothing (no signal either way). */
export function SeniorityBadge({ level, evidence }: { level: string | null; evidence?: string | null }) {
  if (!level || level === 'unspecified') return null
  const tone = level === 'junior' ? 'brand' : 'warn'
  return (
    <span title={evidence ?? undefined}>
      <Chip tone={tone}>{SENIORITY_LABELS[level] ?? level}</Chip>
    </span>
  )
}

const AUTO_HIDDEN_LABELS: Record<string, string> = {
  auto_stale: 'Auto-hidden: too old',
  closed_checked: 'Auto-hidden: posting closed',
}

/** Age chip: how old the posting is, "age unknown" when there is no date, and why a job sits in Auto-hidden. */
export function FreshnessChip({
  band,
  ageDays,
  autoHidden,
}: {
  band?: string
  ageDays?: number | null
  autoHidden?: string | null
}) {
  if (autoHidden) return <Chip tone="warn">{AUTO_HIDDEN_LABELS[autoHidden] ?? 'Auto-hidden'}</Chip>
  if (band === 'unknown')
    return (
      <span title="The posting has no date (or its source does not give one)">
        <Chip>age unknown</Chip>
      </span>
    )
  if (band === 'aging' || band === 'stale')
    return (
      <span title="Posted a while ago: check that it is still open">
        <Chip tone="warn">{ageDays ?? '?'}d old</Chip>
      </span>
    )
  return null
}

/** 0-100 match score; the colour only helps scanning, the number is always shown. */
export function ScoreBadge({ score, llm }: { score: number | null; llm?: boolean }) {
  if (score === null) return null
  const tone =
    score >= 80
      ? 'bg-success-soft text-on-success-soft border border-success/40'
      : score >= 60
        ? 'bg-info-soft text-on-info-soft border border-info/40'
        : 'bg-surface-raised text-text-muted border border-border-subtle'
  return (
    <span
      className={`inline-flex items-center rounded px-1.5 py-0.5 text-xs font-semibold tabular-nums ${tone}`}
      title={llm ? 'Match score (includes an AI assessment)' : 'Match score (embedding similarity and location)'}
      aria-label={`Match score ${Math.round(score)}`}
    >
      {Math.round(score)}
    </span>
  )
}

/** Where the work happens and who a remote job is open to. */
export function RemoteChips({
  job,
}: {
  job: Pick<JobSummary, 'workplace_type' | 'is_remote' | 'remote_eligible_india' | 'remote_scope'>
}) {
  const remote = job.workplace_type === 'remote' || (job.workplace_type === 'unknown' && job.is_remote)
  return (
    <>
      {remote ? <Chip tone="brand">Remote</Chip> : null}
      {job.workplace_type === 'hybrid' ? <Chip>Hybrid</Chip> : null}
      {job.workplace_type === 'onsite' ? <Chip>On-site</Chip> : null}
      {remote && job.remote_eligible_india === true ? <Chip tone="brand">Open to India</Chip> : null}
      {remote && job.remote_eligible_india === false ? <Chip tone="warn">Not open to India</Chip> : null}
      {remote && job.remote_eligible_india === null && job.remote_scope === 'unknown' ? (
        <Chip>Region unclear</Chip>
      ) : null}
    </>
  )
}

/** Accessible Keyboard Shortcuts Dialog */
export function HelpDialog({
  open,
  onClose,
  title = 'Keyboard shortcuts',
  shortcuts,
}: {
  open: boolean
  onClose: () => void
  title?: string
  shortcuts: { key: string; description: string }[]
}) {
  if (!open) return null
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-xl border border-border bg-surface p-6 shadow-2xl text-text animate-sheet-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between pb-3 border-b border-border">
          <h2 className="text-base font-bold text-text">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="rounded p-1 text-text-muted hover:bg-surface-raised hover:text-text transition-colors"
          >
            ✕
          </button>
        </div>
        <ul className="mt-4 divide-y divide-border-subtle text-xs">
          {shortcuts.map((s) => (
            <li key={s.key} className="flex items-center justify-between py-2">
              <span className="text-text-muted">{s.description}</span>
              <kbd className="rounded border border-border bg-surface-raised px-2 py-0.5 font-mono text-xs font-semibold text-text shadow-xs">
                {s.key}
              </kbd>
            </li>
          ))}
        </ul>
        <div className="mt-5 text-right">
          <Button variant="secondary" size="sm" onClick={onClose}>
            Got it
          </Button>
        </div>
      </div>
    </div>
  )
}

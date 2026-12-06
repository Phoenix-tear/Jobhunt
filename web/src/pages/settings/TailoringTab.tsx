import { useEffect, useState } from 'react'
import { useTailoringSettings, useUpdateTailoringSettings } from '../../api/hooks'
import type { TailoringSettingsView } from '../../api/types'
import { Chip, Spinner } from '../../components/ui'

const FIELD =
  'w-24 rounded-md border border-border bg-surface px-2 py-1 text-xs text-text focus-visible:ring-2 focus-visible:ring-focus-ring'
const SELECT =
  'rounded-md border border-border bg-surface px-2 py-1 text-xs text-text focus-visible:ring-2 focus-visible:ring-focus-ring'
const LABEL = 'flex items-center justify-between gap-3 text-xs'

const SECTION_ORDER_HELP: Record<string, string> = {
  default: 'Keep the order of your base resume.',
  projects_first: 'Projects before experience.',
  experience_first: 'Experience before projects.',
  by_family: 'Projects first for AI and full-stack jobs, your order otherwise.',
}

interface Draft {
  mode: 'classic' | 'dynamic'
  min_projects: number
  max_projects: number
  min_bullets_per_entry: number
  max_bullets_per_entry: number
  ordering: string
  section_order: string
  plan_boost: number
  use_model_plan: boolean
  fill_target_min: number
  weights: Record<string, number>
  low_below: number
  high_from: number
}

function toDraft(view: TailoringSettingsView): Draft {
  return { mode: view.mode, ...view.dynamic, low_below: view.strength.low_below, high_from: view.strength.high_from }
}

export function TailoringTab() {
  const settings = useTailoringSettings()
  const save = useUpdateTailoringSettings()
  const [draft, setDraft] = useState<Draft | null>(null)
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null)

  useEffect(() => {
    if (settings.data) setDraft(toDraft(settings.data))
  }, [settings.data])

  if (settings.isPending || !draft) return <Spinner label="Loading tailoring settings" />
  if (settings.isError) return <p className="text-sm text-warning">Could not load the tailoring settings: {settings.error.message}</p>
  const view = settings.data
  const ready = view.support.some((item) => item.dynamic_ready)
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft({ ...draft, [key]: value })
  const number = (key: keyof Draft) => (event: React.ChangeEvent<HTMLInputElement>) => set(key, Number(event.target.value) as never)

  const submit = () => {
    setMessage(null)
    save.mutate(
      {
        mode: draft.mode,
        strength_low_below: draft.low_below,
        strength_high_from: draft.high_from,
        dynamic: {
          min_projects: draft.min_projects,
          max_projects: draft.max_projects,
          min_bullets_per_entry: draft.min_bullets_per_entry,
          max_bullets_per_entry: draft.max_bullets_per_entry,
          ordering: draft.ordering,
          section_order: draft.section_order,
          plan_boost: draft.plan_boost,
          use_model_plan: draft.use_model_plan,
          fill_target_min: draft.fill_target_min,
          weights: draft.weights,
        },
      },
      {
        onSuccess: () => setMessage({ text: 'Tailoring settings saved.', ok: true }),
        onError: (error) => setMessage({ text: `Not saved: ${error.message}`, ok: false }),
      },
    )
  }

  return (
    <section aria-label="Tailoring settings" className="space-y-5">
      <header>
        <h2 className="text-lg font-bold text-text">Tailoring</h2>
        <p className="mt-1 text-xs text-text-muted">
          Classic is today’s behaviour. Dynamic chooses from every approved fact and project, and prints new project blocks in your
          template’s own style. Either way, every line is text you approved; the model never writes resume text.
        </p>
      </header>

      <fieldset className="space-y-2 rounded-lg border border-border p-3">
        <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Mode</legend>
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" name="mode" checked={draft.mode === 'classic'} onChange={() => set('mode', 'classic')} /> Classic (default)
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" name="mode" checked={draft.mode === 'dynamic'} disabled={!ready} onChange={() => set('mode', 'dynamic')} /> Dynamic
        </label>
        <ul className="space-y-1 text-xs" aria-label="Which resumes can use dynamic mode">
          {view.support.map((item) => (
            <li key={item.base} className="flex flex-wrap items-center gap-2">
              <strong>{item.base}</strong>
              {item.dynamic_ready ? <Chip tone="brand">dynamic ready</Chip> : <Chip tone="warn">classic only</Chip>}
              <span className="text-text-muted">{item.template_id}</span>
              {item.reasons.map((reason) => (
                <span key={reason} className="text-warning">
                  {reason}
                </span>
              ))}
            </li>
          ))}
          {view.support.length === 0 ? <li className="text-text-muted">No base resume found yet.</li> : null}
        </ul>
        {!ready ? <p className="text-xs text-warning">Dynamic mode needs a base resume with one real project and one real experience block to copy the style from.</p> : null}
      </fieldset>

      <fieldset className="grid gap-2 rounded-lg border border-border p-3 md:grid-cols-2" disabled={draft.mode !== 'dynamic' && !ready}>
        <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Dynamic engine</legend>
        <label className={LABEL}>
          Projects shown, at least
          <input aria-label="Minimum projects" type="number" min={0} max={8} className={FIELD} value={draft.min_projects} onChange={number('min_projects')} />
        </label>
        <label className={LABEL}>
          Projects shown, at most
          <input aria-label="Maximum projects" type="number" min={1} max={8} className={FIELD} value={draft.max_projects} onChange={number('max_projects')} />
        </label>
        <label className={LABEL}>
          Bullets per entry, at least
          <input aria-label="Minimum bullets per entry" type="number" min={1} max={6} className={FIELD} value={draft.min_bullets_per_entry} onChange={number('min_bullets_per_entry')} />
        </label>
        <label className={LABEL}>
          Bullets per entry, at most
          <input aria-label="Maximum bullets per entry" type="number" min={1} max={6} className={FIELD} value={draft.max_bullets_per_entry} onChange={number('max_bullets_per_entry')} />
        </label>
        <label className={LABEL}>
          Order of projects
          <select aria-label="Project ordering" className={SELECT} value={draft.ordering} onChange={(e) => set('ordering', e.target.value)}>
            {view.choices.ordering.map((choice) => (
              <option key={choice} value={choice}>
                {choice === 'relevance' ? 'Most relevant first' : 'Newest first'}
              </option>
            ))}
          </select>
        </label>
        <label className={LABEL}>
          Section order
          <select aria-label="Section order" className={SELECT} value={draft.section_order} onChange={(e) => set('section_order', e.target.value)}>
            {view.choices.section_order.map((choice) => (
              <option key={choice} value={choice}>
                {choice}
              </option>
            ))}
          </select>
        </label>
        <p className="text-[11px] text-text-muted md:col-span-2">{SECTION_ORDER_HELP[draft.section_order]}</p>
        <label className={LABEL}>
          Page fill target
          <input aria-label="Page fill target" type="number" step={0.01} min={0.5} max={0.98} className={FIELD} value={draft.fill_target_min} onChange={number('fill_target_min')} />
        </label>
        <label className={LABEL}>
          Model plan boost
          <input aria-label="Plan boost" type="number" step={0.05} min={0} max={0.5} className={FIELD} value={draft.plan_boost} onChange={number('plan_boost')} />
        </label>
        <label className="flex items-center gap-2 text-xs md:col-span-2">
          <input type="checkbox" checked={draft.use_model_plan} onChange={(e) => set('use_model_plan', e.target.checked)} />
          Ask the model for a plan on each click (one call; it only names fact ids, which are checked and bounded; if it fails the deterministic page is used)
        </label>
      </fieldset>

      <fieldset className="grid gap-2 rounded-lg border border-border p-3 md:grid-cols-2">
        <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Scoring weights (relative)</legend>
        {view.choices.weights.map((name) => (
          <label key={name} className={LABEL}>
            {name}
            <input
              aria-label={`Weight ${name}`}
              type="number"
              step={0.01}
              min={0}
              className={FIELD}
              value={draft.weights[name] ?? 0}
              onChange={(event) => set('weights', { ...draft.weights, [name]: Number(event.target.value) })}
            />
          </label>
        ))}
        <p className="text-[11px] text-text-muted md:col-span-2">
          A part that cannot be computed (for example “semantic” without an embeddings provider) is left out and the others are rescaled.
        </p>
      </fieldset>

      <fieldset className="grid gap-2 rounded-lg border border-border p-3 md:grid-cols-2">
        <legend className="px-1 text-xs font-semibold uppercase tracking-wide text-text-muted">Tailoring strength labels</legend>
        <label className={LABEL}>
          “Low” below
          <input aria-label="Strength low below" type="number" step={0.05} min={0} max={1} className={FIELD} value={draft.low_below} onChange={number('low_below')} />
        </label>
        <label className={LABEL}>
          “High” from
          <input aria-label="Strength high from" type="number" step={0.05} min={0} max={1} className={FIELD} value={draft.high_from} onChange={number('high_from')} />
        </label>
      </fieldset>

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={submit}
          disabled={save.isPending}
          className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
        >
          {save.isPending ? 'Saving…' : 'Save tailoring settings'}
        </button>
        {message ? (
          <p role="status" className={`text-xs ${message.ok ? 'text-success' : 'text-warning'}`}>
            {message.text}
          </p>
        ) : null}
      </div>
    </section>
  )
}

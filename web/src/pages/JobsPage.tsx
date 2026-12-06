import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { useFacets, useJobs } from '../api/hooks'
import { requestJson } from '../api/client'
import type { JobDetail, JobView, SortKey } from '../api/types'
import { useDecisionActions } from '../components/DecisionDialogs'
import { FilterSidebar } from '../components/FilterSidebar'
import { JobDetailPanel } from '../components/JobDetailPanel'
import { JobList } from '../components/JobList'
import { EmptyState, ErrorState, SkeletonRows } from '../components/ui'
import type { JobFilters } from '../lib/filters'
import { DEFAULT_FILTERS, hasActiveFilters, parseFilters, recallFilters, rememberFilters, serializeFilters, urlHasControls } from '../lib/filters'

export const SORT_OPTIONS: { value: SortKey; label: string }[] = [
  { value: 'match', label: 'Best match' },
  { value: 'newest_posted', label: 'Newest posted' },
  { value: 'newest_seen', label: 'Newest first seen' },
  { value: 'oldest', label: 'Oldest' },
  { value: 'company', label: 'Company A–Z' },
  { value: 'title', label: 'Title A–Z' },
  { value: 'relevance', label: 'Best text match' },
]

const VIEW_TABS: { value: JobView; label: string }[] = [
  { value: 'open', label: 'Open' },
  { value: 'saved', label: 'Saved' },
  { value: 'applied', label: 'Applied' },
  { value: 'not_applying', label: 'Not applying' },
  { value: 'auto_hidden', label: 'Auto-hidden' },
  { value: 'all', label: 'All' },
]

export const SHORTCUTS: { keys: string; does: string }[] = [
  { keys: 'j / k', does: 'next / previous job' },
  { keys: 's', does: 'save the selected job' },
  { keys: 'a', does: 'open the Applied dialog' },
  { keys: 'x', does: 'open the Not applying dialog' },
  { keys: 'o', does: 'open the apply page' },
  { keys: '?', does: 'show this list' },
]

const OTHER_LOCATIONS_KEY = 'jobhunt.showOtherLocations'

function readOtherLocations(): boolean | null {
  try {
    const stored = window.localStorage.getItem(OTHER_LOCATIONS_KEY)
    return stored === null ? null : stored === '1'
  } catch {
    return null
  }
}

function rememberOtherLocations(value: boolean): void {
  try {
    window.localStorage.setItem(OTHER_LOCATIONS_KEY, value ? '1' : '0')
  } catch {
    /* private window: the choice simply is not remembered */
  }
}

function parseJobId(params: URLSearchParams): number | null {
  const raw = params.get('job')
  const id = raw ? Number.parseInt(raw, 10) : NaN
  return Number.isFinite(id) && id > 0 ? id : null
}

export function JobsPage() {
  const [params, setParams] = useSearchParams()
  const filters = useMemo(() => parseFilters(params), [params])
  const selectedJobId = parseJobId(params)

  const facets = useFacets()
  // "Show other locations": the URL wins, then the remembered choice, then the server's configured default.
  const effective = useMemo(
    () => ({ ...filters, otherLocations: filters.otherLocations ?? readOtherLocations() ?? facets.data?.show_other_locations_default ?? false }),
    [filters, facets.data],
  )
  const jobs = useJobs(effective)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const actions = useDecisionActions()
  const queryClient = useQueryClient()
  const [checked, setChecked] = useState<Set<number>>(new Set())
  const [helpOpen, setHelpOpen] = useState(false)

  // First visit without any of the five controls in the URL: bring back the remembered ones (the URL always wins).
  const restored = useRef(false)
  useEffect(() => {
    if (restored.current) return
    restored.current = true
    if (urlHasControls(params)) return
    const remembered = recallFilters()
    if (!remembered) return
    const next = serializeFilters({ ...filters, ...remembered })
    const job = params.get('job')
    if (job) next.set('job', job)
    setParams(next, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  useEffect(() => {
    rememberFilters(filters)
  }, [filters])

  /** Write filters (and keep the open detail panel) into the URL. Changing a filter resets paging, never the sort. */
  const updateFilters = useCallback(
    (patch: Partial<JobFilters>, options?: { replace?: boolean }) => {
      if (patch.otherLocations !== undefined && patch.otherLocations !== null) rememberOtherLocations(patch.otherLocations)
      const next = { ...filters, ...patch, page: patch.page ?? 1 }
      const nextParams = serializeFilters(next)
      const job = params.get('job')
      if (job) nextParams.set('job', job)
      setParams(nextParams, { replace: options?.replace ?? false })
    },
    [filters, params, setParams],
  )

  const selectJob = useCallback(
    (id: number | null) => {
      const next = new URLSearchParams(params)
      if (id === null) next.delete('job')
      else next.set('job', String(id))
      setParams(next, { replace: id === null })
    },
    [params, setParams],
  )
  const closeDetail = useCallback(() => selectJob(null), [selectJob])

  // Debounced search text: types immediately in the input, writes to the URL after a pause.
  const [searchText, setSearchText] = useState(filters.q)
  const lastUrlQuery = useRef(filters.q)
  useEffect(() => {
    if (filters.q !== lastUrlQuery.current) {
      lastUrlQuery.current = filters.q
      setSearchText(filters.q)
    }
  }, [filters.q])
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (searchText !== lastUrlQuery.current) {
        lastUrlQuery.current = searchText
        updateFilters({ q: searchText }, { replace: true })
      }
    }, 250)
    return () => window.clearTimeout(timer)
  }, [searchText, updateFilters])

  // Keyboard navigation for triage: j/k move, s saves, a/x open dialogs, o opens the apply page.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      const tag = target?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) return
      if (event.ctrlKey || event.metaKey || event.altKey) return

      const items = jobs.data?.items ?? []
      if (items.length === 0) return

      const currentIndex = items.findIndex((item) => item.id === selectedJobId)
      const current = items[currentIndex >= 0 ? currentIndex : 0]

      if (event.key === 'j') {
        event.preventDefault()
        const next = currentIndex < items.length - 1 ? items[currentIndex + 1] : items[0]
        if (next) selectJob(next.id)
      } else if (event.key === 'k') {
        event.preventDefault()
        const prev = currentIndex > 0 ? items[currentIndex - 1] : items[items.length - 1]
        if (prev) selectJob(prev.id)
      } else if (event.key === 's' && current) {
        event.preventDefault()
        actions.save(current)
      } else if (event.key === 'a' && current) {
        event.preventDefault()
        actions.openApplied(current)
      } else if (event.key === 'x' && current) {
        event.preventDefault()
        actions.openNotApplying([current])
      } else if (event.key === 'o' && current) {
        event.preventDefault()
        void requestJson<JobDetail>(`/api/jobs/${current.id}`).then((job) => {
          if (job.apply_url) {
            void fetch(`/api/jobs/${current.id}/opened`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(
              () => undefined,
            )
            window.open(job.apply_url, '_blank', 'noopener,noreferrer')
            void queryClient.invalidateQueries({ queryKey: ['jobs'] })
          }
        })
      } else if (event.key === '?') {
        event.preventDefault()
        setHelpOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [jobs.data?.items, selectedJobId, selectJob, actions, queryClient])

  const toggleChecked = useCallback(
    (id: number) =>
      setChecked((prev) => {
        const next = new Set(prev)
        if (next.has(id)) next.delete(id)
        else next.add(id)
        return next
      }),
    [],
  )

  const clearFilters = () => {
    setSearchText('')
    updateFilters({ ...DEFAULT_FILTERS, sort: filters.sort })
  }

  const totalPages = jobs.data ? Math.max(1, Math.ceil(jobs.data.total / jobs.data.page_size)) : 1

  return (
    <div className="text-text space-y-4">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-text">Jobs</h1>
        <p className="text-xs text-text-muted mt-0.5">
          Search, filter, and inspect discovered job postings across all connected sources.
        </p>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[240px_minmax(0,1fr)]">
        <aside className="lg:sticky lg:top-16 lg:max-h-[calc(100dvh-5rem)] lg:overflow-y-auto lg:pr-2">
          <button
            type="button"
            className="mb-3 w-full rounded-md border border-border bg-surface px-3 py-2 text-left text-sm font-medium text-text lg:hidden hover:bg-surface-raised cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
            aria-expanded={filtersOpen}
            aria-controls="filters-panel"
            onClick={() => setFiltersOpen((value) => !value)}
          >
            Filters {hasActiveFilters(filters) ? '(active)' : ''}
          </button>
          <div id="filters-panel" className={filtersOpen ? 'block' : 'hidden lg:block'}>
            <FilterSidebar filters={effective} facets={facets.data} onChange={updateFilters} onClear={clearFilters} canClear={hasActiveFilters(filters)} />
          </div>
        </aside>

        <section aria-label="Results" className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <form
              role="search"
              className="min-w-[220px] flex-1"
              onSubmit={(event) => {
                event.preventDefault()
                lastUrlQuery.current = searchText.trim()
                updateFilters({ q: searchText }, { replace: true })
              }}
            >
              <label htmlFor="job-search" className="sr-only">
                Search jobs
              </label>
              <input
                id="job-search"
                type="search"
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
                placeholder="Search title, company, location, description…"
                autoComplete="off"
                className="w-full rounded-lg border border-border bg-surface px-3.5 py-2 text-sm text-text shadow-xs placeholder:text-text-muted focus:ring-2 focus:ring-focus-ring focus:outline-none"
              />
            </form>
            <label className="flex items-center gap-2 text-sm text-text">
              <span className="text-text-muted font-medium">Sort</span>
              <select
                value={filters.sort}
                onChange={(event) => updateFilters({ sort: event.target.value as SortKey })}
                className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-sm text-text focus:ring-2 focus:ring-focus-ring"
              >
                {SORT_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value} disabled={option.value === 'relevance' && !filters.q.trim()}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <nav aria-label="View" className="mb-3 flex flex-wrap items-center gap-1.5">
            {VIEW_TABS.map((tab) => {
              const active = filters.view === tab.value
              return (
                <button
                  key={tab.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => updateFilters({ view: tab.value })}
                  className={`rounded-full border px-3 py-1 text-xs font-semibold cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring ${
                    active
                      ? 'border-accent bg-accent text-on-accent shadow-xs'
                      : 'border-border bg-surface text-text hover:bg-surface-raised'
                  }`}
                >
                  {tab.label}
                </button>
              )
            })}
            <button
              type="button"
              className="ml-auto text-xs text-text-muted hover:text-text underline cursor-pointer"
              onClick={() => setHelpOpen(true)}
            >
              Keyboard shortcuts (?)
            </button>
          </nav>

          {checked.size > 0 && jobs.data ? (
            <div role="region" aria-label="Bulk actions" className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-border bg-surface p-3 text-sm text-text shadow-xs">
              <strong className="text-text">{checked.size}</strong> selected
              <button
                type="button"
                className="rounded-md bg-accent px-3 py-1 font-semibold text-xs text-on-accent hover:opacity-90 shadow-xs cursor-pointer"
                onClick={() => actions.openNotApplying(jobs.data.items.filter((job) => checked.has(job.id)))}
              >
                Not applying…
              </button>
              <button type="button" className="text-xs text-text-muted underline hover:text-text cursor-pointer ml-auto" onClick={() => setChecked(new Set())}>
                Clear selection
              </button>
            </div>
          ) : null}

          <p className="mb-2 text-sm text-text-muted" aria-live="polite" data-testid="result-count">
            {jobs.data ? (
              <>
                <strong className="font-bold text-text">{jobs.data.total.toLocaleString()}</strong>{' '}
                {jobs.data.total === 1 ? 'job' : 'jobs'}
                {jobs.isFetching ? ' · updating…' : ''}
              </>
            ) : (
              'Loading…'
            )}
          </p>

          {jobs.isPending ? <SkeletonRows /> : null}
          {jobs.isError ? <ErrorState message={jobs.error.message} onRetry={() => void jobs.refetch()} /> : null}
          {jobs.data && jobs.data.items.length === 0 ? (
            <EmptyState title="No jobs match these filters">
              {hasActiveFilters(filters) ? (
                <button
                  type="button"
                  className="mt-2 rounded-md border border-border bg-surface px-3 py-1 text-sm font-medium text-text hover:bg-surface-raised cursor-pointer transition-colors shadow-xs"
                  onClick={clearFilters}
                >
                  Clear filters
                </button>
              ) : (
                'Nothing has been ingested yet. Run `python -m jobhunt ingest`.'
              )}
            </EmptyState>
          ) : null}
          {jobs.data && jobs.data.items.length > 0 ? (
            <>
              <JobList jobs={jobs.data.items} selectedId={selectedJobId} onSelect={selectJob} checkedIds={checked} onToggleChecked={toggleChecked} />
              <nav aria-label="Pagination" className="mt-4 flex items-center justify-between text-sm">
                <button
                  type="button"
                  disabled={filters.page <= 1}
                  onClick={() => updateFilters({ page: filters.page - 1 })}
                  className="rounded-md border border-border bg-surface px-3 py-1.5 font-medium text-text enabled:hover:bg-surface-raised disabled:opacity-40 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  ← Previous
                </button>
                <span className="text-text-muted text-xs font-mono">
                  Page {filters.page} of {totalPages.toLocaleString()}
                </span>
                <button
                  type="button"
                  disabled={filters.page >= totalPages}
                  onClick={() => updateFilters({ page: filters.page + 1 })}
                  className="rounded-md border border-border bg-surface px-3 py-1.5 font-medium text-text enabled:hover:bg-surface-raised disabled:opacity-40 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Next →
                </button>
              </nav>
            </>
          ) : null}
        </section>

        {helpOpen ? (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs" onMouseDown={() => setHelpOpen(false)}>
            <div role="dialog" aria-modal="true" aria-label="Keyboard shortcuts" className="w-full max-w-sm rounded-xl border border-border bg-surface p-5 shadow-2xl text-text animate-sheet-in" onMouseDown={(event) => event.stopPropagation()}>
              <h2 className="text-lg font-bold text-text">Keyboard shortcuts</h2>
              <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                {SHORTCUTS.map((shortcut) => (
                  <div key={shortcut.keys} className="contents">
                    <dt><kbd className="rounded border border-border bg-surface-raised px-1.5 font-mono text-xs font-semibold text-text">{shortcut.keys}</kbd></dt>
                    <dd className="text-text-muted">{shortcut.does}</dd>
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-xs text-text-muted">Tailoring has no shortcut on purpose: it is always an explicit click.</p>
              <div className="mt-4 text-right">
                <button type="button" className="rounded-md border border-border bg-surface px-3 py-1 text-xs font-medium text-text hover:bg-surface-raised cursor-pointer shadow-xs" onClick={() => setHelpOpen(false)}>
                  Close
                </button>
              </div>
            </div>
          </div>
        ) : null}
        {selectedJobId !== null ? <JobDetailPanel key={selectedJobId} jobId={selectedJobId} onClose={closeDetail} /> : null}
      </div>
    </div>
  )
}

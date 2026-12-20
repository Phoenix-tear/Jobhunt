import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  useArchiveProject,
  useApproveAllProjectFacts,
  useApproveProjectFact,
  useCreateProject,
  useProject,
  useProjects,
  useRelabelProjectFactMetric,
  useSplitProjectSentences,
  useSuggestProjectFacts,
  useUpdateProject,
} from '../api/hooks'
import type {
  CandidateFactItem,
  ProjectItem,
  SuggestFactsResponse,
} from '../api/types'
import { useToast } from '../components/Toast'
import { EmptyState, ErrorState, Spinner } from '../components/ui'
import { FactForm } from './settings/FactForm'

const INPUT_CLASS =
  'w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring'
const LABEL_CLASS = 'block text-xs font-semibold uppercase tracking-wider text-text-muted mb-1'
const BUTTON_PRIMARY =
  'rounded-md bg-accent px-4 py-2 text-xs font-semibold text-on-accent shadow-xs hover:opacity-90 disabled:opacity-50 cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'
const BUTTON_SECONDARY =
  'rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text shadow-xs hover:bg-surface-raised disabled:opacity-50 cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'

const CHECKLIST_ITEMS = [
  { id: 'problem', label: 'Problem & Goal', hint: 'What was the problem or business motivation?' },
  { id: 'built', label: 'What You Built', hint: 'The application, pipeline, or architecture' },
  { id: 'part', label: 'Your Exact Part', hint: 'What was your individual contribution?' },
  { id: 'stack', label: 'Tech Stack', hint: 'Languages, frameworks, databases, infrastructure' },
  { id: 'numbers', label: 'Scale & Numbers', hint: 'RPS, users, latency, volume, speedup, or savings' },
  { id: 'results', label: 'Results & Impact', hint: 'Verifiable business outcomes or metric wins' },
  { id: 'challenges', label: 'Challenges', hint: 'Toughest engineering hurdles overcome' },
  { id: 'links', label: 'Links & Demos', hint: 'GitHub repository, live URL, or whitepaper' },
]

export function ProjectsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(() => {
    const raw = searchParams.get('id')
    return raw ? Number(raw) : null
  })
  const [isCreating, setIsCreating] = useState(false)

  // Filters
  const [q, setQ] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'archived'>('active')
  const [stackFilter, setStackFilter] = useState('')
  const [flagshipFilter, setFlagshipFilter] = useState(false)

  const { data, isLoading, isError, error, refetch } = useProjects({
    status: statusFilter,
    q,
    stack: stackFilter,
    flagship: flagshipFilter || undefined,
  })

  const projects = data?.projects ?? []
  const facets = data?.facets

  // Sync selected project id with query params
  const handleSelectProject = (id: number | null) => {
    setSelectedProjectId(id)
    setIsCreating(false)
    if (id !== null) {
      setSearchParams({ id: String(id) })
    } else {
      setSearchParams({})
    }
  }

  const handleStartCreate = () => {
    setSelectedProjectId(null)
    setIsCreating(true)
    setSearchParams({ create: 'true' })
  }

  return (
    <main id="main" className="mx-auto max-w-[1500px] px-4 py-6 space-y-6">
      {/* Top Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border pb-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-text">Projects</h1>
            <span className="rounded-full bg-accent-soft px-2.5 py-0.5 text-xs font-semibold text-on-accent-soft border border-accent/30">
              v18a
            </span>
          </div>
          <p className="text-xs text-text-muted mt-1 max-w-2xl">
            Detailed project write-ups converted into verified, approved facts. Grounded in your own words,
            usable by tailored cover letters, application answers, summaries, and resumes.
          </p>
        </div>

        <button
          type="button"
          onClick={handleStartCreate}
          className={BUTTON_PRIMARY}
        >
          + Add Project
        </button>
      </div>

      {/* Metrics Facets Bar */}
      {facets && (
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div className="rounded-xl border border-border bg-surface p-3 shadow-xs">
            <span className="text-[11px] font-semibold uppercase text-text-muted">Total Projects</span>
            <p className="text-xl font-bold text-text mt-0.5">{facets.active_count + facets.archived_count}</p>
          </div>
          <div className="rounded-xl border border-border bg-surface p-3 shadow-xs">
            <span className="text-[11px] font-semibold uppercase text-text-muted">Active</span>
            <p className="text-xl font-bold text-text mt-0.5">{facets.active_count}</p>
          </div>
          <div className="rounded-xl border border-border bg-surface p-3 shadow-xs">
            <span className="text-[11px] font-semibold uppercase text-text-muted">Flagship</span>
            <p className="text-xl font-bold text-accent mt-0.5">{facets.flagship_count}</p>
          </div>
          <div className="rounded-xl border border-border bg-surface p-3 shadow-xs">
            <span className="text-[11px] font-semibold uppercase text-text-muted">Approved Facts</span>
            <p className="text-xl font-bold text-success mt-0.5">{facets.facts_approved_total}</p>
          </div>
          <div
            className={`rounded-xl border p-3 shadow-xs ${
              facets.facts_stale_total > 0
                ? 'border-warning/50 bg-warning-soft text-on-warning-soft'
                : 'border-border bg-surface text-text'
            }`}
          >
            <span className="text-[11px] font-semibold uppercase text-text-muted">Stale Facts</span>
            <p className="text-xl font-bold mt-0.5">
              {facets.facts_stale_total}
              {facets.facts_stale_total > 0 ? (
                <span className="text-xs ml-1 font-normal">(needs review)</span>
              ) : null}
            </p>
          </div>
        </div>
      )}

      {/* Main Content Area: Master List / Detail */}
      {selectedProjectId !== null || isCreating ? (
        <ProjectEditorView
          projectId={selectedProjectId}
          isNew={isCreating}
          onClose={() => handleSelectProject(null)}
          onSaved={(newId) => handleSelectProject(newId)}
        />
      ) : (
        <div className="space-y-4">
          {/* Search & Filter Toolbar */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-surface p-3.5 shadow-xs">
            <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-[260px]">
              <div className="relative flex-1 min-w-[180px] max-w-sm">
                <input
                  type="search"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Search projects by title, stack, role..."
                  className={INPUT_CLASS}
                />
                {q && (
                  <button
                    type="button"
                    onClick={() => setQ('')}
                    className="absolute right-2 top-2 text-xs text-text-muted hover:text-text cursor-pointer"
                  >
                    ×
                  </button>
                )}
              </div>

              {/* Status Tabs */}
              <div className="flex items-center rounded-lg border border-border bg-surface-raised p-0.5 text-xs">
                {(['active', 'archived', 'all'] as const).map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setStatusFilter(st)}
                    className={`rounded-md px-3 py-1 font-medium capitalize transition-colors cursor-pointer ${
                      statusFilter === st
                        ? 'bg-accent text-on-accent font-semibold shadow-xs'
                        : 'text-text-muted hover:text-text'
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>

              {/* Stack Filter Dropdown */}
              {facets && facets.stacks.length > 0 && (
                <select
                  value={stackFilter}
                  onChange={(e) => setStackFilter(e.target.value)}
                  aria-label="Filter by technology stack"
                  className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-text focus-visible:ring-2 focus-visible:ring-focus-ring cursor-pointer"
                >
                  <option value="">All Technologies ({facets.stacks.length})</option>
                  {facets.stacks.map((tech) => (
                    <option key={tech} value={tech}>
                      {tech}
                    </option>
                  ))}
                </select>
              )}

              {/* Flagship Toggle */}
              <label className="flex items-center gap-1.5 text-xs text-text cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={flagshipFilter}
                  onChange={(e) => setFlagshipFilter(e.target.checked)}
                  className="size-3.5 rounded accent-accent cursor-pointer"
                />
                <span>⭐ Flagship only</span>
              </label>
            </div>
          </div>

          {/* Project Cards Grid */}
          {isLoading ? (
            <Spinner label="Loading projects…" />
          ) : isError ? (
            <ErrorState message={error?.message || 'Failed to load projects'} onRetry={() => void refetch()} />
          ) : projects.length === 0 ? (
            <EmptyState
              title="No projects found"
              action={{
                label: '+ Add Your First Project',
                onClick: handleStartCreate,
              }}
            >
              {q || stackFilter || flagshipFilter || statusFilter !== 'active'
                ? 'No projects match your active search filters.'
                : 'You have not added any projects yet. Add a project with a detailed write-up to extract verifiable facts.'}
            </EmptyState>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {projects.map((project) => (
                <ProjectCard
                  key={project.id}
                  project={project}
                  onOpen={() => handleSelectProject(project.id)}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </main>
  )
}

function ProjectCard({ project, onOpen }: { project: ProjectItem; onOpen: () => void }) {
  const archive = useArchiveProject()
  const { notify } = useToast()

  const handleToggleArchive = async (e: React.MouseEvent) => {
    e.stopPropagation()
    const nextState = project.status !== 'archived'
    try {
      await archive.mutateAsync({ id: project.id, archive: nextState })
      notify(nextState ? `Project "${project.title}" archived` : `Project "${project.title}" restored`, 'info')
    } catch (err: any) {
      notify(err.message || 'Failed to update archive status', 'error')
    }
  }

  const priorityLabels = ['Low', 'Normal', 'High', 'Core']

  return (
    <div
      onClick={onOpen}
      className={`group relative flex flex-col justify-between rounded-xl border bg-surface p-4 shadow-xs transition-all hover:border-accent/60 hover:shadow-md cursor-pointer ${
        project.status === 'archived' ? 'opacity-65 border-border-subtle bg-surface-raised/30' : 'border-border'
      }`}
    >
      <div>
        <div className="flex items-start justify-between gap-2 mb-1.5">
          <div className="flex items-center gap-1.5 flex-wrap">
            {project.flagship && (
              <span
                className="inline-flex items-center gap-1 rounded bg-accent-soft px-1.5 py-0.5 text-[11px] font-bold text-on-accent-soft border border-accent/40"
                title="Flagship project"
              >
                ⭐ Flagship
              </span>
            )}
            <span className="rounded bg-surface-raised px-1.5 py-0.5 text-[10px] font-mono text-text-muted border border-border-subtle">
              {project.slug}
            </span>
            {project.priority > 1 && (
              <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[10px] font-semibold text-on-accent-soft">
                {priorityLabels[project.priority]}
              </span>
            )}
          </div>

          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
              project.status === 'active'
                ? 'bg-success-soft text-on-success-soft border border-success/30'
                : 'bg-surface-raised text-text-muted border border-border'
            }`}
          >
            {project.status}
          </span>
        </div>

        <h3 className="text-base font-bold text-text group-hover:text-accent transition-colors">
          {project.title}
        </h3>

        {(project.role || project.start || project.end) && (
          <p className="text-xs text-text-muted mt-0.5">
            {project.role}
            {project.role && (project.start || project.end) ? ' · ' : ''}
            {project.start} {project.end ? `– ${project.end}` : ''}
          </p>
        )}

        {project.one_liner && (
          <p className="text-xs text-text-muted mt-2 line-clamp-2 leading-relaxed">
            {project.one_liner}
          </p>
        )}

        {project.stack.length > 0 && (
          <div className="flex flex-wrap gap-1 mt-3">
            {project.stack.slice(0, 5).map((tech) => (
              <span
                key={tech}
                className="rounded-md border border-border bg-surface-raised px-1.5 py-0.5 text-[10px] font-medium text-text"
              >
                {tech}
              </span>
            ))}
            {project.stack.length > 5 && (
              <span className="rounded-md bg-surface-raised px-1.5 py-0.5 text-[10px] text-text-muted">
                +{project.stack.length - 5}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Footer Metrics & Actions */}
      <div className="mt-4 pt-3 border-t border-border flex items-center justify-between text-xs">
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-success">
            ✓ {project.facts_approved} approved
          </span>
          {project.facts_stale > 0 && (
            <span className="inline-flex items-center gap-1 rounded bg-warning-soft px-1.5 py-0.5 text-[10px] font-bold text-on-warning-soft border border-warning/40">
              ⚠ {project.facts_stale} stale
            </span>
          )}
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={handleToggleArchive}
            className="rounded px-2 py-0.5 text-[11px] text-text-muted hover:text-text hover:bg-surface-raised cursor-pointer"
          >
            {project.status === 'active' ? 'Archive' : 'Restore'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface ProjectEditorProps {
  projectId: number | null
  isNew: boolean
  onClose: () => void
  onSaved: (id: number) => void
}

function ProjectEditorView({ projectId, isNew, onClose, onSaved }: ProjectEditorProps) {
  const { notify } = useToast()
  const createMutation = useCreateProject()
  const updateMutation = useUpdateProject()
  const suggestFactsMutation = useSuggestProjectFacts()
  const splitSentencesMutation = useSplitProjectSentences()
  const approveFactMutation = useApproveProjectFact()
  const approveAllMutation = useApproveAllProjectFacts()
  const relabelMetricMutation = useRelabelProjectFactMetric()

  const projectQuery = useProject(projectId)
  const project = projectQuery.data?.project
  const existingFacts = projectQuery.data?.facts ?? []

  // Local storage draft key
  const draftKey = `jobhunt_project_draft_${projectId ?? 'new'}`

  // Form Fields
  const [title, setTitle] = useState('')
  const [slug, setSlug] = useState('')
  const [role, setRole] = useState('')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [linksText, setLinksText] = useState('')
  const [stackText, setStackText] = useState('')
  const [oneLiner, setOneLiner] = useState('')
  const [detailText, setDetailText] = useState('')
  const [priority, setPriority] = useState<number>(0)
  const [flagship, setFlagship] = useState(false)

  const [hasDraft, setHasDraft] = useState(false)
  const [saving, setSaving] = useState(false)
  const [showManualFactForm, setShowManualFactForm] = useState(false)

  // Candidate facts review state
  const [reviewResult, setReviewResult] = useState<SuggestFactsResponse | null>(null)
  const [extracting, setExtracting] = useState(false)
  const [extractMode, setExtractMode] = useState<'gemini' | 'sentences' | null>(null)
  const [editingCandidateIndex, setEditingCandidateIndex] = useState<number | null>(null)
  const [editingCandidateText, setEditingCandidateText] = useState('')
  const [relabelingFactId, setRelabelingFactId] = useState<string | null>(null)
  const [relabelingMetricValue, setRelabelingMetricValue] = useState('')

  // Populate from query or draft
  useEffect(() => {
    if (project) {
      setTitle(project.title)
      setSlug(project.slug)
      setRole(project.role)
      setStart(project.start)
      setEnd(project.end)
      setLinksText(project.links.join('\n'))
      setStackText(project.stack.join(', '))
      setOneLiner(project.one_liner)
      setDetailText(project.detail_text)
      setPriority(project.priority)
      setFlagship(project.flagship)
    }

    // Check localStorage draft
    try {
      const raw = localStorage.getItem(draftKey)
      if (raw) {
        const parsed = JSON.parse(raw)
        if (parsed.detail_text && (!project || parsed.detail_text !== project.detail_text)) {
          setHasDraft(true)
        }
      }
    } catch {
      // ignore
    }
  }, [project, draftKey])

  // Autosave detail_text & form changes to localStorage
  useEffect(() => {
    if (!detailText && !title) return
    const timer = setTimeout(() => {
      try {
        localStorage.setItem(
          draftKey,
          JSON.stringify({
            title,
            slug,
            role,
            start,
            end,
            linksText,
            stackText,
            oneLiner,
            detailText,
            priority,
            flagship,
            savedAt: Date.now(),
          })
        )
      } catch {
        // ignore storage quota / disabled
      }
    }, 600)
    return () => clearTimeout(timer)
  }, [draftKey, title, slug, role, start, end, linksText, stackText, oneLiner, detailText, priority, flagship])

  const handleRestoreDraft = () => {
    try {
      const raw = localStorage.getItem(draftKey)
      if (raw) {
        const p = JSON.parse(raw)
        if (p.title) setTitle(p.title)
        if (p.slug) setSlug(p.slug)
        if (p.role) setRole(p.role)
        if (p.start) setStart(p.start)
        if (p.end) setEnd(p.end)
        if (p.linksText) setLinksText(p.linksText)
        if (p.stackText) setStackText(p.stackText)
        if (p.oneLiner) setOneLiner(p.oneLiner)
        if (p.detailText) setDetailText(p.detailText)
        if (p.priority !== undefined) setPriority(p.priority)
        if (p.flagship !== undefined) setFlagship(p.flagship)
        notify('Draft restored from local cache', 'info')
      }
    } catch {
      notify('Failed to restore draft', 'error')
    }
  }

  const handleDiscardDraft = () => {
    try {
      localStorage.removeItem(draftKey)
      setHasDraft(false)
      if (project) {
        setDetailText(project.detail_text)
        setTitle(project.title)
      }
      notify('Local draft cleared', 'info')
    } catch {
      // ignore
    }
  }

  const parsedStack = useMemo(() => {
    return stackText
      .split(/[,]+/)
      .map((s) => s.trim())
      .filter(Boolean)
  }, [stackText])

  const parsedLinks = useMemo(() => {
    return linksText
      .split(/[\n,]+/)
      .map((s) => s.trim())
      .filter(Boolean)
  }, [linksText])

  const handleSaveProject = async () => {
    if (!title.trim()) {
      notify('Project title is required', 'error')
      return
    }

    setSaving(true)
    try {
      if (isNew) {
        const res = await createMutation.mutateAsync({
          title: title.trim(),
          slug: slug.trim() || undefined,
          role: role.trim(),
          start: start.trim(),
          end: end.trim(),
          links: parsedLinks,
          stack: parsedStack,
          one_liner: oneLiner.trim(),
          detail_text: detailText,
          priority,
          flagship,
        })
        localStorage.removeItem(draftKey)
        notify(`Created project "${res.project.title}"`, 'success')
        onSaved(res.project.id)
      } else if (projectId) {
        const res = await updateMutation.mutateAsync({
          id: projectId,
          title: title.trim(),
          role: role.trim(),
          start: start.trim(),
          end: end.trim(),
          links: parsedLinks,
          stack: parsedStack,
          one_liner: oneLiner.trim(),
          detail_text: detailText,
          priority,
          flagship,
        })
        localStorage.removeItem(draftKey)
        notify(`Updated project "${res.project.title}"`, 'success')
        void projectQuery.refetch()
      }
    } catch (err: any) {
      notify(err.message || 'Failed to save project', 'error')
    } finally {
      setSaving(false)
    }
  }

  // Token estimate helper
  const estimatedInputTokens = useMemo(() => {
    return Math.max(120, Math.round(detailText.length / 4) + 380)
  }, [detailText])

  // Fact Generation: Gemini
  const handleSuggestFacts = async () => {
    if (!projectId) return
    if (!detailText.trim()) {
      notify('Please write a detailed project description first', 'error')
      return
    }
    setExtracting(true)
    setExtractMode('gemini')
    setReviewResult(null)
    try {
      const res = await suggestFactsMutation.mutateAsync(projectId)
      setReviewResult(res)
      notify(
        `Generated ${res.valid_count} valid candidate facts (${res.rejected_count} rejected by deterministic validator)`,
        'info'
      )
    } catch (err: any) {
      notify(err.message || 'Failed to suggest facts', 'error')
    } finally {
      setExtracting(false)
    }
  }

  // Fact Generation: Sentence Splitter (Deterministic Fallback)
  const handleSplitSentences = async () => {
    if (!projectId) return
    if (!detailText.trim()) {
      notify('Please write a detailed project description first', 'error')
      return
    }
    setExtracting(true)
    setExtractMode('sentences')
    setReviewResult(null)
    try {
      const res = await splitSentencesMutation.mutateAsync(projectId)
      setReviewResult(res)
      notify(
        `Split write-up into ${res.valid_count} candidate sentences (${res.rejected_count} excluded by rules)`,
        'info'
      )
    } catch (err: any) {
      notify(err.message || 'Failed to split write-up into sentences', 'error')
    } finally {
      setExtracting(false)
    }
  }

  // Candidate Fact Actions
  const handleApproveCandidate = async (candidate: CandidateFactItem, sourceQuote: string) => {
    if (!projectId) return
    try {
      await approveFactMutation.mutateAsync({
        projectId,
        candidate,
        sourceQuote,
      })
      notify('Candidate fact approved and stored!', 'success')
      // Remove from candidate review list
      setReviewResult((prev) => {
        if (!prev) return null
        return {
          ...prev,
          valid_candidates: prev.valid_candidates.filter((c) => c.candidate.text !== candidate.text),
          valid_count: prev.valid_count - 1,
        }
      })
      void projectQuery.refetch()
    } catch (err: any) {
      notify(err.message || 'Failed to approve candidate fact', 'error')
    }
  }

  const handleApproveAllValid = async () => {
    if (!projectId || !reviewResult || reviewResult.valid_candidates.length === 0) return
    // Candidates that carry a warning (e.g. a tool name not found in the write-up) are never bulk-approved.
    const clean = reviewResult.valid_candidates.filter((vc) => !(vc.warnings && vc.warnings.length > 0))
    const heldBack = reviewResult.valid_candidates.length - clean.length
    if (clean.length === 0) {
      notify('Every remaining candidate has a warning. Check each one and approve it yourself.', 'info')
      return
    }
    try {
      const candidatesToApprove = clean.map((vc) => ({
        candidate: vc.candidate,
        source_quote: vc.candidate.evidence_quote,
      }))
      const res = await approveAllMutation.mutateAsync({
        projectId,
        candidates: candidatesToApprove,
      })
      notify(
        `Approved and stored ${res.approved_count} facts!` +
          (heldBack > 0 ? ` ${heldBack} with a warning were left for you to check.` : ''),
        'success',
      )
      const approvedTexts = new Set(clean.map((vc) => vc.candidate.text))
      setReviewResult((prev) =>
        prev
          ? {
              ...prev,
              valid_candidates: prev.valid_candidates.filter((vc) => !approvedTexts.has(vc.candidate.text)),
              valid_count: prev.valid_candidates.filter((vc) => !approvedTexts.has(vc.candidate.text)).length,
            }
          : null,
      )
      void projectQuery.refetch()
    } catch (err: any) {
      notify(err.message || 'Failed to approve all candidates', 'error')
    }
  }

  const handleRejectCandidate = (candidate: CandidateFactItem) => {
    setReviewResult((prev) => {
      if (!prev) return null
      return {
        ...prev,
        valid_candidates: prev.valid_candidates.filter((c) => c.candidate.text !== candidate.text),
        valid_count: prev.valid_count - 1,
      }
    })
  }

  const handleDismissBrokenCandidate = (candidateText: string) => {
    setReviewResult((prev) => {
      if (!prev) return null
      return {
        ...prev,
        rejected_candidates: prev.rejected_candidates.filter((c) => c.candidate.text !== candidateText),
        rejected_count: prev.rejected_count - 1,
      }
    })
  }

  const handleSaveEditedCandidate = async (index: number) => {
    if (!reviewResult || index < 0 || index >= reviewResult.valid_candidates.length) return
    const current = reviewResult.valid_candidates[index]
    if (!current) return
    const updatedCandidate: CandidateFactItem = {
      ...current.candidate,
      text: editingCandidateText.trim(),
    }
    // Approve with the updated text
    await handleApproveCandidate(updatedCandidate, current.candidate.evidence_quote)
    setEditingCandidateIndex(null)
    setEditingCandidateText('')
  }

  return (
    <div className="space-y-6">
      {/* Editor Header Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-surface p-4 rounded-xl border border-border shadow-xs">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onClose}
            className="flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-semibold text-text hover:bg-surface-raised cursor-pointer border border-border"
          >
            ← Back to Projects
          </button>
          <div>
            <h2 className="text-lg font-bold text-text">
              {isNew ? 'New Project' : project?.title || 'Edit Project'}
            </h2>
            {project && (
              <span className="text-[11px] font-mono text-text-muted">
                slug: {project.slug} · ID #{project.id}
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          {hasDraft && (
            <div className="flex items-center gap-2 rounded-md bg-accent-soft px-2.5 py-1 text-xs text-on-accent-soft border border-accent/30">
              <span>Unsaved local draft</span>
              <button
                type="button"
                onClick={handleRestoreDraft}
                className="underline font-semibold cursor-pointer"
              >
                Restore
              </button>
              <button
                type="button"
                onClick={handleDiscardDraft}
                className="text-text-muted hover:text-text cursor-pointer ml-1"
                title="Discard draft"
              >
                ×
              </button>
            </div>
          )}

          <button
            type="button"
            onClick={handleSaveProject}
            disabled={saving}
            className={BUTTON_PRIMARY}
          >
            {saving ? 'Saving…' : isNew ? 'Create Project' : 'Save Changes'}
          </button>
        </div>
      </div>

      {/* Editor Body Grid: Structured Meta (Left) & Detailed Write-up (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Structured Attributes */}
        <div className="lg:col-span-5 space-y-4">
          <div className="rounded-xl border border-border bg-surface p-4 shadow-xs space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted border-b border-border pb-2">
              Structured Project Details
            </h3>

            <div>
              <label htmlFor="project-title" className={LABEL_CLASS}>
                Project Title <span className="text-on-danger-soft">*</span>
              </label>
              <input
                id="project-title"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g. Distributed Task Orchestrator"
                className={INPUT_CLASS}
                required
              />
            </div>

            {isNew && (
              <div>
                <label htmlFor="project-slug" className={LABEL_CLASS}>
                  Slug (Optional)
                </label>
                <input
                  id="project-slug"
                  type="text"
                  value={slug}
                  onChange={(e) => setSlug(e.target.value)}
                  placeholder="orchestrator (auto-derived from title if empty)"
                  className={INPUT_CLASS}
                />
              </div>
            )}

            <div>
              <label htmlFor="project-role" className={LABEL_CLASS}>
                Your Role
              </label>
              <input
                id="project-role"
                type="text"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                placeholder="e.g. Lead Developer, Core Contributor"
                className={INPUT_CLASS}
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="project-start" className={LABEL_CLASS}>
                  Start Date
                </label>
                <input
                  id="project-start"
                  type="text"
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                  placeholder="2023-01"
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label htmlFor="project-end" className={LABEL_CLASS}>
                  End Date
                </label>
                <input
                  id="project-end"
                  type="text"
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                  placeholder="2023-08 or Present"
                  className={INPUT_CLASS}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <div>
                <label htmlFor="project-priority" className={LABEL_CLASS}>
                  Priority
                </label>
                <select
                  id="project-priority"
                  value={priority}
                  onChange={(e) => setPriority(Number(e.target.value))}
                  className={INPUT_CLASS}
                >
                  <option value={0}>0 - Low</option>
                  <option value={1}>1 - Normal</option>
                  <option value={2}>2 - High</option>
                  <option value={3}>3 - Core (Top)</option>
                </select>
              </div>

              <div className="flex flex-col justify-end pb-1.5">
                <label className="flex items-center gap-2 text-xs font-semibold text-text cursor-pointer">
                  <input
                    type="checkbox"
                    checked={flagship}
                    onChange={(e) => setFlagship(e.target.checked)}
                    className="size-4 rounded accent-accent cursor-pointer"
                  />
                  <span>⭐ Flagship Project</span>
                </label>
              </div>
            </div>

            <div>
              <label htmlFor="project-stack" className={LABEL_CLASS}>
                Tech Stack (comma separated)
              </label>
              <input
                id="project-stack"
                type="text"
                value={stackText}
                onChange={(e) => setStackText(e.target.value)}
                placeholder="Python, FastAPI, Redis, Postgres, Docker"
                className={INPUT_CLASS}
              />
              {parsedStack.length > 0 && (
                <div className="flex flex-wrap gap-1 mt-1.5">
                  {parsedStack.map((tech) => (
                    <span
                      key={tech}
                      className="rounded bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-on-accent-soft"
                    >
                      {tech}
                    </span>
                  ))}
                </div>
              )}
              {parsedStack.length === 0 && (() => {
                const suggested = (
                  (reviewResult as { suggested_stack?: string[] } | null)?.suggested_stack ??
                  (projectQuery.data as { suggested_stack?: string[] } | undefined)?.suggested_stack ??
                  []
                ).filter(Boolean)
                if (suggested.length === 0) return null
                return (
                  <div className="mt-1.5 rounded-md border border-warning/40 bg-warning-soft p-2 text-[11px] text-on-warning-soft space-y-1.5">
                    <p>
                      Tech stack is empty: derived from the write-up, confirm?{' '}
                      <span className="font-mono font-semibold">{suggested.join(', ')}</span>
                    </p>
                    <button
                      type="button"
                      onClick={() => setStackText(suggested.join(', '))}
                      className="rounded border border-border bg-surface px-2 py-0.5 text-[10px] font-semibold text-text hover:bg-surface-raised cursor-pointer"
                    >
                      Use derived tech stack
                    </button>
                  </div>
                )
              })()}
            </div>

            <div>
              <label htmlFor="project-links" className={LABEL_CLASS}>
                Links (URLs separated by comma or newlines)
              </label>
              <textarea
                id="project-links"
                rows={2}
                value={linksText}
                onChange={(e) => setLinksText(e.target.value)}
                placeholder="https://github.com/user/project"
                className={INPUT_CLASS}
              />
            </div>

            <div>
              <div className="flex justify-between items-center mb-1">
                <label htmlFor="project-one-liner" className={LABEL_CLASS}>
                  One-liner Summary
                </label>
                <span className="text-[10px] text-text-muted">{oneLiner.length} / 300</span>
              </div>
              <input
                id="project-one-liner"
                type="text"
                maxLength={300}
                value={oneLiner}
                onChange={(e) => setOneLiner(e.target.value)}
                placeholder="High-throughput distributed job coordinator handling 50k events/sec."
                className={INPUT_CLASS}
              />
            </div>
          </div>
        </div>

        {/* Right Column: Detailed Write-up & Fact Extraction */}
        <div className="lg:col-span-7 space-y-4">
          <div className="rounded-xl border border-border bg-surface p-4 shadow-xs space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">
                  Describe the project in detail
                </h3>
                <p className="text-[11px] text-text-muted">
                  Write everything: problem, architecture, scale numbers, challenges, and results.
                </p>
              </div>

              {/* Live Character Counter */}
              <div className="flex items-center gap-2">
                <span
                  className={`text-xs font-mono font-medium ${
                    detailText.length > 20000 ? 'text-on-danger-soft font-bold' : 'text-text-muted'
                  }`}
                >
                  {detailText.length.toLocaleString()} / 20,000 characters
                </span>
              </div>
            </div>

            {/* Helper Checklist */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 rounded-lg border border-border-subtle bg-surface-raised/40 p-2.5 text-[11px]">
              {CHECKLIST_ITEMS.map((item) => {
                const isCovered =
                  item.id === 'stack'
                    ? parsedStack.length > 0 || /python|react|docker|redis|sql|node|aws|k8s/i.test(detailText)
                    : item.id === 'numbers'
                    ? /\b\d+(?:[\.,]\d+)?\s*(?:%|x|ms|s|k|m|users|rps|qps|gb|tb|req|\$)?\b/i.test(detailText)
                    : detailText.length > 300
                return (
                  <div key={item.id} className="space-y-0.5">
                    <div className="flex items-center gap-1 font-semibold text-text">
                      <span className={isCovered ? 'text-success font-bold' : 'text-text-muted'}>
                        {isCovered ? '✓' : '○'}
                      </span>
                      <span>{item.label}</span>
                    </div>
                    <p className="text-[10px] text-text-muted leading-tight">{item.hint}</p>
                  </div>
                )
              })}
            </div>

            {/* Large Textarea */}
            <div>
              <textarea
                value={detailText}
                onChange={(e) => setDetailText(e.target.value)}
                rows={14}
                placeholder="Start typing your thorough project write-up here. Include the background problem, what you engineered, the architecture, your individual ownership, performance stats, scale metrics, and production results..."
                className="w-full rounded-md border border-border bg-surface p-3 text-xs text-text placeholder:text-text-muted font-sans leading-relaxed focus-visible:ring-2 focus-visible:ring-focus-ring"
              />
            </div>

            {/* Extraction Action Bar */}
            {!isNew && projectId && (
              <div className="pt-2 border-t border-border flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSuggestFacts}
                    disabled={extracting || !detailText.trim()}
                    className={BUTTON_PRIMARY}
                  >
                    {extracting && extractMode === 'gemini' ? (
                      <span className="flex items-center gap-1.5">
                        <Spinner label="Analyzing" /> Extracting Facts…
                      </span>
                    ) : (
                      '✨ Suggest facts from this project'
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={handleSplitSentences}
                    disabled={extracting || !detailText.trim()}
                    className={BUTTON_SECONDARY}
                    title="Deterministic fallback: proposes raw sentences from the write-up without LLM rewriting"
                  >
                    {extracting && extractMode === 'sentences' ? (
                      <span className="flex items-center gap-1.5">
                        <Spinner label="Splitting" /> Splitting…
                      </span>
                    ) : (
                      '✂ Split into candidate sentences'
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() => setShowManualFactForm(!showManualFactForm)}
                    className={BUTTON_SECONDARY}
                  >
                    {showManualFactForm ? 'Hide manual form' : '+ Add fact manually'}
                  </button>
                </div>

                <div className="text-[11px] text-text-muted">
                  <span>~{estimatedInputTokens.toLocaleString()} tokens</span> ·{' '}
                  <span className="italic">1 interactive Gemini call</span>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Manual Fact Form (Pre-filled with Project) */}
      {showManualFactForm && project && (
        <div className="rounded-xl border border-border bg-surface p-4 shadow-xs space-y-3">
          <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">
            Add Fact Manually (Parent: {project.title})
          </h3>
          <FactForm
            entries={[{ id: project.slug, name: project.title }]}
            initial={{
              id: '',
              text: '',
              section: 'project',
              entry_id: project.slug,
            }}
            onSaved={() => {
              setShowManualFactForm(false)
              notify('Fact added to catalog and linked to this project!', 'success')
              void projectQuery.refetch()
            }}
            onCancel={() => setShowManualFactForm(false)}
          />
        </div>
      )}

      {/* Stale Facts Alert & Resolution */}
      {existingFacts.some((f) => f.stale) && (
        <div className="rounded-xl border border-warning/50 bg-warning-soft p-4 text-on-warning-soft shadow-xs space-y-2">
          <div className="flex items-center gap-2">
            <span className="text-base font-bold">⚠</span>
            <h4 className="font-bold text-sm">Write-up changed: Stale facts detected</h4>
          </div>
          <p className="text-xs">
            The write-up text was modified, and the following approved facts no longer match their source quote
            verbatim. They remain stored, but you should re-extract or edit them to restore exact grounding.
          </p>
          <div className="space-y-1.5 pt-1">
            {existingFacts
              .filter((f) => f.stale)
              .map((fact) => (
                <div
                  key={fact.fact_id}
                  className="rounded-lg border border-warning/40 bg-surface p-2.5 text-xs text-text space-y-1"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-semibold">{fact.text}</span>
                    <span className="rounded bg-warning-soft px-1.5 py-0.5 text-[10px] font-bold text-on-warning-soft">
                      Stale
                    </span>
                  </div>
                  <p className="text-[11px] text-text-muted italic">
                    Original quote: "{fact.source_quote}"
                  </p>
                </div>
              ))}
          </div>
        </div>
      )}

      {/* Candidate Facts Review Panel */}
      {reviewResult && (
        <section aria-label="Candidate facts review" className="rounded-xl border border-border bg-surface p-5 shadow-xs space-y-4">
          {/* Boundary Announcement Banner */}
          <div className="rounded-lg border border-accent/30 bg-accent-soft p-3 text-xs text-on-accent-soft">
            <p className="font-semibold">
              ℹ Approved project facts are stored and usable by cover letters, answers and summaries. With
              tailoring mode set to dynamic (Settings &gt; Tailoring) they also appear as new project blocks on a
              tailored resume, in your template’s own style; in classic mode they stay as bullets under entries
              that already exist in the base resume.
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
            <div>
              <h3 className="text-base font-bold text-text">Review Candidate Facts</h3>
              <p className="text-xs text-text-muted mt-0.5">
                Every candidate is deterministically verified against your write-up and tech stack before display.
                Approve to save into your shared fact catalog.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-success">
                ✓ {reviewResult.valid_count} Valid
              </span>
              <span className="text-xs text-text-muted">·</span>
              <span className="text-xs font-semibold text-on-danger-soft">
                ✕ {reviewResult.rejected_count} Rejected by rules
              </span>
              {reviewResult.valid_candidates.length > 0 && (() => {
                const totalValid = reviewResult.valid_candidates.length
                const cleanCount = reviewResult.valid_candidates.filter((vc) => !(vc.warnings && vc.warnings.length > 0)).length
                const label =
                  cleanCount === totalValid
                    ? `Approve All Valid (${totalValid})`
                    : `Approve All Valid (${cleanCount} of ${totalValid})`
                return (
                  <button
                    type="button"
                    onClick={handleApproveAllValid}
                    disabled={approveAllMutation.isPending}
                    className={BUTTON_PRIMARY}
                  >
                    {approveAllMutation.isPending ? 'Approving…' : label}
                  </button>
                )
              })()}
            </div>
          </div>

          {/* Valid Candidates */}
          {reviewResult.valid_candidates.length === 0 ? (
            <p className="text-xs text-text-muted py-2">No more valid candidate facts to review.</p>
          ) : (
            <div className="space-y-3">
              <h4 className="text-xs font-bold uppercase tracking-wider text-text-muted">
                Valid Candidate Facts ({reviewResult.valid_candidates.length})
              </h4>

              {reviewResult.valid_candidates.map((item, idx) => {
                const candidate = item.candidate
                const isEditing = editingCandidateIndex === idx

                return (
                  <div
                    key={idx}
                    className="rounded-xl border border-border bg-surface-raised/30 p-3.5 text-xs text-text space-y-2.5 transition-all hover:border-accent/40"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="flex-1 space-y-1">
                        {isEditing ? (
                          <div className="space-y-2">
                            <textarea
                              value={editingCandidateText}
                              onChange={(e) => setEditingCandidateText(e.target.value)}
                              rows={2}
                              className={INPUT_CLASS}
                            />
                            <div className="flex gap-2">
                              <button
                                type="button"
                                onClick={() => handleSaveEditedCandidate(idx)}
                                className={BUTTON_PRIMARY}
                              >
                                Save &amp; Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingCandidateIndex(null)}
                                className={BUTTON_SECONDARY}
                              >
                                Cancel
                              </button>
                            </div>
                          </div>
                        ) : (
                          <p className="text-sm font-semibold text-text leading-snug">{candidate.text}</p>
                        )}

                        {/* Highlighted Evidence Quote */}
                        {candidate.evidence_quote && (
                          <div className="rounded-md border border-border-subtle bg-surface px-2.5 py-1.5 text-[11px] text-text-muted">
                            <span className="font-semibold text-text">Source quote:</span> “
                            <span className="text-accent font-medium">{candidate.evidence_quote}</span>”
                          </div>
                        )}
                      </div>

                      {/* Action Buttons */}
                      {!isEditing && (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() =>
                              handleApproveCandidate(candidate, candidate.evidence_quote)
                            }
                            disabled={approveFactMutation.isPending}
                            className={BUTTON_PRIMARY}
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingCandidateIndex(idx)
                              setEditingCandidateText(candidate.text)
                            }}
                            className={BUTTON_SECONDARY}
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRejectCandidate(candidate)}
                            className={BUTTON_SECONDARY}
                          >
                            Reject
                          </button>
                        </div>
                      )}
                    </div>

                    {/* Metadata Chips: Metric, Skills, Style Tags, Duplicate Warning */}
                    <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-border-subtle text-[11px]">
                      {candidate.metric && (
                        <span className="rounded bg-success-soft px-1.5 py-0.5 font-bold text-on-success-soft border border-success/30">
                          Metric: {candidate.metric}
                        </span>
                      )}
                      {candidate.style_tags.map((st) => (
                        <span
                          key={st}
                          className="rounded bg-accent-soft px-1.5 py-0.5 font-medium text-on-accent-soft"
                        >
                          #{st}
                        </span>
                      ))}
                      {candidate.skills.map((sk) => (
                        <span
                          key={sk}
                          className="rounded bg-surface-raised px-1.5 py-0.5 text-text-muted border border-border-subtle"
                        >
                          {sk}
                        </span>
                      ))}
                      {(item.warnings ?? []).map((w) => (
                        <span
                          key={w}
                          role="alert"
                          className="rounded bg-warning-soft px-1.5 py-0.5 font-bold text-on-warning-soft border border-warning/40"
                        >
                          ⚠ {w}
                        </span>
                      ))}
                      {item.is_duplicate && (
                        <span className="rounded bg-warning-soft px-1.5 py-0.5 font-bold text-on-warning-soft border border-warning/40">
                          Near-duplicate of existing fact #{item.duplicate_fact_id}
                        </span>
                      )}
                    </div>

                    {/* Variants if present */}
                    {candidate.variants && candidate.variants.length > 0 && (
                      <details className="text-[11px] text-text-muted cursor-pointer pt-1">
                        <summary className="font-medium hover:text-text">
                          Variants ({candidate.variants.length})
                        </summary>
                        <div className="mt-1 space-y-1 pl-3 border-l-2 border-border">
                          {candidate.variants.map((v, vidx) => (
                            <p key={vidx}>• {v}</p>
                          ))}
                        </div>
                      </details>
                    )}
                    {/* Dropped variants (v24 Part C) */}
                    {item.dropped_variants && item.dropped_variants.length > 0 && (
                      <details className="text-[11px] text-on-warning-soft cursor-pointer pt-1" data-testid="dropped-variants">
                        <summary className="font-medium">
                          Dropped variants ({item.dropped_variants.length})
                        </summary>
                        <div className="mt-1 space-y-1 pl-3 border-l-2 border-warning/40">
                          {item.dropped_variants.map((dv, dvidx) => (
                            <div key={dvidx}>
                              <p className="line-through opacity-80">{dv.variant}</p>
                              <p className="text-[10px]">
                                Reason ({dv.rule_broken || 'invalid'}): {dv.problems.join('; ')}
                              </p>
                            </div>
                          ))}
                        </div>
                      </details>
                    )}
                  </div>
                )
              })}
            </div>
          )}

          {/* Rejected Candidates List (Deterministic Rule Violations) */}
          {reviewResult.rejected_candidates.length > 0 && (
            <div className="space-y-3 pt-3 border-t border-border">
              <h4 className="text-xs font-bold uppercase tracking-wider text-on-danger-soft">
                Rejected Candidates ({reviewResult.rejected_candidates.length}) — Broken Rules
              </h4>
              <p className="text-[11px] text-text-muted">
                These generated candidates were caught and rejected by deterministic verification (unsupported claims,
                missing source quotes, or invented numbers). Nothing breaks silent.
              </p>

              <div className="space-y-2">
                {reviewResult.rejected_candidates.map((broken, bidx) => (
                  <div
                    key={bidx}
                    className="rounded-lg border border-danger/30 bg-danger-soft/30 p-3 text-xs space-y-1.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-semibold text-text">{broken.candidate.text}</p>
                      <button
                        type="button"
                        onClick={() => handleDismissBrokenCandidate(broken.candidate.text)}
                        className="text-text-muted hover:text-text cursor-pointer text-xs"
                      >
                        Dismiss
                      </button>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-danger-soft px-1.5 py-0.5 font-bold text-on-danger-soft border border-danger/40">
                        Rule broken: {broken.rule_broken || 'Validation failed'}
                      </span>
                    </div>

                    {broken.problems.length > 0 && (
                      <ul className="text-[11px] text-on-danger-soft space-y-0.5 pl-3 list-disc">
                        {broken.problems.map((p, pidx) => (
                          <li key={pidx}>{p}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Approved Project Facts Catalog */}
      {project && (
        <section aria-label="Approved facts for this project" className="rounded-xl border border-border bg-surface p-5 shadow-xs space-y-3">
          <div className="flex items-center justify-between border-b border-border pb-2">
            <div>
              <h3 className="text-sm font-bold text-text">
                Approved Facts for this Project ({existingFacts.length})
              </h3>
              <p className="text-xs text-text-muted mt-0.5">
                Linked via <span className="font-mono">project_facts</span> with{' '}
                <span className="font-mono">source = project:{project.id}</span>
              </p>
            </div>
          </div>

          {existingFacts.length === 0 ? (
            <p className="text-xs text-text-muted py-3">
              No approved facts yet. Use "Suggest facts from this project" or "+ Add fact manually" above.
            </p>
          ) : (
            <div className="space-y-2">
              {existingFacts.map((fact) => (
                <div
                  key={fact.fact_id}
                  className={`rounded-lg border p-3 text-xs space-y-1.5 ${
                    fact.stale
                      ? 'border-warning/50 bg-warning-soft/30'
                      : 'border-border bg-surface hover:bg-surface-raised/30'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10px] text-text-muted">
                          #{fact.fact_id}
                        </span>
                        {fact.stale ? (
                          <span className="rounded bg-warning-soft px-1.5 py-0.2 text-[10px] font-bold text-on-warning-soft">
                            Stale
                          </span>
                        ) : (
                          <span className="rounded bg-success-soft px-1.5 py-0.2 text-[10px] font-bold text-on-success-soft">
                            Approved ✓
                          </span>
                        )}
                        {fact.metric && (
                          <span className="rounded bg-surface-raised px-1.5 py-0.2 text-[10px] font-semibold text-text">
                            {fact.metric}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setRelabelingFactId(fact.fact_id)
                            setRelabelingMetricValue(fact.metric || '')
                          }}
                          className="text-[10px] text-accent hover:underline cursor-pointer"
                          data-testid={`relabel-metric-${fact.fact_id}`}
                        >
                          {fact.metric ? 'Re-label metric' : 'Set metric'}
                        </button>
                      </div>
                      {relabelingFactId === fact.fact_id && (
                        <div className="flex flex-wrap items-center gap-1.5 pt-1">
                          <input
                            type="text"
                            value={relabelingMetricValue}
                            onChange={(e) => setRelabelingMetricValue(e.target.value)}
                            placeholder="e.g. 40 interactive calls per day (or leave blank to clear)"
                            aria-label="Fact metric label"
                            className="rounded border border-border bg-surface px-2 py-1 text-[11px] text-text w-64"
                          />
                          <button
                            type="button"
                            disabled={relabelMetricMutation.isPending}
                            onClick={async () => {
                              try {
                                await relabelMetricMutation.mutateAsync({
                                  projectId: project.id,
                                  factId: fact.fact_id,
                                  metric: relabelingMetricValue.trim(),
                                })
                                notify(relabelingMetricValue.trim() ? 'Metric updated.' : 'Metric cleared.', 'success')
                                setRelabelingFactId(null)
                              } catch (err) {
                                notify(err instanceof Error ? err.message : 'Failed to update metric.', 'error')
                              }
                            }}
                            className="rounded bg-accent px-2 py-1 text-[10px] font-semibold text-on-accent cursor-pointer"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            disabled={relabelMetricMutation.isPending}
                            onClick={async () => {
                              try {
                                await relabelMetricMutation.mutateAsync({
                                  projectId: project.id,
                                  factId: fact.fact_id,
                                  metric: '',
                                })
                                notify('Metric cleared.', 'success')
                                setRelabelingFactId(null)
                              } catch (err) {
                                notify(err instanceof Error ? err.message : 'Failed to clear metric.', 'error')
                              }
                            }}
                            className="rounded border border-border bg-surface px-2 py-1 text-[10px] text-text cursor-pointer"
                          >
                            Clear
                          </button>
                          <button
                            type="button"
                            onClick={() => setRelabelingFactId(null)}
                            className="rounded px-2 py-1 text-[10px] text-text-muted hover:text-text cursor-pointer"
                          >
                            Cancel
                          </button>
                        </div>
                      )}
                      <p className="font-medium text-text">{fact.text}</p>
                    </div>
                  </div>

                  {fact.source_quote && (
                    <p className="text-[11px] text-text-muted italic border-l-2 border-border pl-2">
                      “{fact.source_quote}”
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  )
}

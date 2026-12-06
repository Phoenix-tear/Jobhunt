import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { requestJson } from '../api/client'
import type { SetupState, ReadinessChecklist } from '../api/types'
import { FactForm, type FactEntryOption } from './settings/FactForm'

export interface WizardStep {
  id: string
  label: string
}

const WIZARD_STEPS: WizardStep[] = [
  { id: 'welcome', label: 'Welcome' },
  { id: 'gemini', label: 'Gemini Key' },
  { id: 'budget', label: 'Budget' },
  { id: 'resumes', label: 'Resumes' },
  { id: 'facts', label: 'Facts Review' },
  { id: 'profile', label: 'Target Profile' },
  { id: 'sources', label: 'Job Sources' },
  { id: 'schedule', label: 'Schedule' },
  { id: 'gmail', label: 'Gmail (Optional)' },
  { id: 'finish', label: 'Ready to Hunt' },
]

export function SetupWizardPage() {
  const navigate = useNavigate()
  const [currentStepIndex, setCurrentStepIndex] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Gemini state
  const [geminiKey, setGeminiKey] = useState('')
  const [showKey, setShowKey] = useState(false)
  const [keyTestStatus, setKeyTestStatus] = useState<{ testing: boolean; result?: any; error?: string }>({ testing: false })

  // Budget state (Free: 20/15/$1.00, Paid: 60/40/$5.00)
  const [budgetPreset, setBudgetPreset] = useState<'free' | 'paid' | 'custom'>('free')
  const [dailyCalls, setDailyCalls] = useState(20)
  const [interactiveCalls, setInteractiveCalls] = useState(15)
  const [monthlyUsd, setMonthlyUsd] = useState(1.0)

  // Resumes state
  const [uploadedBases, setUploadedBases] = useState<any[]>([])
  const [uploadingResume, setUploadingResume] = useState(false)
  const [uploadValidation, setUploadValidation] = useState<any | null>(null)
  const [buildProgress, setBuildProgress] = useState<any | null>(null)

  // Facts state
  const [facts, setFacts] = useState<any[]>([])
  const [factEntries, setFactEntries] = useState<FactEntryOption[]>([])
  const [addingFact, setAddingFact] = useState(false)
  const [factsHash, setFactsHash] = useState<string | null>(null)
  const [usedCount, setUsedCount] = useState<number>(0)
  const [unusedCount, setUnusedCount] = useState<number>(0)
  const [editingFactId, setEditingFactId] = useState<string | null>(null)
  const [editingFactText, setEditingFactText] = useState('')

  // Summary variants state
  const [suggestedSummaries, setSuggestedSummaries] = useState<any[]>([])
  const [suggestingSummaries, setSuggestingSummaries] = useState(false)
  const [summariesApproved, setSummariesApproved] = useState(false)

  // Profile state
  const [educationStage, setEducationStage] = useState('undergraduate')
  const [graduationYear, setGraduationYear] = useState('2026')
  const [selectedFamilies, setSelectedFamilies] = useState<string[]>(['fullstack', 'ai_ml'])
  const [familyPresets, setFamilyPresets] = useState<any[]>([])
  const [roleDescription, setRoleDescription] = useState('')
  const [suggestingRoles, setSuggestingRoles] = useState(false)
  const [showCustomRole, setShowCustomRole] = useState(false)
  const [customRole, setCustomRole] = useState({ id: '', label: '', keywords: '', title_patterns: '' })
  const [targetLocation, setTargetLocation] = useState('India, Remote')
  const [remotePreference, setRemotePreference] = useState('remote_or_hybrid')

  // Application answers state
  const [workAuth, setWorkAuth] = useState(true)
  const [sponsorship, setSponsorship] = useState(false)
  const [linkedinUrl, setLinkedinUrl] = useState('')
  const [githubUrl, setGithubUrl] = useState('')

  // Sources state & company discovery
  const [sourcesState, setSourcesState] = useState<Record<string, boolean>>({
    simplify: true,
    openroles: true,
    startup_jobs: true,
    ashby: true,
    greenhouse: true,
    lever: true,
    workable: true,
    smartrecruiters: true,
  })
  const [companyUrl, setCompanyUrl] = useState('')
  const [discoveringCompany, setDiscoveringCompany] = useState(false)
  const [discoveredCompany, setDiscoveredCompany] = useState<any | null>(null)

  // First ingest state & Ollama status
  const [ingesting, setIngesting] = useState(false)
  const [ingestProgress, setIngestProgress] = useState<any | null>(null)
  const [ingestResult, setIngestResult] = useState<any | null>(null)
  const [readiness, setReadiness] = useState<ReadinessChecklist | null>(null)
  const [ollamaOnline, setOllamaOnline] = useState<boolean>(false)
  const [scheduleTimezone, setScheduleTimezone] = useState<string>('auto')
  const [detectedTimezone, setDetectedTimezone] = useState<string>('UTC')
  const [effectiveTimezone, setEffectiveTimezone] = useState<string>('UTC')
  const [availableTimezones, setAvailableTimezones] = useState<string[]>([
    'auto',
    'Asia/Kolkata',
    'America/New_York',
    'America/Chicago',
    'America/Los_Angeles',
    'Europe/London',
    'Europe/Berlin',
    'Asia/Singapore',
    'Asia/Tokyo',
    'UTC',
  ])

  useEffect(() => {
    // Fetch initial setup state & readiness
    requestJson<SetupState>('/api/setup/state')
      .then((state) => {
        const found = WIZARD_STEPS.findIndex((s) => s.id === state.step)
        if (found >= 0) {
          setCurrentStepIndex(found)
          if (state.step === 'facts') loadFacts()
          if (state.step === 'finish') loadReadiness()
        }
      })
      .catch(() => {})

    // Load family presets
    requestJson<{ presets: any[] }>('/api/profile/role-families/presets')
      .then((res) => setFamilyPresets(res.presets || []))
      .catch(() => {})

    // Check existing resumes
    requestJson<{ bases: any[] }>('/api/resumes/bases')
      .then((res) => setUploadedBases(res.bases || []))
      .catch(() => {})

    // Load detected & configured timezone
    requestJson<any>('/api/settings/schedule')
      .then((res) => {
        if (res.detected_timezone) setDetectedTimezone(res.detected_timezone)
        if (res.timezone) setEffectiveTimezone(res.timezone)
        if (res.configured_timezone || res.timezone) {
          setScheduleTimezone(res.configured_timezone || res.timezone || 'auto')
        }
        if (Array.isArray(res.available_timezones) && res.available_timezones.length > 0) {
          setAvailableTimezones(res.available_timezones)
        }
      })
      .catch(() => {})
  }, [])

  // Sync step changes with backend
  const goToStep = async (index: number) => {
    if (index < 0 || index >= WIZARD_STEPS.length) return
    setCurrentStepIndex(index)
    setError(null)
    const step = WIZARD_STEPS[index]
    if (!step) return
    const stepId = step.id
    try {
      await requestJson('/api/setup/step', {
        method: 'POST',
        body: JSON.stringify({ step: stepId }),
      })
    } catch {
      // non-blocking
    }

    if (stepId === 'facts') {
      loadFacts()
    } else if (stepId === 'finish') {
      loadReadiness()
    }
  }

  const loadFacts = async () => {
    try {
      const res = await requestJson<{ facts: any[]; entries?: FactEntryOption[]; facts_hash?: string; used_count?: number; unused_count?: number }>('/api/facts')
      setFacts(res.facts || [])
      setFactEntries(res.entries || [])
      if (res.facts_hash) setFactsHash(res.facts_hash)
      if (res.used_count !== undefined) setUsedCount(res.used_count)
      if (res.unused_count !== undefined) setUnusedCount(res.unused_count)
    } catch {
      setFacts([])
    }
  }

  const loadReadiness = async () => {
    try {
      const res = await requestJson<any>('/api/health')
      if (res.readiness) setReadiness(res.readiness)
      if (res.ollama_online !== undefined) setOllamaOnline(Boolean(res.ollama_online))
    } catch {
      // ignore
    }
  }

  // Option B: Enter Demo Mode
  const handleEnterDemo = async () => {
    setLoading(true)
    setError(null)
    try {
      await requestJson('/api/setup/demo/enter', { method: 'POST' })
      navigate('/today')
    } catch (err: any) {
      setError(err.message || 'Failed to enter demo mode')
      setLoading(false)
    }
  }

  // Gemini key test & save
  const handleTestKey = async () => {
    setKeyTestStatus({ testing: true })
    try {
      const res = await requestJson<any>('/api/settings/test-gemini-key', {
        method: 'POST',
        body: JSON.stringify({ key: geminiKey }),
      })
      setKeyTestStatus({ testing: false, result: res })
    } catch (err: any) {
      setKeyTestStatus({ testing: false, error: err.message || 'API key test failed' })
    }
  }

  const handleSaveGemini = async () => {
    if (!geminiKey.trim()) {
      goToStep(currentStepIndex + 1)
      return
    }
    setLoading(true)
    try {
      await requestJson('/api/settings/gemini-key', {
        method: 'POST',
        body: JSON.stringify({ key: geminiKey }),
      })
      goToStep(currentStepIndex + 1)
    } catch (err: any) {
      setError(err.message || 'Failed to save Gemini key')
    } finally {
      setLoading(false)
    }
  }

  // Budget preset saving
  const handleSaveBudget = async () => {
    setLoading(true)
    try {
      await requestJson('/api/settings/budget', {
        method: 'POST',
        body: JSON.stringify({
          preset: budgetPreset,
          daily_pipeline_calls: dailyCalls,
          daily_interactive_calls: interactiveCalls,
          monthly_budget_usd: monthlyUsd,
        }),
      })
      goToStep(currentStepIndex + 1)
    } catch (err: any) {
      setError(err.message || 'Failed to save budget settings')
    } finally {
      setLoading(false)
    }
  }

  // Resume upload handling
  const handleResumeUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (!file.name.endsWith('.tex')) {
      setError('Only .tex LaTeX files are supported')
      return
    }
    setUploadingResume(true)
    setError(null)
    setBuildProgress(null)
    const formData = new FormData()
    formData.append('file', file)
    formData.append('base_id', file.name.replace(/\.tex$/i, ''))

    try {
      const res = await requestJson<any>('/api/resumes/upload', {
        method: 'POST',
        body: formData,
      })
      setUploadValidation(res.validation)
      if (res.job_id) {
        const timer = setInterval(async () => {
          try {
            const p = await requestJson<any>(`/api/resumes/build-progress?job_id=${res.job_id}`)
            setBuildProgress(p)
            if (p.status === 'completed' || p.status === 'failed') {
              clearInterval(timer)
            }
          } catch {
            clearInterval(timer)
          }
        }, 800)
      }
      // refresh bases
      const basesRes = await requestJson<{ bases: any[] }>('/api/resumes/bases')
      setUploadedBases(basesRes.bases || [])
    } catch (err: any) {
      setError(err.message || 'Upload failed')
    } finally {
      setUploadingResume(false)
    }
  }

  // Facts tick / edit
  const handleToggleFact = async (id: string, currentTicked: boolean) => {
    try {
      await requestJson('/api/facts/tick', {
        method: 'POST',
        body: JSON.stringify({ fact_ids: [id], ticked: !currentTicked }),
      })
      setFacts((prev) => {
        const next = prev.map((f) => (f.id === id ? { ...f, ticked: !currentTicked } : f))
        const used = next.filter((f) => f.ticked).length
        setUsedCount(used)
        setUnusedCount(next.length - used)
        return next
      })
    } catch (err: any) {
      setError(err.message || 'Failed to update fact')
    }
  }

  const handleBulkToggleFacts = async (ticked: boolean) => {
    try {
      await requestJson('/api/facts/bulk-tick', {
        method: 'POST',
        body: JSON.stringify({ ticked }),
      })
      setFacts((prev) => {
        const next = prev.map((f) => ({ ...f, ticked }))
        setUsedCount(ticked ? next.length : 0)
        setUnusedCount(ticked ? 0 : next.length)
        return next
      })
    } catch (err: any) {
      setError(err.message || 'Failed to bulk-update facts')
    }
  }

  const handleSaveFactEdit = async (id: string) => {
    if (!editingFactText.trim()) return
    try {
      const res = await requestJson<any>('/api/facts/edit', {
        method: 'POST',
        body: JSON.stringify({ fact_id: id, text: editingFactText }),
      })
      setFacts((prev) =>
        prev.map((f) =>
          f.id === id ? { ...f, id: res.new_id, text: res.text, edited: true } : f
        )
      )
      setEditingFactId(null)
    } catch (err: any) {
      setError(err.message || 'Failed to save edit')
    }
  }

  // Summary variants handlers
  const handleSuggestSummaries = async () => {
    setSuggestingSummaries(true)
    setError(null)
    try {
      const res = await requestJson<{ variants: any[] }>('/api/profile/suggest-summaries', {
        method: 'POST',
        body: JSON.stringify({ base: 'ai' }),
      })
      setSuggestedSummaries(res.variants || [])
    } catch (err: any) {
      setError(err.message || 'Failed to suggest summaries: review and tick facts first')
    } finally {
      setSuggestingSummaries(false)
    }
  }

  const handleApproveSummaries = async () => {
    try {
      await requestJson('/api/profile/summaries', {
        method: 'POST',
        body: JSON.stringify({ variants: suggestedSummaries }),
      })
      setSummariesApproved(true)
    } catch (err: any) {
      setError(err.message || 'Failed to save summaries')
    }
  }

  // Role family suggestion & custom family
  const handleSuggestRoleFamilies = async () => {
    if (!roleDescription.trim()) return
    setSuggestingRoles(true)
    setError(null)
    try {
      const res = await requestJson<{ role_families: any[] }>('/api/profile/suggest-role-families', {
        method: 'POST',
        body: JSON.stringify({ description: roleDescription }),
      })
      const newFamilies = res.role_families || []
      if (newFamilies.length > 0) {
        setFamilyPresets((prev) => {
          const ids = new Set(prev.map((p) => p.id))
          const toAdd = newFamilies.filter((f) => !ids.has(f.id))
          return [...prev, ...toAdd]
        })
        setSelectedFamilies((prev) => Array.from(new Set([...prev, ...newFamilies.map((f) => f.id)])))
      }
    } catch (err: any) {
      setError(err.message || 'Failed to suggest role families')
    } finally {
      setSuggestingRoles(false)
    }
  }

  const handleAddCustomRole = () => {
    if (!customRole.id.trim() || !customRole.label.trim()) return
    const id = customRole.id.toLowerCase().replace(/[^a-z0-9_]/g, '_')
    const newEntry = {
      id,
      label: customRole.label.trim(),
      keywords: customRole.keywords.split(',').map((k) => k.trim()).filter(Boolean),
      title_patterns: customRole.title_patterns.split(',').map((p) => p.trim()).filter(Boolean),
      recipe: 'fullstack',
    }
    setFamilyPresets((prev) => [...prev, newEntry])
    setSelectedFamilies((prev) => [...prev, id])
    setShowCustomRole(false)
    setCustomRole({ id: '', label: '', keywords: '', title_patterns: '' })
  }

  // Company ATS discovery handler
  const handleDiscoverCompany = async () => {
    if (!companyUrl.trim()) return
    setDiscoveringCompany(true)
    setError(null)
    try {
      const res = await requestJson<any>('/api/settings/discover-company', {
        method: 'POST',
        body: JSON.stringify({ url: companyUrl }),
      })
      setDiscoveredCompany(res)
    } catch (err: any) {
      setError(err.message || 'Could not discover company ATS')
    } finally {
      setDiscoveringCompany(false)
    }
  }

  // Profile save
  const handleSaveProfile = async () => {
    setLoading(true)
    try {
      // Flat keys that match data/profile/application_answers.yaml; only these keys change, comments and the rest stay.
      await requestJson('/api/profile/application-answers', {
        method: 'PUT',
        body: JSON.stringify({
          work_authorization_india: Boolean(workAuth),
          needs_sponsorship_elsewhere: Boolean(sponsorship),
          ...(linkedinUrl.trim() ? { linkedin_url: linkedinUrl.trim() } : {}),
          ...(githubUrl.trim() ? { github_url: githubUrl.trim() } : {}),
        }),
      })
      goToStep(currentStepIndex + 1)
    } catch (err: any) {
      setError(err.message || 'Failed to save profile')
    } finally {
      setLoading(false)
    }
  }

  // Run first ingest with polling
  const handleRunFirstIngest = async () => {
    setIngesting(true)
    setError(null)
    setIngestResult(null)
    try {
      const res = await requestJson<any>('/api/setup/first-ingest', { method: 'POST' })
      setIngestProgress(res)
      const timer = setInterval(async () => {
        try {
          const p = await requestJson<any>('/api/setup/ingest-progress')
          setIngestProgress(p)
          if (p.status === 'completed' || p.status === 'failed') {
            clearInterval(timer)
            setIngesting(false)
            setIngestResult(p)
            loadReadiness()
          }
        } catch {
          clearInterval(timer)
          setIngesting(false)
        }
      }, 800)
    } catch (err: any) {
      setError(err.message || 'Ingest encountered an error')
      setIngesting(false)
    }
  }

  const handleCancelFirstIngest = async () => {
    try {
      await requestJson('/api/setup/ingest-cancel', { method: 'POST' })
      setIngesting(false)
      setIngestProgress((prev: any) => prev ? { ...prev, status: 'cancelled', message: 'Cancelled by user' } : null)
    } catch {
      // ignore
    }
  }

  // Finish setup
  const handleCompleteSetup = async () => {
    setLoading(true)
    try {
      await requestJson('/api/setup/complete', { method: 'POST' })
      navigate('/today')
    } catch (err: any) {
      setError(err.message || 'Failed to mark setup complete')
      setLoading(false)
    }
  }

  const currentStep: WizardStep = WIZARD_STEPS[currentStepIndex] ?? WIZARD_STEPS[0]!

  return (
    <div className="min-h-screen bg-background text-text flex flex-col justify-between">
      <div className="max-w-4xl mx-auto w-full px-4 py-8">
        {/* Header / Brand */}
        <div className="flex items-center justify-between border-b border-border pb-4 mb-6">
          <div className="flex items-center gap-3">
            <span className="grid size-9 place-items-center rounded-xl bg-accent text-base font-bold text-on-accent shadow-xs">
              j
            </span>
            <div>
              <h1 className="text-xl font-bold tracking-tight text-text">jobhunt setup wizard</h1>
              <p className="text-xs text-text-muted mt-0.5">Configure your local pipeline from your browser</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleEnterDemo}
            disabled={loading}
            className="rounded-md border border-warning/50 bg-warning-soft px-3 py-1.5 text-xs font-semibold text-on-warning-soft hover:opacity-90 transition-colors cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            🎮 Try Demo Mode Instead
          </button>
        </div>

        {/* Progress Bar & Steps Indicator */}
        <div className="mb-8">
          <div className="flex items-center justify-between text-xs font-medium text-text-muted mb-2">
            <span>Step {currentStepIndex + 1} of {WIZARD_STEPS.length}: {currentStep.label}</span>
            <span className="font-mono">{Math.round(((currentStepIndex + 1) / WIZARD_STEPS.length) * 100)}% Complete</span>
          </div>
          <div className="w-full bg-surface-raised border border-border-subtle h-2 rounded-full overflow-hidden">
            <div
              className="bg-accent h-full transition-all duration-300 rounded-full"
              style={{ width: `${((currentStepIndex + 1) / WIZARD_STEPS.length) * 100}%` }}
            />
          </div>
          <div className="hidden sm:flex flex-wrap justify-between items-center mt-3 text-[11px] gap-1">
            {WIZARD_STEPS.map((s, idx) => (
              <button
                key={s.id}
                type="button"
                onClick={() => goToStep(idx)}
                className={`px-2 py-1 rounded-md transition-colors whitespace-nowrap cursor-pointer focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  idx === currentStepIndex
                    ? 'font-bold text-on-accent-soft bg-accent-soft border border-accent/40 shadow-xs'
                    : idx < currentStepIndex
                    ? 'text-text hover:bg-surface-raised'
                    : 'text-text-muted'
                }`}
              >
                {idx + 1}. {s.label}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div role="alert" className="mb-6 rounded-xl border border-danger/40 bg-danger-soft p-4 text-sm font-medium text-on-danger-soft shadow-xs">
            {error}
          </div>
        )}

        {/* Step 0: Welcome */}
        {currentStep.id === 'welcome' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <h2 className="text-2xl font-bold text-text">Welcome to jobhunt</h2>
            <p className="text-sm text-text-muted leading-relaxed">
              jobhunt is your private, automated, locally hosted job searching and resume tailoring copilot.
              Everything runs locally on your machine—your API keys, tailored resumes, and personal facts never leave your computer.
            </p>

            {/* Cost, Privacy, Time explanations */}
            <div className="grid sm:grid-cols-3 gap-3 p-4 rounded-xl border border-border bg-surface-raised/40 text-xs">
              <div>
                <span className="font-bold text-text block mb-1">💰 Cost</span>
                <span className="text-text-muted">Completely free or under $1–$5/month with hard spending caps and zero unexpected charges.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-1">🔒 Privacy</span>
                <span className="text-text-muted">Runs 100% locally on your machine—your API keys, resumes, and personal facts never leave your computer.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-1">⏱ Time</span>
                <span className="text-text-muted">Takes about 3 to 5 minutes to set up, after which ingestion and matching run automatically in the background.</span>
              </div>
            </div>

            <div className="grid sm:grid-cols-2 gap-4 mt-6">
              <div
                onClick={() => goToStep(1)}
                className="p-5 rounded-xl border-2 border-accent bg-accent-soft text-text hover:opacity-95 transition-all cursor-pointer flex flex-col justify-between shadow-xs"
              >
                <div>
                  <div className="size-8 rounded-lg bg-accent text-on-accent font-bold grid place-items-center mb-3">1</div>
                  <h3 className="font-bold text-base text-text">Set Up My Own Job Hunt</h3>
                  <p className="text-xs text-text-muted mt-2 leading-relaxed">
                    Configure your Gemini API key, upload your LaTeX resume, review your verified facts, and pick your target role families.
                  </p>
                </div>
                <span className="mt-4 text-xs font-semibold text-accent">Start wizard →</span>
              </div>

              <div
                onClick={handleEnterDemo}
                className="p-5 rounded-xl border border-border bg-surface-raised/40 hover:border-warning transition-all cursor-pointer flex flex-col justify-between shadow-xs"
              >
                <div>
                  <div className="size-8 rounded-lg bg-warning text-on-warning font-bold grid place-items-center mb-3">2</div>
                  <h3 className="font-bold text-base text-text">Try Demo Mode (Alex Chen)</h3>
                  <p className="text-xs text-text-muted mt-2 leading-relaxed">
                    Instant sandbox with pre-seeded jobs, sample systems &amp; data engineering resumes, and a mock deterministic LLM client. Zero setup required ($0 spend).
                  </p>
                </div>
                <span className="mt-4 text-xs font-semibold text-warning">Launch sandbox →</span>
              </div>
            </div>
          </div>
        )}

        {/* Step 1: Gemini API Key */}
        {currentStep.id === 'gemini' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">1. Gemini API Key &amp; Models</h2>
              <p className="text-sm text-text-muted mt-1">
                Your key is saved in <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">.secrets/gemini_api_key</code> with owner-only filesystem permissions. It is never written to git, database, logs, or browser storage.
              </p>
            </div>

            {/* Cost, Privacy, Time explanations */}
            <div className="grid sm:grid-cols-3 gap-3 p-3.5 rounded-xl border border-border bg-surface-raised/40 text-xs">
              <div>
                <span className="font-bold text-text block mb-0.5">💰 Cost</span>
                <span className="text-text-muted">Google AI Studio provides a generous free tier for Gemini with no credit card required.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-0.5">🔒 Privacy</span>
                <span className="text-text-muted">Your key is saved locally in .secrets/ with owner-only ACL permissions and never leaves your computer.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-0.5">⏱ Time</span>
                <span className="text-text-muted">Takes about 30 seconds to paste or test your key.</span>
              </div>
            </div>

            <div className="space-y-3">
              <label className="block text-xs font-semibold uppercase tracking-wider text-text-muted">
                Gemini API Key
              </label>
              <div className="flex gap-2">
                <input
                  type={showKey ? 'text' : 'password'}
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                  placeholder="AIzaSy..."
                  className="flex-1 rounded-md border border-border bg-surface px-3 py-2 text-sm font-mono text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring"
                />
                <button
                  type="button"
                  onClick={() => setShowKey(!showKey)}
                  className="px-3 py-2 text-xs border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  {showKey ? 'Hide' : 'Show'}
                </button>
                <button
                  type="button"
                  onClick={handleTestKey}
                  disabled={keyTestStatus.testing || !geminiKey.trim()}
                  className="px-4 py-2 text-xs font-semibold rounded-md bg-surface-raised border border-border text-text hover:bg-surface-raised/80 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  {keyTestStatus.testing ? 'Testing…' : 'Test Key'}
                </button>
              </div>

              <div className="flex justify-between items-center text-xs text-text-muted">
                <span>Don't have a key yet?</span>
                <a
                  href="https://aistudio.google.com/app/apikey"
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent hover:underline font-medium"
                >
                  Get a free key from Google AI Studio →
                </a>
              </div>

              {keyTestStatus.result && (
                <div className="p-3 bg-success-soft border border-success/40 rounded-md text-xs text-on-success-soft shadow-xs font-medium">
                  ✓ Key valid! Available models: {keyTestStatus.result.models?.slice(0, 4).join(', ')}…
                </div>
              )}
              {keyTestStatus.error && (
                <div className="p-3 bg-danger-soft border border-danger/40 rounded-md text-xs text-on-danger-soft shadow-xs font-medium">
                  ✕ Key test failed: {keyTestStatus.error}
                </div>
              )}
            </div>

            <div className="pt-4 flex justify-between">
              <button
                type="button"
                onClick={() => goToStep(0)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <button
                type="button"
                onClick={handleSaveGemini}
                disabled={loading}
                className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Save &amp; Continue →
              </button>
            </div>
          </div>
        )}

        {/* Step 2: Budget Presets */}
        {currentStep.id === 'budget' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">2. Monthly Budget &amp; Rate Limits</h2>
              <p className="text-sm text-text-muted mt-1">
                Jobhunt includes hard budget ceilings and daily rate-limits to guarantee you never incur surprise API charges.
              </p>
            </div>

            <div className="grid sm:grid-cols-3 gap-4">
              <div
                onClick={() => {
                  setBudgetPreset('free')
                  setDailyCalls(20)
                  setInteractiveCalls(15)
                  setMonthlyUsd(1.0)
                }}
                className={`p-4 rounded-xl border-2 transition-all cursor-pointer shadow-xs ${
                  budgetPreset === 'free'
                    ? 'border-accent bg-accent-soft text-on-accent-soft'
                    : 'border-border bg-surface text-text hover:bg-surface-raised'
                }`}
              >
                <h3 className="font-bold text-sm">Free Tier Only</h3>
                <p className="text-xl font-bold font-mono text-accent mt-1">$1.00 / mo</p>
                <ul className="text-xs text-text-muted space-y-1 mt-3">
                  <li>• 20 daily pipeline calls</li>
                  <li>• 15 interactive clicks/day</li>
                  <li>• Zero credit card required</li>
                </ul>
              </div>

              <div
                onClick={() => {
                  setBudgetPreset('paid')
                  setDailyCalls(60)
                  setInteractiveCalls(40)
                  setMonthlyUsd(5.0)
                }}
                className={`p-4 rounded-xl border-2 transition-all cursor-pointer shadow-xs ${
                  budgetPreset === 'paid'
                    ? 'border-accent bg-accent-soft text-on-accent-soft'
                    : 'border-border bg-surface text-text hover:bg-surface-raised'
                }`}
              >
                <h3 className="font-bold text-sm">Paid Starter</h3>
                <p className="text-xl font-bold font-mono text-accent mt-1">$5.00 / mo</p>
                <ul className="text-xs text-text-muted space-y-1 mt-3">
                  <li>• 60 daily pipeline calls</li>
                  <li>• 40 interactive clicks/day</li>
                  <li>• Uses faster Gemini 2.5</li>
                </ul>
              </div>

              <div
                onClick={() => setBudgetPreset('custom')}
                className={`p-4 rounded-xl border-2 transition-all cursor-pointer shadow-xs ${
                  budgetPreset === 'custom'
                    ? 'border-accent bg-accent-soft text-on-accent-soft'
                    : 'border-border bg-surface text-text hover:bg-surface-raised'
                }`}
              >
                <h3 className="font-bold text-sm">Custom</h3>
                <p className="text-xl font-bold text-text-muted mt-1">Manual limits</p>
                <ul className="text-xs text-text-muted space-y-1 mt-3">
                  <li>• Set your own daily calls</li>
                  <li>• Set monthly spend cap</li>
                  <li>• Total rate control</li>
                </ul>
              </div>
            </div>

            {budgetPreset === 'custom' && (
              <div className="grid grid-cols-3 gap-3 p-4 bg-surface-raised/40 rounded-xl border border-border text-xs">
                <div>
                  <label className="text-xs text-text-muted block mb-1">Pipeline Calls / Day</label>
                  <input
                    type="number"
                    value={dailyCalls}
                    onChange={(e) => setDailyCalls(Number(e.target.value))}
                    className="w-full p-2 rounded-md border border-border bg-surface text-text font-mono text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                </div>
                <div>
                  <label className="text-xs text-text-muted block mb-1">Interactive Calls / Day</label>
                  <input
                    type="number"
                    value={interactiveCalls}
                    onChange={(e) => setInteractiveCalls(Number(e.target.value))}
                    className="w-full p-2 rounded-md border border-border bg-surface text-text font-mono text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                </div>
                <div>
                  <label className="text-xs text-text-muted block mb-1">Monthly Cap (USD)</label>
                  <input
                    type="number"
                    step="0.5"
                    value={monthlyUsd}
                    onChange={(e) => setMonthlyUsd(Number(e.target.value))}
                    className="w-full p-2 rounded-md border border-border bg-surface text-text font-mono text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                </div>
              </div>
            )}

            <div className="pt-4 flex justify-between">
              <button
                type="button"
                onClick={() => goToStep(1)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <button
                type="button"
                onClick={handleSaveBudget}
                disabled={loading}
                className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Save &amp; Continue →
              </button>
            </div>
          </div>
        )}

        {/* Step 3: Base Resumes Upload */}
        {currentStep.id === 'resumes' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">3. Upload Base Resume (.tex)</h2>
              <p className="text-sm text-text-muted mt-1">
                Upload your LaTeX master resume. We compile it offline in an untrusted sandbox, extract your experience/project bullets into facts, and check formatting.
              </p>
            </div>

            {/* Cost, Privacy, Time explanations */}
            <div className="grid sm:grid-cols-3 gap-3 p-3.5 rounded-xl border border-border bg-surface-raised/40 text-xs">
              <div>
                <span className="font-bold text-text block mb-0.5">💰 Cost</span>
                <span className="text-text-muted">Compiles offline with local Tectonic LaTeX engine at zero cost.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-0.5">🔒 Privacy</span>
                <span className="text-text-muted">Your master resume and extracted experience bullets remain stored locally on disk.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-0.5">⏱ Time</span>
                <span className="text-text-muted">Upload, validation, and bullet extraction takes about 5 to 10 seconds.</span>
              </div>
            </div>

            <div className="border-2 border-dashed border-border rounded-xl p-8 text-center bg-surface-raised/30">
              <input
                type="file"
                accept=".tex"
                id="resume-upload"
                onChange={handleResumeUpload}
                disabled={uploadingResume}
                className="hidden"
              />
              <label
                htmlFor="resume-upload"
                className="inline-block px-5 py-2.5 bg-accent text-on-accent rounded-md font-semibold text-xs hover:opacity-90 cursor-pointer transition-colors shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                {uploadingResume ? 'Validating & Compiling…' : 'Choose .tex Resume File'}
              </label>
              <p className="text-xs text-text-muted mt-2">Max 2 MB. Supports Custom macros, Jake's Resume, Awesome-CV, Moderncv, or Plain Itemize.</p>
            </div>

            {buildProgress && (
              <div className="p-3 bg-accent-soft/40 border border-accent/30 rounded-lg text-xs space-y-1">
                <div className="flex justify-between font-semibold text-on-accent-soft">
                  <span>{buildProgress.message}</span>
                  <span className="font-mono">{buildProgress.progress}%</span>
                </div>
                <div className="w-full bg-surface-raised border border-border-subtle h-2 rounded-full overflow-hidden">
                  <div className="bg-accent h-full transition-all rounded-full" style={{ width: `${buildProgress.progress}%` }} />
                </div>
                {buildProgress.facts_count > 0 && (
                  <span className="text-[11px] text-accent font-medium">Extracted {buildProgress.facts_count} facts from resume.</span>
                )}
              </div>
            )}

            {uploadValidation && (
              <div className="p-4 bg-surface-raised/40 border border-border rounded-xl text-xs space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-text-muted">Template:</span>
                    <span className="font-bold text-text">{uploadValidation.template || 'unknown'}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {uploadValidation.can_tailor ? (
                      <span className="px-2 py-0.5 rounded-md bg-success-soft text-on-success-soft border border-success/40 font-semibold">
                        ✓ Full Tailoring Supported
                      </span>
                    ) : (
                      <span className="px-2 py-0.5 rounded-md bg-surface-raised text-text-muted border border-border font-semibold">
                        Facts &amp; Letters Only
                      </span>
                    )}
                    <span className="px-2 py-0.5 rounded-md bg-surface border border-border text-text">
                      {uploadValidation.compile?.success ? '✓ 1-Page Compiled' : 'Compile Warning'}
                    </span>
                  </div>
                </div>

                {uploadValidation.reasons && uploadValidation.reasons.length > 0 && (
                  <div className="text-text-muted space-y-0.5">
                    {uploadValidation.reasons.map((r: string, idx: number) => (
                      <p key={idx}>• {r}</p>
                    ))}
                  </div>
                )}

                {uploadValidation.sections_recognized && (
                  <div className="flex gap-2 flex-wrap">
                    {Object.entries(uploadValidation.sections_recognized).map(([sec, count]: any) => (
                      <span key={sec} className="bg-surface border border-border px-2 py-0.5 rounded-md text-[11px] text-text font-mono">
                        {sec}: {String(count)}
                      </span>
                    ))}
                  </div>
                )}

                {uploadValidation.warnings && uploadValidation.warnings.length > 0 && (
                  <div className="mt-2 text-warning space-y-1 border-t border-border pt-2">
                    <p className="font-bold">Template Warnings &amp; Hints:</p>
                    {uploadValidation.warnings.map((w: any, idx: number) => (
                      <p key={idx}>
                        • Line {w.line || '–'}: {w.message} {w.hint ? `(Hint: ${w.hint})` : ''}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            )}

            {uploadedBases.length > 0 && (
              <div>
                <h4 className="text-xs font-bold uppercase tracking-wider text-text-muted mb-2">Available Base Resumes</h4>
                <div className="space-y-1.5">
                  {uploadedBases.map((b) => (
                    <div key={b.id} className="p-3 rounded-lg border border-border bg-surface-raised/20 text-xs">
                      <div className="flex justify-between items-center">
                        <div>
                          <span className="font-mono font-bold text-text mr-2">{b.id}.tex</span>
                          {b.template?.template && (
                            <span className="text-text-muted text-[11px]">({b.template.template})</span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          {b.template?.can_tailor ? (
                            <span className="px-2 py-0.5 rounded-md bg-success-soft text-on-success-soft border border-success/40 font-semibold text-[11px]">
                              Full Tailoring
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded-md bg-surface-raised border border-border text-text-muted font-semibold text-[11px]">
                              Facts &amp; Letters Only
                            </span>
                          )}
                          <span className="text-text-muted font-medium">{b.pages ? `${b.pages}p` : 'Active'}</span>
                        </div>
                      </div>
                      {b.template?.reasons && b.template.reasons.length > 0 && (
                        <div className="mt-1.5 text-[11px] text-text-muted space-y-0.5">
                          {b.template.reasons.map((r: string, idx: number) => (
                            <p key={idx}>• {r}</p>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="pt-4 flex justify-between">
              <button
                type="button"
                onClick={() => goToStep(2)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <button
                type="button"
                onClick={() => goToStep(4)}
                className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Continue to Facts Review →
              </button>
            </div>
          </div>
        )}

        {/* Step 4: Facts Review */}
        {currentStep.id === 'facts' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div className="flex justify-between items-start flex-wrap gap-2">
              <div>
                <h2 className="text-xl font-bold text-text">4. Resume Facts Review</h2>
                <p className="text-sm text-text-muted mt-1">
                  Only ticked facts can be selected during automatic resume tailoring. Edit any bullet in-place to refine it.
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => handleBulkToggleFacts(true)}
                  className="px-2.5 py-1 text-xs border border-border rounded-md bg-surface text-text hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring font-medium"
                >
                  Tick All
                </button>
                <button
                  type="button"
                  onClick={() => handleBulkToggleFacts(false)}
                  className="px-2.5 py-1 text-xs border border-border rounded-md bg-surface text-text hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring font-medium"
                >
                  Untick All
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between text-xs text-text bg-surface-raised/40 border border-border p-2.5 rounded-lg">
              <div className="flex gap-4">
                <span className="font-semibold text-success">✓ {usedCount} Ticked (Used)</span>
                <span className="text-text-muted">• {unusedCount} Unticked (Excluded)</span>
                <span className="text-text-muted">• {facts.length} Total Facts</span>
              </div>
              {factsHash && (
                <span className="font-mono text-[11px] text-text-muted">Hash: {factsHash.slice(0, 16)}…</span>
              )}
            </div>

            <div>
              {addingFact ? (
                <FactForm
                  entries={factEntries}
                  onCancel={() => setAddingFact(false)}
                  onSaved={() => {
                    setAddingFact(false)
                    void loadFacts()
                  }}
                />
              ) : (
                <button
                  type="button"
                  onClick={() => setAddingFact(true)}
                  className="px-3 py-1.5 text-xs border border-border rounded-md bg-surface text-text hover:bg-surface-raised cursor-pointer shadow-xs font-medium focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Add a fact of your own
                </button>
              )}
            </div>

            <div className="max-h-96 overflow-y-auto space-y-2 border border-border p-3 rounded-xl bg-surface-raised/20">
              {facts.length === 0 ? (
                <p className="text-xs text-text-muted py-4 text-center">No facts found yet. Upload a base resume in the previous step.</p>
              ) : (
                facts.map((fact) => (
                  <div key={fact.id} className="p-2.5 bg-surface border border-border rounded-lg flex items-start gap-3 text-xs text-text">
                    <input
                      type="checkbox"
                      checked={fact.ticked}
                      onChange={() => handleToggleFact(fact.id, fact.ticked)}
                      className="mt-1 size-4 rounded accent-accent cursor-pointer"
                    />
                    <div className="flex-1">
                      {editingFactId === fact.id ? (
                        <div className="space-y-2">
                          <textarea
                            value={editingFactText}
                            onChange={(e) => setEditingFactText(e.target.value)}
                            className="w-full p-2 border border-border rounded-md text-xs bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                            rows={3}
                          />
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => handleSaveFactEdit(fact.id)}
                              className="px-3 py-1 bg-accent text-on-accent rounded-md text-[11px] font-semibold hover:opacity-90 cursor-pointer shadow-xs"
                            >
                              Save Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingFactId(null)}
                              className="px-2 py-1 text-text-muted hover:text-text text-[11px] cursor-pointer"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex justify-between items-start gap-2">
                          <div>
                            <span className="font-mono text-[10px] bg-surface-raised border border-border-subtle px-1 py-0.5 rounded text-text-muted mr-1.5">
                              {fact.id}
                            </span>
                            <span className="text-text">{fact.text}</span>
                            {fact.edited && (
                              <span className="ml-2 text-[10px] text-accent font-semibold">
                                (edited by you)
                              </span>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingFactId(fact.id)
                              setEditingFactText(fact.text)
                            }}
                            className="text-text-muted hover:text-text text-xs ml-2 cursor-pointer p-1"
                            title="Edit fact"
                          >
                            ✎
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>

            {/* Summary Variants Proposal Section */}
            <div className="border-t border-border pt-4 space-y-3">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">Summary Variants Proposal</h3>
                  <p className="text-xs text-text-muted">Generate 4-6 concise summary variants strictly supported by your ticked facts</p>
                </div>
                <button
                  type="button"
                  onClick={handleSuggestSummaries}
                  disabled={suggestingSummaries || usedCount === 0}
                  className="px-3 py-1.5 rounded-md bg-accent text-on-accent text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  {suggestingSummaries ? 'Generating…' : 'Suggest Summary Variants ($0.005)'}
                </button>
              </div>

              {suggestedSummaries.length > 0 && (
                <div className="space-y-2 p-3 bg-surface-raised/40 rounded-xl border border-border text-xs">
                  {suggestedSummaries.map((v, idx) => (
                    <div key={v.id || idx} className="p-2.5 bg-surface rounded-lg border border-border space-y-1.5">
                      <div className="flex justify-between items-center">
                        <span className="font-bold text-text">{v.id}: {v.title}</span>
                      </div>
                      <textarea
                        value={v.text}
                        onChange={(e) => {
                          const next = [...suggestedSummaries]
                          next[idx] = { ...v, text: e.target.value }
                          setSuggestedSummaries(next)
                        }}
                        rows={2}
                        className="w-full p-2 border border-border rounded-md bg-surface text-text text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                      />
                    </div>
                  ))}
                  <div className="flex justify-end pt-2">
                    <button
                      type="button"
                      onClick={handleApproveSummaries}
                      className="px-3.5 py-1.5 rounded-md bg-success text-white font-semibold text-xs hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                    >
                      {summariesApproved ? '✓ Summaries Saved to Profile' : 'Approve & Save Summary Variants'}
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Projects Section Link */}
            <div className="rounded-xl border border-border bg-surface-raised/40 p-4 text-xs flex flex-wrap items-center justify-between gap-3 shadow-xs">
              <div>
                <h4 className="font-bold text-text">Turn detailed project write-ups into approved facts</h4>
                <p className="text-text-muted mt-0.5">
                  Have side projects, architecture accomplishments, or open source repositories? Add detailed write-ups in the Projects section to propose and approve grounded facts.
                </p>
              </div>
              <button
                type="button"
                onClick={() => navigate('/projects')}
                className="px-3.5 py-1.5 rounded-md bg-accent text-on-accent text-xs font-semibold hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Go to Projects →
              </button>
            </div>

            <div className="pt-4 flex justify-between items-center">
              <button
                type="button"
                onClick={() => goToStep(3)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => goToStep(5)}
                  className="px-3.5 py-2 text-xs font-medium text-text-muted hover:text-text cursor-pointer transition-colors"
                >
                  Skip for now
                </button>
                <button
                  type="button"
                  onClick={() => goToStep(5)}
                  className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Continue to Profile →
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 5: Profile & Answers */}
        {currentStep.id === 'profile' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">5. Target Profile &amp; Roles</h2>
              <p className="text-sm text-text-muted mt-1">
                Configure your degree, target role families, and standard job application answers.
              </p>
            </div>

            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="text-xs font-semibold text-text-muted uppercase mb-1 block">Degree Stage</label>
                <select
                  value={educationStage}
                  onChange={(e) => setEducationStage(e.target.value)}
                  className="w-full mt-1 p-2 border border-border rounded-md text-sm bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  <option value="undergraduate">Undergraduate (B.S. / B.Tech)</option>
                  <option value="masters">Master's (M.S. / M.Tech)</option>
                  <option value="phd">PhD</option>
                  <option value="experienced">Experienced Professional</option>
                </select>
              </div>

              <div>
                <label className="text-xs font-semibold text-text-muted uppercase mb-1 block">Expected Graduation Year</label>
                <input
                  type="text"
                  value={graduationYear}
                  onChange={(e) => setGraduationYear(e.target.value)}
                  className="w-full mt-1 p-2 border border-border rounded-md text-sm bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                />
              </div>
            </div>

            <div>
              <label className="text-xs font-semibold text-text-muted uppercase mb-2.5 block">
                Target Role Families
              </label>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {familyPresets.map((p) => {
                  const selected = selectedFamilies.includes(p.id)
                  return (
                    <button
                      key={p.id}
                      type="button"
                      aria-pressed={selected}
                      onClick={() =>
                        setSelectedFamilies(
                          selected
                            ? selectedFamilies.filter((x) => x !== p.id)
                            : [...selectedFamilies, p.id]
                        )
                      }
                      className={`p-3 text-left rounded-lg border text-xs cursor-pointer transition-all flex items-center justify-between gap-2 shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                        selected
                          ? 'border-accent bg-accent-soft text-on-accent-soft font-bold'
                          : 'border-border bg-surface text-text hover:bg-surface-raised'
                      }`}
                    >
                      <span>{p.label}</span>
                      {selected ? <span aria-hidden="true" className="shrink-0 font-bold text-accent">✓</span> : null}
                    </button>
                  )
                })}
              </div>

              {/* Role Suggestions Input */}
              <div className="mt-3 p-3.5 bg-surface-raised/40 rounded-xl border border-border space-y-2">
                <label className="text-xs font-semibold text-text">
                  Describe what roles you want (or paste a target job blurb):
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={roleDescription}
                    onChange={(e) => setRoleDescription(e.target.value)}
                    placeholder="e.g. Distributed backend systems, Go/Python microservices, and LLM pipelines"
                    className="flex-1 p-2 border border-border rounded-md text-xs bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                  <button
                    type="button"
                    onClick={handleSuggestRoleFamilies}
                    disabled={suggestingRoles || !roleDescription.trim()}
                    className="px-3.5 py-1.5 rounded-md bg-surface-raised border border-border text-text text-xs font-semibold hover:bg-surface-raised/80 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                  >
                    {suggestingRoles ? 'Analyzing…' : 'Suggest Roles'}
                  </button>
                </div>
              </div>

              {/* Custom Role Family Toggle & Form */}
              <div className="mt-2 flex justify-end">
                <button
                  type="button"
                  onClick={() => setShowCustomRole(!showCustomRole)}
                  className="text-xs text-accent hover:underline font-semibold cursor-pointer"
                >
                  {showCustomRole ? '− Hide Custom Family Form' : '+ Add Custom Role Family'}
                </button>
              </div>

              {showCustomRole && (
                <div className="mt-2 p-3.5 bg-surface-raised/40 rounded-xl border border-border space-y-2 text-xs">
                  <h4 className="font-bold text-text">New Role Family</h4>
                  <div className="grid sm:grid-cols-2 gap-2">
                    <div>
                      <label className="text-text-muted text-[11px] block mb-0.5">ID (slug)</label>
                      <input
                        type="text"
                        value={customRole.id}
                        onChange={(e) => setCustomRole({ ...customRole, id: e.target.value })}
                        placeholder="e.g. distributed_systems"
                        className="w-full p-2 border border-border rounded-md bg-surface text-text font-mono text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                      />
                    </div>
                    <div>
                      <label className="text-text-muted text-[11px] block mb-0.5">Label</label>
                      <input
                        type="text"
                        value={customRole.label}
                        onChange={(e) => setCustomRole({ ...customRole, label: e.target.value })}
                        placeholder="e.g. Distributed Systems Engineering"
                        className="w-full p-2 border border-border rounded-md bg-surface text-text text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="text-text-muted text-[11px] block mb-0.5">Keywords (comma-separated)</label>
                    <input
                      type="text"
                      value={customRole.keywords}
                      onChange={(e) => setCustomRole({ ...customRole, keywords: e.target.value })}
                      placeholder="e.g. raft, distributed, cassandra, kafka, grpc"
                      className="w-full p-2 border border-border rounded-md bg-surface text-text text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                    />
                  </div>
                  <div>
                    <label className="text-text-muted text-[11px] block mb-0.5">Title Patterns (comma-separated)</label>
                    <input
                      type="text"
                      value={customRole.title_patterns}
                      onChange={(e) => setCustomRole({ ...customRole, title_patterns: e.target.value })}
                      placeholder="e.g. distributed systems, backend infrastructure"
                      className="w-full p-2 border border-border rounded-md bg-surface text-text text-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                    />
                  </div>
                  <div className="flex justify-end pt-1">
                    <button
                      type="button"
                      onClick={handleAddCustomRole}
                      disabled={!customRole.id || !customRole.label}
                      className="px-3.5 py-1.5 rounded-md bg-accent text-on-accent text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                    >
                      Add Family
                    </button>
                  </div>
                </div>
              )}
            </div>

            <div className="border-t border-border pt-4 space-y-3">
              <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">Location &amp; Remote Preferences</h3>
              <div className="grid sm:grid-cols-2 gap-4">
                <div>
                  <label className="text-xs font-semibold text-text-muted uppercase block mb-1">Target Location / Workplace</label>
                  <input
                    type="text"
                    value={targetLocation}
                    onChange={(e) => setTargetLocation(e.target.value)}
                    placeholder="e.g. India, Remote"
                    className="w-full mt-1 p-2 border border-border rounded-md text-sm bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-text-muted uppercase block mb-1">Remote Preference</label>
                  <select
                    value={remotePreference}
                    onChange={(e) => setRemotePreference(e.target.value)}
                    className="w-full mt-1 p-2 border border-border rounded-md text-sm bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                  >
                    <option value="remote_or_hybrid">Remote or Hybrid</option>
                    <option value="remote_only">Remote Only</option>
                    <option value="onsite_or_hybrid">Onsite or Hybrid</option>
                    <option value="any">Any</option>
                  </select>
                </div>
              </div>

              <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted pt-2">Standard Application Answers</h3>
              <div className="grid sm:grid-cols-2 gap-4">
                <label className="flex items-center gap-2 text-xs cursor-pointer">
                  <input
                    type="checkbox"
                    checked={workAuth}
                    onChange={(e) => setWorkAuth(e.target.checked)}
                    className="size-4 rounded accent-accent"
                  />
                  <span>Legally authorized to work in target country</span>
                </label>
                <label className="flex items-center gap-2 text-xs cursor-pointer">
                  <input
                    type="checkbox"
                    checked={sponsorship}
                    onChange={(e) => setSponsorship(e.target.checked)}
                    className="size-4 rounded accent-accent"
                  />
                  <span>Require visa sponsorship now or in future</span>
                </label>
              </div>

              <div className="grid sm:grid-cols-2 gap-4 pt-2">
                <div>
                  <label className="text-xs font-semibold text-text-muted uppercase block mb-1">LinkedIn Profile URL</label>
                  <input
                    type="url"
                    value={linkedinUrl}
                    onChange={(e) => setLinkedinUrl(e.target.value)}
                    placeholder="https://linkedin.com/in/username"
                    className="w-full mt-1 p-2 border border-border rounded-md text-sm bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-text-muted uppercase block mb-1">GitHub Profile URL</label>
                  <input
                    type="url"
                    value={githubUrl}
                    onChange={(e) => setGithubUrl(e.target.value)}
                    placeholder="https://github.com/username"
                    className="w-full mt-1 p-2 border border-border rounded-md text-sm bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring"
                  />
                </div>
              </div>
            </div>

            <div className="pt-4 flex justify-between">
              <button
                type="button"
                onClick={() => goToStep(4)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <button
                type="button"
                onClick={handleSaveProfile}
                disabled={loading}
                className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Save &amp; Continue →
              </button>
            </div>
          </div>
        )}
        {/* Step 6: Job Sources */}
        {currentStep.id === 'sources' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">6. Job Sources &amp; ATS Adapters</h2>
              <p className="text-sm text-text-muted mt-1">
                Select which job boards and applicant tracking systems jobhunt should poll during automatic ingests.
              </p>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {Object.entries(sourcesState).map(([src, enabled]) => (
                <label
                  key={src}
                  className={`p-3 rounded-lg border flex items-center justify-between cursor-pointer transition-colors shadow-xs ${
                    enabled
                      ? 'border-accent bg-accent-soft/40 text-text'
                      : 'border-border bg-surface text-text-muted opacity-70'
                  }`}
                >
                  <span className="text-xs font-semibold capitalize">{src.replace('_', ' ')}</span>
                  <input
                    type="checkbox"
                    checked={enabled}
                    onChange={(e) =>
                      setSourcesState({ ...sourcesState, [src]: e.target.checked })
                    }
                    className="size-4 rounded accent-accent"
                  />
                </label>
              ))}
            </div>

            {/* Discover Company ATS Board */}
            <div className="mt-4 p-4 rounded-xl border border-border bg-surface-raised/40 space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">Discover Company ATS Board</h3>
              <p className="text-xs text-text-muted">
                Enter any company careers URL or job posting link to auto-detect its ATS adapter (Greenhouse, Lever, Ashby, Workable, etc.).
              </p>
              <div className="flex gap-2">
                <input
                  type="url"
                  value={companyUrl}
                  onChange={(e) => setCompanyUrl(e.target.value)}
                  placeholder="https://boards.greenhouse.io/stripe or careers.airbnb.com"
                  className="flex-1 p-2 border border-border rounded-md text-xs bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring"
                />
                <button
                  type="button"
                  onClick={handleDiscoverCompany}
                  disabled={discoveringCompany || !companyUrl.trim()}
                  className="px-4 py-2 rounded-md bg-surface-raised border border-border text-text text-xs font-semibold hover:bg-surface-raised/80 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  {discoveringCompany ? 'Discovering…' : 'Discover ATS'}
                </button>
              </div>

              {discoveredCompany && (
                <div className="p-3 bg-success-soft border border-success/40 rounded-lg text-xs space-y-1 mt-2 text-on-success-soft shadow-xs">
                  <div className="font-semibold">✓ Discovered {discoveredCompany.company_name || 'Company'}!</div>
                  <div className="text-[11px] text-text-muted">
                    ATS Adapter: <span className="font-mono font-bold uppercase text-accent">{discoveredCompany.ats}</span> · Board URL: <span className="font-mono text-text">{discoveredCompany.board_url}</span>
                  </div>
                </div>
              )}
            </div>

            <div className="pt-4 flex justify-between items-center">
              <button
                type="button"
                onClick={() => goToStep(5)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => goToStep(7)}
                  className="px-3.5 py-2 text-xs font-medium text-text-muted hover:text-text cursor-pointer transition-colors"
                >
                  Skip for now
                </button>
                <button
                  type="button"
                  onClick={() => goToStep(7)}
                  className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Continue to Schedule →
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 7: Schedule */}
        {currentStep.id === 'schedule' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">7. Automated Schedule</h2>
              <p className="text-sm text-text-muted mt-1">
                Jobhunt can run automatically in the background using Windows Task Scheduler or cron.
              </p>
            </div>

            <div className="p-4 bg-surface-raised/40 border border-border rounded-xl space-y-3 text-xs">
              <div>
                <p className="font-semibold text-text">Timezone</p>
                <p className="text-text-muted mt-0.5">
                  Detected local timezone: <code className="font-mono text-text">{detectedTimezone}</code> (active:{' '}
                  <code className="font-mono text-text">{scheduleTimezone === 'auto' ? detectedTimezone : scheduleTimezone}</code>)
                </p>
                <select
                  aria-label="Timezone"
                  className="mt-1.5 w-full p-2 border border-border rounded-md bg-surface text-text font-mono"
                  value={scheduleTimezone}
                  onChange={(e) => setScheduleTimezone(e.target.value)}
                >
                  {availableTimezones.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz === 'auto' ? `Auto-detect (${detectedTimezone})` : tz}
                    </option>
                  ))}
                  {scheduleTimezone && scheduleTimezone !== 'auto' && !availableTimezones.includes(scheduleTimezone) && (
                    <option value={scheduleTimezone}>{scheduleTimezone}</option>
                  )}
                </select>
              </div>
              <p className="font-semibold text-text">Configured Ingest Times ({scheduleTimezone === 'auto' ? effectiveTimezone : scheduleTimezone}):</p>
              <p className="font-mono text-text-muted">06:30, 09:30, 12:30, 15:30, 18:30</p>
              <p className="mt-3 font-semibold text-text">One-click background install:</p>
              <p className="font-mono text-accent font-semibold">python -m jobhunt schedule-install</p>
            </div>

            <div className="pt-4 flex justify-between items-center">
              <button
                type="button"
                onClick={() => goToStep(6)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => goToStep(8)}
                  className="px-3.5 py-2 text-xs font-medium text-text-muted hover:text-text cursor-pointer transition-colors"
                >
                  Skip for now
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await requestJson('/api/settings/schedule', {
                        method: 'POST',
                        body: JSON.stringify({ timezone: scheduleTimezone }),
                      })
                    } catch {
                      // non-blocking
                    }
                    goToStep(8)
                  }}
                  className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Continue to Gmail Alerts →
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 8: Gmail Alerts (Optional) */}
        {currentStep.id === 'gmail' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-xl font-bold text-text">8. Gmail Job Alerts (Optional)</h2>
              <p className="text-sm text-text-muted mt-1">
                Connect your Gmail account with read-only access to automatically ingest job alert emails from LinkedIn, Simplify, and job boards.
              </p>
            </div>

            <div className="p-4 rounded-xl border border-warning/40 bg-warning-soft text-xs text-on-warning-soft space-y-2 shadow-xs">
              <p className="font-bold">Instructions:</p>
              <p>1. Go to Google Cloud Console and create an OAuth Client (Desktop App).</p>
              <p>2. Download <code className="font-mono bg-surface-raised px-1 py-0.5 rounded border border-border-subtle text-text">credentials.json</code> and save it in <code className="font-mono bg-surface-raised px-1 py-0.5 rounded border border-border-subtle text-text">.secrets/credentials.json</code>.</p>
              <p>3. Run <code className="font-mono bg-surface-raised px-1 py-0.5 rounded border border-border-subtle text-text">python -m jobhunt gmail-auth</code> in your terminal to complete the one-time browser login.</p>
            </div>

            <div className="pt-4 flex justify-between items-center">
              <button
                type="button"
                onClick={() => goToStep(7)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => goToStep(9)}
                  className="px-4 py-2 text-xs font-medium text-text-muted hover:text-text cursor-pointer transition-colors"
                >
                  Skip for Now
                </button>
                <button
                  type="button"
                  onClick={() => goToStep(9)}
                  className="px-5 py-2 text-xs font-semibold rounded-md bg-accent text-on-accent hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Continue →
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 9: Ready to Hunt & First Ingest */}
        {currentStep.id === 'finish' && (
          <div className="space-y-6 bg-surface p-6 rounded-xl border border-border shadow-xs text-text">
            <div>
              <h2 className="text-2xl font-bold text-text">🎉 Almost Ready!</h2>
              <p className="text-sm text-text-muted mt-1">
                Run your first ingest to verify your connection to job sources and confirm your pipeline readiness.
              </p>
            </div>

            {/* Cost, Privacy, Time explanations */}
            <div className="grid sm:grid-cols-3 gap-3 p-3.5 rounded-xl border border-border bg-surface-raised/40 text-xs">
              <div>
                <span className="font-bold text-text block mb-0.5">💰 Cost</span>
                <span className="text-text-muted">Ingesting job postings from public company boards and feeds is completely free ($0 spend).</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-0.5">🔒 Privacy</span>
                <span className="text-text-muted">All ingested listings and your triage votes are stored in your local SQLite database.</span>
              </div>
              <div>
                <span className="font-bold text-text block mb-0.5">⏱ Time</span>
                <span className="text-text-muted">Quick first ingest fetches initial postings in about 15–30 seconds.</span>
              </div>
            </div>

            <div className="p-5 border border-border rounded-xl bg-surface-raised/30 space-y-4">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <div>
                  <h3 className="text-sm font-bold text-text">Quick First Ingest</h3>
                  <p className="text-xs text-text-muted">Fast sources first, time-capped, parses new job postings into your database</p>
                </div>
                <div className="flex items-center gap-2">
                  {ollamaOnline ? (
                    <span className="px-2.5 py-1 rounded-md bg-success-soft text-on-success-soft border border-success/40 font-semibold text-[11px]">
                      Ollama: Online
                    </span>
                  ) : (
                    <span className="px-2.5 py-1 rounded-md bg-surface-raised border border-border text-text-muted font-semibold text-[11px]">
                      Ollama: Offline (Gracefully Skipped)
                    </span>
                  )}
                  {ingesting ? (
                    <button
                      type="button"
                      onClick={handleCancelFirstIngest}
                      className="px-3.5 py-1.5 rounded-md bg-danger text-white text-xs font-semibold hover:opacity-90 cursor-pointer shadow-xs"
                    >
                      Cancel Ingest
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={handleRunFirstIngest}
                      className="px-4 py-2 rounded-md bg-accent text-on-accent text-xs font-semibold hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                    >
                      Run Quick First Ingest
                    </button>
                  )}
                </div>
              </div>

              {ingestProgress && ingesting && (
                <div className="p-3 bg-accent-soft/40 border border-accent/30 rounded-lg text-xs space-y-2">
                  <div className="flex justify-between font-semibold text-on-accent-soft">
                    <span>{ingestProgress.message}</span>
                    <span className="font-mono">{ingestProgress.progress}%</span>
                  </div>
                  <div className="w-full bg-surface-raised border border-border-subtle h-2 rounded-full overflow-hidden">
                    <div
                      className="bg-accent h-full transition-all duration-300 rounded-full"
                      style={{ width: `${ingestProgress.progress}%` }}
                    />
                  </div>
                </div>
              )}

              {ingestResult && (
                <div className="p-3 bg-success-soft border border-success/40 rounded-lg text-xs text-on-success-soft space-y-1 shadow-xs">
                  <div className="font-semibold">
                    ✓ First Ingest completed in <span className="font-mono">{ingestResult.time_seconds || 0}s</span>!
                  </div>
                  <div className="text-[11px] text-text-muted">
                    Processed <span className="font-mono text-text">{ingestResult.total_jobs || 0}</span> job postings across <span className="font-mono text-text">{(ingestResult.sources || []).length}</span> sources.
                  </div>
                </div>
              )}
            </div>

            {readiness && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">Readiness Checklist</h3>
                <div className="grid sm:grid-cols-2 gap-2 text-xs">
                  {Object.entries(readiness).filter(([k]) => k !== 'ready').map(([k, item]: any) => (
                    <div key={k} className="p-2.5 rounded-lg border border-border bg-surface-raised/20 flex items-center gap-2">
                      <span className={`size-4 rounded-full flex items-center justify-center font-bold text-[10px] shrink-0 ${item.passed ? 'bg-success text-on-success' : 'bg-warning text-on-warning'}`}>
                        {item.passed ? '✓' : '!'}
                      </span>
                      <span className="font-medium text-text">{item.label}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="pt-6 border-t border-border flex justify-between items-center">
              <button
                type="button"
                onClick={() => goToStep(8)}
                className="px-4 py-2 text-xs font-medium border border-border rounded-md text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                ← Back
              </button>
              <button
                type="button"
                onClick={handleCompleteSetup}
                disabled={loading}
                className="px-6 py-2.5 rounded-lg bg-accent text-on-accent font-bold text-sm hover:opacity-90 transition-all cursor-pointer shadow-md focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Complete Setup &amp; Go to Dashboard →
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

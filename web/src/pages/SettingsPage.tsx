import { useState, useEffect } from 'react'
import { useSearchParams, useNavigate, Link } from 'react-router-dom'
import { requestJson } from '../api/client'
import { GeminiTab } from './settings/GeminiTab'
import { ResumesTab } from './settings/ResumesTab'
import { FactsTab } from './settings/FactsTab'
import { TailoringTab } from './settings/TailoringTab'

const SETTINGS_TABS = [
  { id: 'gemini', label: 'Gemini' },
  { id: 'budget', label: 'Budget' },
  { id: 'profile', label: 'Profile' },
  { id: 'resumes', label: 'Resumes' },
  { id: 'facts', label: 'Facts' },
  { id: 'tailoring', label: 'Tailoring' },
  { id: 'summaries', label: 'Summaries & Answers' },
  { id: 'sources', label: 'Sources' },
  { id: 'schedule', label: 'Schedule' },
  { id: 'gmail', label: 'Gmail' },
  { id: 'danger', label: 'Danger Zone' },
]

export function SettingsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const activeTab = searchParams.get('tab') || 'gemini'

  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState<{ text: string; tone: 'ok' | 'err' } | null>(null)

  // 1. Gemini state (the tab loads and owns the key status; this page only needs the model list)
  const [modelsData, setModelsData] = useState<any>(null)

  // 2. Budget state
  const [budgetView, setBudgetView] = useState<any>(null)
  const [budgetPreset, setBudgetPreset] = useState('free')
  const [dailyCalls, setDailyCalls] = useState(15)
  const [interactiveCalls, setInteractiveCalls] = useState(5)
  const [monthlyCap, setMonthlyCap] = useState(0.0)

  // 3. Profile state
  const [familyPresets, setFamilyPresets] = useState<any[]>([])
  const [selectedFamilies, setSelectedFamilies] = useState<string[]>(['fullstack', 'ai_ml'])
  const [educationStage, setEducationStage] = useState('undergraduate')

  // 6. Summaries & Answers state
  const [variants, setVariants] = useState<{ id: string; title: string; text: string; ticked: boolean }[]>([])
  const [answers, setAnswers] = useState<Record<string, any>>({})
  const [answerEdits, setAnswerEdits] = useState<Record<string, string>>({})

  // 7. Sources state (real names and flags come from the server)
  const [sources, setSources] = useState<Record<string, boolean>>({})

  // 8. Schedule state
  const [scheduleData, setScheduleData] = useState<any>(null)
  const [ingestTimes, setIngestTimes] = useState('')
  const [matchTime, setMatchTime] = useState('')
  const [scheduleTimezone, setScheduleTimezone] = useState('auto')
  const [skipHeavyOnBattery, setSkipHeavyOnBattery] = useState(false)

  // 9. Gmail state
  const [gmailStatus, setGmailStatus] = useState<any>(null)

  // 10. Danger zone state
  const [moveAsideModal, setMoveAsideModal] = useState(false)
  const [includeSecrets, setIncludeSecrets] = useState(false)
  const [confirmPhrase, setConfirmPhrase] = useState('')
  const [restoreModal, setRestoreModal] = useState(false)
  const [restoreTimestamp, setRestoreTimestamp] = useState('')

  const setTab = (id: string) => {
    setSearchParams({ tab: id }, { preventScrollReset: true })
    setMessage(null)
  }

  useEffect(() => {
    loadAll()
  }, [])

  const loadAll = () => {
    requestJson<any>('/api/settings/models')
      .then((res) => setModelsData(res))
      .catch(() => {})

    // Sources, profile preferences: the single stored place is data/settings.yaml (via /api/settings)
    requestJson<any>('/api/settings')
      .then((res) => {
        const flags: Record<string, boolean> = {}
        for (const [name, value] of Object.entries(res.sources || {})) flags[name] = Boolean((value as any)?.enabled ?? true)
        setSources(flags)
        const prefs = res.stored_overrides?.ui?.profile_preferences
        if (prefs?.role_families) setSelectedFamilies(prefs.role_families)
        if (prefs?.education_stage) setEducationStage(prefs.education_stage)
      })
      .catch(() => {})

    requestJson<any>('/api/settings/budget')
      .then((res) => {
        setBudgetView(res)
        if (res.budget) {
          setBudgetPreset(res.budget.preset || 'free')
          setDailyCalls(res.budget.daily_calls || 15)
          setInteractiveCalls(res.budget.interactive_daily_calls || 5)
          setMonthlyCap(res.budget.monthly_usd || 0.0)
        }
      })
      .catch(() => {})

    requestJson<{ presets: any[] }>('/api/profile/role-families/presets')
      .then((res) => setFamilyPresets(res.presets || []))
      .catch(() => {})

    requestJson<any>('/api/profile/application-answers')
      .then((res) => setAnswers(res && typeof res === 'object' ? res : {}))
      .catch(() => {})

    requestJson<{ variants: any[] }>('/api/profile/summaries')
      .then((res) => setVariants(res.variants || []))
      .catch(() => {})

    requestJson<any>('/api/settings/schedule')
      .then((res) => {
        setScheduleData(res)
        setIngestTimes((res.ingest_times || []).join(', '))
        setMatchTime(res.match_time || '')
        setScheduleTimezone(res.configured_timezone || res.timezone || 'auto')
        setSkipHeavyOnBattery(Boolean(res.skip_heavy_on_battery))
      })
      .catch(() => {})

    requestJson<any>('/api/settings/gmail/status')
      .then((res) => setGmailStatus(res))
      .catch(() => {})
  }

  const saveSettings = async (settings: Record<string, unknown>, okText: string) => {
    setLoading(true)
    try {
      await requestJson('/api/settings', { method: 'PUT', body: JSON.stringify({ settings }) })
      setMessage({ text: okText, tone: 'ok' })
      loadAll()
    } catch (err: any) {
      setMessage({ text: err.message || 'Could not save', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  const handleSaveProfilePrefs = () =>
    saveSettings(
      { ui: { profile_preferences: { role_families: selectedFamilies, education_stage: educationStage } } },
      'Profile preferences saved.',
    )

  const handleSaveSources = () =>
    saveSettings(
      { sources: Object.fromEntries(Object.entries(sources).map(([name, enabled]) => [name, { enabled }])) },
      'Source switches saved. They apply from the next ingest run.',
    )

  const handleSaveSchedule = async () => {
    setLoading(true)
    try {
      await requestJson('/api/settings/schedule', {
        method: 'POST',
        body: JSON.stringify({
          ingest_times: ingestTimes.split(/[,\s]+/).filter(Boolean),
          match_time: matchTime.trim(),
          timezone: scheduleTimezone,
          skip_heavy_on_battery: skipHeavyOnBattery,
        }),
      })
      setMessage({ text: 'Schedule saved. Run `jobhunt schedule-install` again to apply it to the system scheduler.', tone: 'ok' })
      loadAll()
    } catch (err: any) {
      setMessage({ text: err.message || 'Could not save the schedule', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  const handleSaveVariants = async () => {
    setLoading(true)
    try {
      await requestJson('/api/profile/summaries', { method: 'POST', body: JSON.stringify({ variants }) })
      setMessage({ text: 'Summary variants saved.', tone: 'ok' })
    } catch (err: any) {
      setMessage({ text: err.message || 'Could not save the summaries', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  const handleSaveAnswers = async () => {
    const changed: Record<string, unknown> = {}
    for (const [key, raw] of Object.entries(answerEdits)) {
      const text = raw.trim()
      changed[key] = text === 'true' ? true : text === 'false' ? false : text !== '' && !Number.isNaN(Number(text)) ? Number(text) : text
    }
    if (Object.keys(changed).length === 0) return
    setLoading(true)
    try {
      await requestJson('/api/profile/application-answers', { method: 'PUT', body: JSON.stringify(changed) })
      setAnswerEdits({})
      setMessage({ text: 'Application answers saved.', tone: 'ok' })
      loadAll()
    } catch (err: any) {
      setMessage({ text: err.message || 'Could not save the answers', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  // Budget save
  const handleSaveBudget = async () => {
    setLoading(true)
    try {
      await requestJson('/api/settings/budget', {
        method: 'POST',
        body: JSON.stringify({
          preset: budgetPreset,
          daily_pipeline_calls: dailyCalls,
          daily_interactive_calls: interactiveCalls,
          monthly_budget_usd: monthlyCap,
        }),
      })
      setMessage({ text: 'Budget preferences saved.', tone: 'ok' })
      loadAll()
    } catch (err: any) {
      setMessage({ text: err.message || 'Failed to save budget', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  // Danger Zone actions
  const handleRunSetupAgain = async () => {
    setLoading(true)
    try {
      await requestJson('/api/settings/run-setup-again', { method: 'POST' })
      navigate('/setup')
    } catch (err: any) {
      setMessage({ text: err.message || 'Failed to restart setup', tone: 'err' })
      setLoading(false)
    }
  }

  const handleMoveDataAside = async () => {
    if (confirmPhrase !== 'MOVE DATA ASIDE') return
    setLoading(true)
    try {
      const res = await requestJson<any>('/api/settings/danger/move-aside', {
        method: 'POST',
        body: JSON.stringify({
          confirmation_phrase: confirmPhrase,
          include_secrets: includeSecrets,
        }),
      })
      setMoveAsideModal(false)
      setConfirmPhrase('')
      setMessage({
        text: `Data safely moved aside to ${res.trash_path}. Use timestamp ${res.timestamp} to restore if needed.`,
        tone: 'ok',
      })
    } catch (err: any) {
      setMessage({ text: err.message || 'Move aside failed', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  const handleRestoreAside = async () => {
    if (!restoreTimestamp.trim()) return
    setLoading(true)
    try {
      const res = await requestJson<any>('/api/settings/danger/restore-aside', {
        method: 'POST',
        body: JSON.stringify({ timestamp: restoreTimestamp.trim() }),
      })
      setRestoreModal(false)
      setRestoreTimestamp('')
      setMessage({ text: res.message || 'Data restored successfully', tone: 'ok' })
      loadAll()
    } catch (err: any) {
      setMessage({ text: err.message || 'Restore failed', tone: 'err' })
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-6 text-text">
      <div className="mb-6">
        <h1 className="text-xl font-bold tracking-tight text-text">Settings</h1>
        <p className="text-xs text-text-muted mt-0.5">Configure your local pipeline, models, keys, and preferences.</p>
      </div>

      {message && (
        <div
          role="alert"
          className={`mb-6 p-4 rounded-xl text-sm border shadow-xs ${
            message.tone === 'ok'
              ? 'bg-success-soft text-on-success-soft border-success/40'
              : 'bg-danger-soft text-on-danger-soft border-danger/40'
          }`}
        >
          {message.text}
        </div>
      )}

      {/* Tabs Layout */}
      <div className="flex flex-col md:flex-row gap-6">
        {/* Tab List */}
        <nav aria-label="Settings navigation" className="w-full md:w-56 shrink-0 flex flex-wrap md:flex-nowrap md:flex-col items-center md:items-stretch gap-1 border-b md:border-b-0 md:border-r border-border pb-2 md:pb-0 md:pr-4">
          {SETTINGS_TABS.map((tab) => {
            const isActive = activeTab === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                aria-selected={isActive}
                onClick={() => setTab(tab.id)}
                className={`text-left px-3 py-2 rounded-lg text-xs font-medium transition-colors whitespace-nowrap cursor-pointer focus-visible:ring-2 focus-visible:ring-focus-ring ${
                  isActive
                    ? 'bg-accent text-on-accent font-bold shadow-xs'
                    : 'text-text-muted hover:bg-surface-raised hover:text-text'
                }`}
              >
                {tab.label}
              </button>
            )
          })}
          <div className="md:pt-2 md:my-1 md:border-t border-border shrink-0">
            <Link
              to="/audit"
              className="text-left px-3 py-2 rounded-lg text-xs font-semibold text-accent hover:bg-surface-raised transition-colors whitespace-nowrap block"
            >
              Triage Audit →
            </Link>
          </div>
        </nav>

        {/* Tab Content Panels */}
        <div className="flex-1 min-w-0 bg-surface border border-border rounded-xl p-6 shadow-xs text-text">
          {/* 1. Gemini */}
          {activeTab === 'gemini' && <GeminiTab modelsData={modelsData} onChanged={loadAll} />}

          {/* 2. Budget */}
          {activeTab === 'budget' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-text">Usage, Rates &amp; Monthly Budget</h2>
                <p className="text-xs text-text-muted mt-1">
                  Protected by rate limits and spend caps. Reset happens at 00:00:00 UTC.
                </p>
              </div>

              {budgetView && (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="p-3.5 border border-border rounded-xl bg-surface-raised/30">
                    <p className="text-[11px] uppercase font-semibold text-text-muted">Pipeline Today</p>
                    <p className="text-xl font-bold font-mono text-text mt-1">
                      {budgetView.usage?.today_calls} / {budgetView.budget?.daily_calls}
                    </p>
                  </div>
                  <div className="p-3.5 border border-border rounded-xl bg-surface-raised/30">
                    <p className="text-[11px] uppercase font-semibold text-text-muted">Interactive Today</p>
                    <p className="text-xl font-bold font-mono text-text mt-1">
                      {budgetView.usage?.interactive_calls ?? 0} / {budgetView.budget?.interactive_daily_calls ?? 40}
                    </p>
                  </div>
                  <div className="p-3.5 border border-border rounded-xl bg-surface-raised/30">
                    <p className="text-[11px] uppercase font-semibold text-text-muted">Spent Today</p>
                    <p className="text-xl font-bold font-mono text-text mt-1">
                      ${(budgetView.usage?.today_cost_usd || 0).toFixed(2)}
                    </p>
                  </div>
                  <div className="p-3.5 border border-border rounded-xl bg-surface-raised/30">
                    <p className="text-[11px] uppercase font-semibold text-text-muted">Spent This Month</p>
                    <p className="text-xl font-bold font-mono text-text mt-1">
                      ${(budgetView.usage?.month_cost_usd || 0).toFixed(2)} / ${budgetView.budget?.monthly_usd || 0}
                    </p>
                  </div>
                </div>
              )}

              <div className="space-y-3">
                <label className="text-xs font-semibold uppercase text-text-muted">Select Preset</label>
                <div className="grid grid-cols-2 gap-3">
                  <button
                    type="button"
                    onClick={() => {
                      setBudgetPreset('free')
                      setDailyCalls(15)
                      setInteractiveCalls(5)
                      setMonthlyCap(0.0)
                    }}
                    className={`p-3.5 rounded-xl border text-left cursor-pointer transition-all shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                      budgetPreset === 'free'
                        ? 'border-accent bg-accent-soft text-on-accent-soft font-bold'
                        : 'border-border bg-surface text-text hover:bg-surface-raised'
                    }`}
                  >
                    <div className="font-bold">Free Tier ($0/mo)</div>
                    <div className="text-xs mt-1 opacity-90">15 pipeline calls/day, 5 interactive calls/day, free embedding models.</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setBudgetPreset('paid')
                      setDailyCalls(40)
                      setInteractiveCalls(20)
                      setMonthlyCap(5.0)
                    }}
                    className={`p-3.5 rounded-xl border text-left cursor-pointer transition-all shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                      budgetPreset === 'paid'
                        ? 'border-accent bg-accent-soft text-on-accent-soft font-bold'
                        : 'border-border bg-surface text-text hover:bg-surface-raised'
                    }`}
                  >
                    <div className="font-bold">Paid Tier ($5/mo cap)</div>
                    <div className="text-xs mt-1 opacity-90">40 pipeline calls/day, 20 interactive calls/day, deeper tailoring.</div>
                  </button>
                </div>
              </div>

              <div className="border-t border-border pt-4 space-y-3">
                <h3 className="text-xs font-bold uppercase text-text-muted">Custom Rate Limits</h3>
                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="text-xs text-text-muted block mb-1">Daily Pipeline Calls</label>
                    <input
                      type="number"
                      value={dailyCalls}
                      onChange={(e) => setDailyCalls(Number(e.target.value))}
                      className="w-full p-2 border border-border rounded-md text-xs font-mono bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                    />
                  </div>
                  <div>
                    <label className="text-xs text-text-muted block mb-1">Daily Interactive Calls</label>
                    <input
                      type="number"
                      value={interactiveCalls}
                      onChange={(e) => setInteractiveCalls(Number(e.target.value))}
                      className="w-full p-2 border border-border rounded-md text-xs font-mono bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                    />
                  </div>
                  <div>
                    <label className="text-xs text-text-muted block mb-1">Monthly USD Cap</label>
                    <input
                      type="number"
                      step="0.5"
                      value={monthlyCap}
                      onChange={(e) => setMonthlyCap(Number(e.target.value))}
                      className="w-full p-2 border border-border rounded-md text-xs font-mono bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                    />
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleSaveBudget}
                  disabled={loading}
                  className="mt-3 px-4 py-2 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Save Budget Settings
                </button>
              </div>
            </div>
          )}

          {/* 3. Profile */}
          {activeTab === 'profile' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-text">Target Profile &amp; Role Families</h2>
                <p className="text-xs text-text-muted mt-1">
                  Customize the roles and parameters jobhunt matches your resumes against.
                </p>
              </div>

              <div>
                <label className="text-xs font-semibold uppercase text-text-muted mb-2.5 block">
                  Select Active Role Families
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                  {familyPresets.map((p) => {
                    const sel = selectedFamilies.includes(p.id)
                    return (
                      <button
                        key={p.id}
                        type="button"
                        aria-pressed={sel}
                        onClick={() =>
                          setSelectedFamilies(
                            sel ? selectedFamilies.filter((x) => x !== p.id) : [...selectedFamilies, p.id]
                          )
                        }
                        className={`p-3 text-left rounded-lg border text-xs cursor-pointer transition-all flex items-center justify-between gap-2 shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring ${
                          sel
                            ? 'border-accent bg-accent-soft text-on-accent-soft font-bold'
                            : 'border-border bg-surface text-text hover:bg-surface-raised'
                        }`}
                      >
                        <span>{p.label}</span>
                        {sel ? <span aria-hidden="true" className="shrink-0 font-bold text-accent">✓</span> : null}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold uppercase text-text-muted mb-2 block">
                  Education Stage
                </label>
                <select
                  value={educationStage}
                  onChange={(e) => setEducationStage(e.target.value)}
                  className="p-2 border border-border rounded-md text-xs bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  <option value="undergraduate">Undergraduate</option>
                  <option value="masters">Master's</option>
                  <option value="phd">PhD</option>
                  <option value="bootcamp">Bootcamp Graduate</option>
                  <option value="self_taught">Self Taught / Industry Experience</option>
                </select>
              </div>

              <div>
                <button
                  type="button"
                  onClick={handleSaveProfilePrefs}
                  disabled={loading}
                  className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Save profile preferences
                </button>
                <p className="mt-2 text-xs text-text-muted">
                  Saved in data/settings.yaml. Your active matching profile itself lives in data/profile/profile.yaml.
                </p>
              </div>
            </div>
          )}

          {/* 4. Resumes */}
          {activeTab === 'resumes' && <ResumesTab />}

          {/* 5. Facts */}
          {activeTab === 'facts' && <FactsTab />}

          {activeTab === 'tailoring' && <TailoringTab />}

          {/* 6. Summaries & Answers */}
          {activeTab === 'summaries' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-text">Profile Summaries &amp; Application Answers</h2>
                <p className="text-xs text-text-muted mt-1">
                  Summary variants (data/profile/summaries.md) and your answers to common application questions. Nothing here is sent to any model.
                </p>
              </div>

              <div className="space-y-3">
                <h3 className="text-xs font-bold uppercase text-text-muted">Application Answers</h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  {Object.entries(answers)
                    .filter(([, value]) => value === null || ['string', 'number', 'boolean'].includes(typeof value))
                    .map(([key, value]) => (
                      <label key={key} className="p-3 border border-border rounded-lg bg-surface-raised/30 block">
                        <span className="text-text-muted block">{key.replace(/_/g, ' ')}</span>
                        <input
                          aria-label={key}
                          className="mt-1 w-full p-1.5 border border-border rounded-md bg-surface text-text text-xs"
                          value={answerEdits[key] ?? (value === null ? '' : String(value))}
                          onChange={(e) => setAnswerEdits({ ...answerEdits, [key]: e.target.value })}
                        />
                      </label>
                    ))}
                </div>
                <button
                  type="button"
                  onClick={handleSaveAnswers}
                  disabled={loading || Object.keys(answerEdits).length === 0}
                  className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs"
                >
                  Save answers
                </button>
              </div>

              <div className="space-y-3">
                <h3 className="text-xs font-bold uppercase text-text-muted">Summary variants</h3>
                {variants.length === 0 ? (
                  <p className="text-xs text-text-muted">No summary variants yet.</p>
                ) : (
                  <div className="space-y-2">
                    {variants.map((variant, index) => (
                      <div key={variant.id} className="p-3 border border-border rounded-lg bg-surface-raised/20 text-xs space-y-2">
                        <label className="flex items-center gap-2 font-bold text-text">
                          <input
                            type="checkbox"
                            className="size-4 accent-accent"
                            checked={variant.ticked}
                            onChange={(e) => setVariants(variants.map((v, i) => (i === index ? { ...v, ticked: e.target.checked } : v)))}
                          />
                          {variant.id} {variant.title}
                        </label>
                        <textarea
                          aria-label={`Summary ${variant.id}`}
                          rows={3}
                          className="w-full p-2 border border-border rounded-md bg-surface text-text text-xs"
                          value={variant.text}
                          onChange={(e) => setVariants(variants.map((v, i) => (i === index ? { ...v, text: e.target.value } : v)))}
                        />
                      </div>
                    ))}
                    <button
                      type="button"
                      onClick={handleSaveVariants}
                      disabled={loading}
                      className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs"
                    >
                      Save summaries
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* 7. Sources */}
          {activeTab === 'sources' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-text">Job Feeds &amp; ATS Adapters</h2>
                <p className="text-xs text-text-muted mt-1">
                  Toggle which scrapers run during automated ingestion.
                </p>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {Object.entries(sources).map(([src, enabled]) => (
                  <label key={src} className="p-3 border border-border rounded-lg bg-surface-raised/20 hover:bg-surface-raised/50 flex justify-between items-center text-xs capitalize cursor-pointer transition-colors shadow-xs">
                    <span className="font-medium text-text">{src.replace('_', ' ')}</span>
                    <input
                      type="checkbox"
                      checked={enabled}
                      onChange={(e) => setSources({ ...sources, [src]: e.target.checked })}
                      className="size-4 rounded accent-accent"
                    />
                  </label>
                ))}
              </div>
              <button
                type="button"
                onClick={handleSaveSources}
                disabled={loading || Object.keys(sources).length === 0}
                className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs"
              >
                Save sources
              </button>
            </div>
          )}

          {/* 8. Schedule */}
          {activeTab === 'schedule' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-text">Background Schedule Times</h2>
                <p className="text-xs text-text-muted mt-1">
                  Times are saved in data/settings.yaml. Run <code className="font-mono">jobhunt schedule-install</code> again to apply them to Windows Task Scheduler.
                </p>
              </div>
              {scheduleData && (
                <div className="p-4 bg-surface-raised/30 border border-border rounded-xl text-xs space-y-3 text-text">
                  <label className="block">
                    <span className="font-semibold">Ingest times (comma separated, HH:MM)</span>
                    <input
                      aria-label="Ingest times"
                      className="mt-1 w-full p-1.5 border border-border rounded-md bg-surface text-text font-mono"
                      value={ingestTimes}
                      onChange={(e) => setIngestTimes(e.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="font-semibold">Match time (HH:MM)</span>
                    <input
                      aria-label="Match time"
                      className="mt-1 w-full p-1.5 border border-border rounded-md bg-surface text-text font-mono"
                      value={matchTime}
                      onChange={(e) => setMatchTime(e.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="font-semibold">Timezone</span>
                    <p className="text-[11px] text-text-muted mt-0.5">
                      Detected machine timezone: <code className="font-mono text-text">{scheduleData.detected_timezone || scheduleData.timezone}</code>
                      {scheduleData.daily_reset_note ? ` · ${scheduleData.daily_reset_note}` : ''}
                    </p>
                    <select
                      aria-label="Timezone"
                      className="mt-1 w-full p-1.5 border border-border rounded-md bg-surface text-text font-mono"
                      value={scheduleTimezone}
                      onChange={(e) => setScheduleTimezone(e.target.value)}
                    >
                      {(scheduleData.available_timezones || [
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
                      ]).map((tz: string) => (
                        <option key={tz} value={tz}>
                          {tz === 'auto'
                            ? `Auto-detect (${scheduleData.detected_timezone || scheduleData.timezone || 'UTC'})`
                            : tz}
                        </option>
                      ))}
                      {scheduleTimezone &&
                        scheduleTimezone !== 'auto' &&
                        !(scheduleData.available_timezones || []).includes(scheduleTimezone) && (
                          <option value={scheduleTimezone}>{scheduleTimezone}</option>
                        )}
                    </select>
                  </label>
                  <label className="flex items-start gap-2.5 pt-1 cursor-pointer">
                    <input
                      type="checkbox"
                      aria-label="Skip heavy tasks on battery"
                      checked={skipHeavyOnBattery}
                      onChange={(e) => setSkipHeavyOnBattery(e.target.checked)}
                      className="mt-0.5 size-4 rounded accent-accent"
                    />
                    <span>
                      <span className="font-semibold block">Skip heavy tasks on battery</span>
                      <span className="text-[11px] text-text-muted">
                        Wait until the laptop is plugged in before starting long runs (ingest, match, discover, triage) so a multi-hour job does not drain your battery.
                      </span>
                    </span>
                  </label>
                  <button
                    type="button"
                    onClick={handleSaveSchedule}
                    disabled={loading}
                    className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs"
                  >
                    Save schedule
                  </button>
                </div>
              )}
            </div>
          )}

          {/* 9. Gmail */}
          {activeTab === 'gmail' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-text">Gmail Integration</h2>
                <p className="text-xs text-text-muted mt-1">
                  Read-only email alert parsing.
                </p>
              </div>

              {gmailStatus && (
                <div className="p-4 bg-surface-raised/30 border border-border rounded-xl text-xs space-y-2 text-text">
                  <p>
                    <strong className="text-text font-semibold">Status: </strong>
                    <span className="capitalize font-semibold text-accent">{gmailStatus.status}</span>
                  </p>
                  <p>
                    <strong className="text-text font-semibold">OAuth Credentials: </strong>
                    <span className="text-text-muted">{gmailStatus.client_present ? '✓ Present' : '✕ Missing (credentials.json)'}</span>
                  </p>
                  <p>
                    <strong className="text-text font-semibold">Token: </strong>
                    <span className="text-text-muted">{gmailStatus.token_present ? '✓ Authorized (token.json)' : '✕ Not Authorized'}</span>
                  </p>
                  <p className="text-text-muted mt-2">{gmailStatus.note}</p>
                </div>
              )}
            </div>
          )}

          {/* 10. Danger Zone */}
          {activeTab === 'danger' && (
            <div className="space-y-6">
              <div>
                <h2 className="text-lg font-bold text-on-danger-soft">Danger Zone</h2>
                <p className="text-xs text-text-muted mt-1">
                  Safe workspace archives, data moves to trash, and non-destructive setup resets. No silent file deletions.
                </p>
              </div>

              <div className="p-4 border border-border rounded-xl bg-surface flex justify-between items-center shadow-xs">
                <div>
                  <h3 className="text-sm font-semibold text-text">Run Setup Again</h3>
                  <p className="text-xs text-text-muted mt-0.5">
                    Re-opens the first-run wizard non-destructively so you can walk through setup on a copy.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleRunSetupAgain}
                  disabled={loading}
                  className="px-4 py-2 border border-border rounded-md text-xs font-semibold text-text bg-surface hover:bg-surface-raised disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Run Setup Again
                </button>
              </div>

              <div className="p-4 border border-warning/50 bg-warning-soft/30 rounded-xl flex justify-between items-center shadow-xs">
                <div>
                  <h3 className="text-sm font-semibold text-warning">Move My Data Aside</h3>
                  <p className="text-xs text-text-muted mt-0.5">
                    Moves <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/</code> contents (except backups) into <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/trash/&lt;timestamp&gt;/</code> after confirmation. Never deletes silently.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setMoveAsideModal(true)}
                  className="px-4 py-2 bg-warning text-on-warning font-bold rounded-md text-xs hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Move Data Aside…
                </button>
              </div>

              <div className="p-4 border border-border rounded-xl bg-surface flex justify-between items-center shadow-xs">
                <div>
                  <h3 className="text-sm font-semibold text-text">Restore Data from Trash</h3>
                  <p className="text-xs text-text-muted mt-0.5">
                    Restore previously archived data from a <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/trash/&lt;timestamp&gt;/</code> folder back into active workspace.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setRestoreModal(true)}
                  className="px-4 py-2 border border-border rounded-md text-xs font-semibold text-text bg-surface hover:bg-surface-raised disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
                >
                  Restore Aside…
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {moveAsideModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-surface border border-border rounded-xl max-w-md w-full p-6 shadow-2xl space-y-4 text-text animate-sheet-in">
            <h3 className="text-base font-bold text-warning">Move My Data Aside</h3>
            <p className="text-xs text-text-muted leading-relaxed">
              This safely moves active files in <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/</code> to <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/trash/&lt;timestamp&gt;/</code> without deleting anything.
              Type <strong className="font-mono text-warning">MOVE DATA ASIDE</strong> to confirm.
            </p>
            <input
              type="text"
              value={confirmPhrase}
              onChange={(e) => setConfirmPhrase(e.target.value)}
              placeholder="Type MOVE DATA ASIDE"
              className="w-full p-2 border border-border rounded-md text-xs font-mono bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
            />
            <label className="flex items-center gap-2 text-xs text-text cursor-pointer">
              <input
                type="checkbox"
                checked={includeSecrets}
                onChange={(e) => setIncludeSecrets(e.target.checked)}
                className="size-4 rounded accent-accent"
              />
              <span>Also move <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">.secrets/</code> (optional)</span>
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => {
                  setMoveAsideModal(false)
                  setConfirmPhrase('')
                }}
                className="px-3 py-1.5 border border-border rounded-md text-xs font-medium text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleMoveDataAside}
                disabled={confirmPhrase !== 'MOVE DATA ASIDE' || loading}
                className="px-4 py-1.5 bg-warning text-on-warning font-bold rounded-md text-xs disabled:opacity-50 hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Move Data Aside
              </button>
            </div>
          </div>
        </div>
      )}

      {restoreModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="bg-surface border border-border rounded-xl max-w-md w-full p-6 shadow-2xl space-y-4 text-text animate-sheet-in">
            <h3 className="text-base font-bold text-text">Restore Data from Trash</h3>
            <p className="text-xs text-text-muted leading-relaxed">
              Enter the folder timestamp name located in <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">data/trash/</code> (e.g. <code>20261030_120000</code>).
            </p>
            <input
              type="text"
              value={restoreTimestamp}
              onChange={(e) => setRestoreTimestamp(e.target.value)}
              placeholder="e.g. 20261030_120000"
              className="w-full p-2 border border-border rounded-md text-xs font-mono bg-surface text-text focus-visible:ring-2 focus-visible:ring-focus-ring"
            />
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => {
                  setRestoreModal(false)
                  setRestoreTimestamp('')
                }}
                className="px-3 py-1.5 border border-border rounded-md text-xs font-medium text-text bg-surface hover:bg-surface-raised cursor-pointer shadow-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleRestoreAside}
                disabled={!restoreTimestamp.trim() || loading}
                className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold disabled:opacity-50 hover:opacity-90 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
              >
                Restore
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

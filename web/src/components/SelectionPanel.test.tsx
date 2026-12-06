import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { DynamicSelection } from '../api/types'
import { TailoringTab } from '../pages/settings/TailoringTab'
import { mockApi, renderWithProviders } from '../test/utils'
import { ComparePanel, EvidenceGaps, SelectionPanel } from './SelectionPanel'

const fact = (id: string, text: string, covered: string[] = []) => ({
  fact_id: id,
  text,
  variant: 'full',
  pinned: false,
  reason: covered.length ? `covers ${covered.join(', ')}` : 'best remaining by score',
  score: { fact_id: id, parts: { terms: 0.62, impact: 1 }, total: 0.71, covered, unavailable: ['semantic'] },
  gain: 0.4,
  has_shorter: false,
})

const dynamic: DynamicSelection = {
  entries: [
    { entry_id: 'P-cache', kind: 'project', title: 'Distributed LRU Cache', flagship: true, source: 'project:1', facts: [fact('U-1', 'Implemented Raft in Go.', ['go', 'raft'])] },
    { entry_id: 'T-intern', kind: 'experience', title: 'Intern, CloudScale', flagship: false, source: 'base_tex', facts: [fact('T-9', 'Cut latency 32%.')] },
  ],
  alternatives: [{ fact_id: 'U-2', entry: 'Distributed LRU Cache', text: 'Reduced lock contention by 35 percent.', value: 0.3, covered: ['concurrency'], reason: 'lower value than what was chosen' }],
  gaps: [{ term: 'kubernetes', weight: 2.5, in_title: true, evidence_in_pool: false, listed_in_skills: false }],
  plan: { used: false, reason: 'model plan not requested (tailoring.dynamic.use_model_plan is off)', boosts: {}, avoid: [], ignored_ids: [] },
  fill: 0.89,
  loops: 3,
  weights_used: { terms: 0.4 },
  unavailable_parts: ['semantic'],
  ordering: 'relevance',
  section_order: 'default',
  family: 'systems',
  level: null,
  locks: [],
  excludes: [],
  pool: { projects: 10, facts: 40, held_back: [] },
  limits: { min_projects: 2, max_projects: 5, max_bullets_per_entry: 4 },
}

describe('SelectionPanel', () => {
  it('shows each fact with its reason, score parts, covered terms, fill and page count', () => {
    mockApi({})
    renderWithProviders(<SelectionPanel jobId={7} dynamic={dynamic} pages={1} />)
    expect(screen.getByText('Implemented Raft in Go.')).toBeInTheDocument()
    expect(screen.getByText(/Why: covers go, raft/)).toBeInTheDocument()
    expect(screen.getAllByText(/terms 0.62 · impact 1.00/).length).toBeGreaterThan(0)
    expect(screen.getByTestId('fill-line')).toHaveTextContent('Page fill 89% · 1 page · 40 approved facts in 10 projects')
    expect(screen.getByText(/Reduced lock contention by 35 percent/)).toBeInTheDocument()
    expect(screen.getByText(/never writes resume text/)).toBeInTheDocument()
  })

  it('locks and excludes facts, then re-tailors with exactly those choices', async () => {
    const api = mockApi({ 'POST /api/jobs/7/tailor': () => ({ id: 3, status: 'ok', mode: 'deterministic', message: null }) })
    renderWithProviders(<SelectionPanel jobId={7} dynamic={dynamic} pages={1} />)
    const retailor = screen.getByRole('button', { name: 'Re-tailor with these choices' })
    expect(retailor).toBeDisabled()
    const first = screen.getByText('Implemented Raft in Go.').closest('li') as HTMLElement
    fireEvent.click(within(first).getByRole('button', { name: 'Exclude' }))
    const near = screen.getByText(/Reduced lock contention/).closest('li') as HTMLElement
    fireEvent.click(within(near).getByRole('button', { name: 'Lock' }))
    expect(within(first).getByRole('button', { name: 'Exclude' })).toHaveAttribute('aria-pressed', 'true')
    expect(retailor).toBeEnabled()
    fireEvent.click(retailor)
    await waitFor(() => expect(api.callsTo('POST', '/api/jobs/7/tailor')).toHaveLength(1))
    expect(api.lastCall('POST', '/api/jobs/7/tailor')?.body).toEqual({ force: true, mode: 'dynamic', locks: ['U-2'], excludes: ['U-1'] })
  })

  it('a locked fact cannot also be excluded', () => {
    mockApi({})
    renderWithProviders(<SelectionPanel jobId={7} dynamic={dynamic} />)
    const first = screen.getByText('Implemented Raft in Go.').closest('li') as HTMLElement
    fireEvent.click(within(first).getByRole('button', { name: 'Lock' }))
    fireEvent.click(within(first).getByRole('button', { name: 'Exclude' }))
    expect(within(first).getByRole('button', { name: 'Lock' })).toHaveAttribute('aria-pressed', 'false')
    expect(within(first).getByRole('button', { name: 'Exclude' })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('EvidenceGaps', () => {
  it('explains the no-claim rule and opens the fact form with the term filled in', async () => {
    mockApi({ 'GET /api/facts': () => ({ facts: [], entries: [{ id: 'P-cache', name: 'Distributed LRU Cache' }] }) })
    renderWithProviders(<EvidenceGaps gaps={dynamic.gaps} />)
    expect(screen.getByText(/will not claim a requirement until an approved fact supports it/)).toBeInTheDocument()
    expect(screen.getByText('in the job title')).toBeInTheDocument()
    expect(screen.getByText(/No approved fact shows it/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Add a fact for kubernetes' }))
    const form = await screen.findByRole('form', { name: 'Add a fact' })
    expect(within(form).getByText('kubernetes')).toBeInTheDocument()            // pre-filled keyword chip
    expect(within(form).getByRole('note')).toHaveTextContent(/will not claim a requirement/)
  })

  it('says so when nothing is missing', () => {
    mockApi({})
    renderWithProviders(<EvidenceGaps gaps={[]} />)
    expect(screen.getByText(/Every top requirement of this job is shown/)).toBeInTheDocument()
  })
})

describe('ComparePanel', () => {
  it('builds both sides on demand and shows coverage, projects and the validator state', async () => {
    const side = (engine: 'classic' | 'dynamic', coverage: number, projects: string[]) => ({
      engine, status: 'ok', pages: 1, fill: 0.9, validator_ok: true, coverage, projects, bullets: 8, missing: [], has_pdf: true, pdf: `/api/tailoring/compare/7/${engine}/pdf`,
    })
    const api = mockApi({
      'POST /api/jobs/7/tailor/compare': () => ({ job_id: 7, classic: side('classic', 0.4, ['A']), dynamic: side('dynamic', 0.7, ['A', 'B']) }),
    })
    renderWithProviders(<ComparePanel jobId={7} locks={['U-2']} excludes={[]} />)
    expect(api.calls).toHaveLength(0)                              // nothing runs until the click
    fireEvent.click(screen.getByRole('button', { name: 'Compare with classic' }))
    expect(await screen.findByTestId('compare-dynamic')).toHaveTextContent('Requirement coverage: 70%')
    expect(screen.getByTestId('compare-classic')).toHaveTextContent('Requirement coverage: 40%')
    expect(screen.getByTestId('compare-dynamic')).toHaveTextContent('Projects: A, B')
    expect(api.lastCall('POST', '/api/jobs/7/tailor/compare')?.body).toEqual({ locks: ['U-2'], excludes: [] })
  })

  it('shows why a side is unavailable', async () => {
    mockApi({
      'POST /api/jobs/7/tailor/compare': () => ({
        job_id: 7,
        classic: { engine: 'classic', status: 'ok', pages: 1, fill: 0.9, validator_ok: true, coverage: 0.4, projects: [], bullets: 5, has_pdf: false, pdf: null },
        dynamic: { engine: 'dynamic', status: 'unavailable', message: 'Dynamic tailoring is not available for ai: no real project block', has_pdf: false, pdf: null },
      }),
    })
    renderWithProviders(<ComparePanel jobId={7} />)
    fireEvent.click(screen.getByRole('button', { name: 'Compare with classic' }))
    expect(await screen.findByText(/no real project block/)).toBeInTheDocument()
  })
})

const settingsView = {
  mode: 'classic',
  dynamic: {
    min_projects: 2, max_projects: 5, min_bullets_per_entry: 1, max_bullets_per_entry: 4, ordering: 'relevance', section_order: 'default',
    plan_boost: 0.15, use_model_plan: false, weights: { semantic: 0.2, terms: 0.4, family: 0.08, impact: 0.1, recency: 0.05, priority: 0.1, flagship: 0.07 },
    fill_target_min: 0.85,
  },
  strength: { low_below: 0.5, high_from: 0.75 },
  choices: { ordering: ['relevance', 'reverse_chronological'], section_order: ['default', 'projects_first', 'experience_first', 'by_family'], weights: ['semantic', 'terms', 'family', 'impact', 'recency', 'priority', 'flagship'] },
  support: [{ base: 'ai', template_id: 'custom_macros', dynamic_ready: true, reasons: [] }],
}

describe('Settings > Tailoring', () => {
  it('shows the mode and which resumes can use dynamic', async () => {
    mockApi({ 'GET /api/settings/tailoring': () => settingsView })
    renderWithProviders(<TailoringTab />)
    expect(await screen.findByRole('radio', { name: /Classic/ })).toBeChecked()
    expect(screen.getByText('dynamic ready')).toBeInTheDocument()
  })

  it('disables dynamic and says why when no base resume can use it', async () => {
    mockApi({
      'GET /api/settings/tailoring': () => ({ ...settingsView, support: [{ base: 'ai', template_id: 'moderncv', dynamic_ready: false, reasons: ['template moderncv is not supported for dynamic tailoring'] }] }),
    })
    renderWithProviders(<TailoringTab />)
    expect(await screen.findByRole('radio', { name: /Dynamic/ })).toBeDisabled()
    expect(screen.getByText('classic only')).toBeInTheDocument()
    expect(screen.getByText(/not supported for dynamic tailoring/)).toBeInTheDocument()
  })

  it('saves mode and engine settings in one PUT', async () => {
    const api = mockApi({
      'GET /api/settings/tailoring': () => settingsView,
      'PUT /api/settings/tailoring': () => ({ ...settingsView, status: 'ok', mode: 'dynamic' }),
    })
    renderWithProviders(<TailoringTab />)
    fireEvent.click(await screen.findByRole('radio', { name: /Dynamic/ }))
    fireEvent.change(screen.getByLabelText('Maximum projects'), { target: { value: '4' } })
    fireEvent.change(screen.getByLabelText('Project ordering'), { target: { value: 'reverse_chronological' } })
    fireEvent.change(screen.getByLabelText('Section order'), { target: { value: 'projects_first' } })
    fireEvent.change(screen.getByLabelText('Weight terms'), { target: { value: '0.5' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save tailoring settings' }))
    expect(await screen.findByText('Tailoring settings saved.')).toBeInTheDocument()
    const body = api.lastCall('PUT', '/api/settings/tailoring')?.body as { mode: string; dynamic: Record<string, unknown> }
    expect(body.mode).toBe('dynamic')
    expect(body.dynamic).toMatchObject({ max_projects: 4, ordering: 'reverse_chronological', section_order: 'projects_first' })
    expect((body.dynamic.weights as Record<string, number>).terms).toBe(0.5)
  })

  it('shows the server’s reason when a save is refused', async () => {
    mockApi({
      'GET /api/settings/tailoring': () => settingsView,
      'PUT /api/settings/tailoring': () => new Response(JSON.stringify({ detail: 'min_projects cannot be larger than max_projects' }), { status: 422, headers: { 'Content-Type': 'application/json' } }),
    })
    renderWithProviders(<TailoringTab />)
    fireEvent.click(await screen.findByRole('button', { name: 'Save tailoring settings' }))
    expect(await screen.findByText(/min_projects cannot be larger than max_projects/)).toBeInTheDocument()
  })
})

import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { mockApi, renderWithProviders } from '../test/utils'
import { ProjectsPage } from './ProjectsPage'

const sampleProject1 = {
  id: 1,
  profile_id: 'default',
  slug: 'distributed-orchestrator',
  title: 'Distributed Orchestrator',
  status: 'active' as const,
  role: 'Lead Architect',
  start: '2023-01',
  end: '2023-08',
  links: ['https://github.com/alexchen/orchestrator'],
  stack: ['Python', 'FastAPI', 'Redis', 'PostgreSQL'],
  one_liner: 'High-throughput distributed coordinator handling 50k events/sec.',
  detail_text:
    'Engineered a distributed task coordinator in Python and FastAPI to eliminate database contention. Integrated Redis for lock orchestration and Postgres for persistence. Scaled throughput to 50k events/sec and cut P99 latency by 35%.',
  priority: 3,
  flagship: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
  content_hash: 'abc123hash',
  facts_approved: 3,
  facts_stale: 0,
}

const sampleProject2 = {
  id: 2,
  profile_id: 'default',
  slug: 'rag-evaluator',
  title: 'RAG Evaluator',
  status: 'active' as const,
  role: 'AI Engineer',
  start: '2023-09',
  end: 'Present',
  links: [],
  stack: ['Python', 'LangChain', 'Qdrant'],
  one_liner: 'Automated retrieval-augmented generation benchmarking pipeline.',
  detail_text:
    'Built an offline evaluation framework for RAG systems using Qdrant vector database. Evaluated 12k query pairs and reduced context hallucination by 40%.',
  priority: 2,
  flagship: false,
  created_at: '2026-11-02T00:00:00Z',
  updated_at: '2026-11-02T00:00:00Z',
  content_hash: 'def456hash',
  facts_approved: 2,
  facts_stale: 1,
}

const sampleFacets = {
  stacks: ['Python', 'FastAPI', 'Redis', 'PostgreSQL', 'LangChain', 'Qdrant'],
  active_count: 2,
  archived_count: 0,
  flagship_count: 1,
  facts_approved_total: 5,
  facts_stale_total: 1,
}

const sampleDetail1 = {
  status: 'ok',
  project: sampleProject1,
  facts: [
    {
      fact_id: 'dist_orch_001',
      text: 'Engineered a distributed task coordinator in Python and FastAPI.',
      source_quote: 'Engineered a distributed task coordinator in Python and FastAPI',
      stale: false,
      metric: '50k events/sec',
      tags: ['backend', 'distributed'],
      keywords: ['Python', 'FastAPI', 'Redis'],
      variants: ['Built distributed orchestrator in Python.'],
      ticked: true,
      archived: false,
      created_at: '2026-11-01T00:00:00Z',
      updated_at: '2026-11-01T00:00:00Z',
    },
  ],
}

const handlers = () => ({
  'GET /api/projects': () => ({
    projects: [sampleProject1, sampleProject2],
    total: 2,
    facets: sampleFacets,
  }),
  'GET /api/projects/1': () => sampleDetail1,
  'GET /api/projects/2': () => ({
    status: 'ok',
    project: sampleProject2,
    facts: [
      {
        fact_id: 'rag_001',
        text: 'Built an offline evaluation framework for RAG systems.',
        source_quote: 'Built an offline evaluation framework for RAG systems',
        stale: true,
        metric: '12k queries',
        tags: ['ai'],
        keywords: ['Python', 'Qdrant'],
        variants: [],
        ticked: true,
        archived: false,
        created_at: '2026-11-02T00:00:00Z',
        updated_at: '2026-11-02T00:00:00Z',
      },
    ],
  }),
})

describe('ProjectsPage', () => {
  it('renders projects list with facets counters and cards', async () => {
    mockApi(handlers())
    renderWithProviders(<ProjectsPage />, '/projects')

    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument()
    expect(await screen.findByText('Distributed Orchestrator')).toBeInTheDocument()
    expect(await screen.findByText('RAG Evaluator')).toBeInTheDocument()

    // Facets
    expect(screen.getByText('Active')).toBeInTheDocument()
    expect(screen.getByText('Flagship')).toBeInTheDocument()
    expect(screen.getByText('Approved Facts')).toBeInTheDocument()
    expect(screen.getByText('Stale Facts')).toBeInTheDocument()

    // Project card details
    expect(screen.getAllByText(/⭐ Flagship/).length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText('distributed-orchestrator')).toBeInTheDocument()
    expect(screen.getByText(/3 approved/)).toBeInTheDocument()
  })

  it('filters projects by search text', async () => {
    const user = userEvent.setup()
    mockApi(handlers())
    renderWithProviders(<ProjectsPage />, '/projects')

    const searchInput = await screen.findByPlaceholderText(/Search projects by title/)
    await user.type(searchInput, 'Orchestrator')
    expect(searchInput).toHaveValue('Orchestrator')
  })

  it('opens project editor and displays helper checklist and character counter', async () => {
    const user = userEvent.setup()
    mockApi(handlers())
    renderWithProviders(<ProjectsPage />, '/projects')

    await user.click(await screen.findByText('Distributed Orchestrator'))

    expect(await screen.findByRole('heading', { name: 'Distributed Orchestrator' })).toBeInTheDocument()
    expect(await screen.findByDisplayValue(/Engineered a distributed task coordinator/)).toBeInTheDocument()
    expect(screen.getByText(/Describe the project in detail/)).toBeInTheDocument()
    expect(screen.getByText(/Scale & Numbers/)).toBeInTheDocument()
    expect(screen.getByText(/20,000 characters/)).toBeInTheDocument()

    // Back button works
    await user.click(screen.getByRole('button', { name: /Back to Projects/ }))
    expect(await screen.findByText('Distributed Orchestrator')).toBeInTheDocument()
  })

  it('suggests facts from write-up with token estimate and boundary disclaimer', async () => {
    const user = userEvent.setup()
    const api = mockApi({
      ...handlers(),
      'POST /api/projects/1/suggest-facts': () => ({
        status: 'ok',
        model: 'gemini-2.5-flash',
        valid_count: 1,
        rejected_count: 1,
        valid_candidates: [
          {
            candidate: {
              text: 'Engineered a distributed task coordinator in Python and FastAPI.',
              skills: ['Python', 'FastAPI'],
              metric: '50k events/sec',
              evidence_quote: 'Engineered a distributed task coordinator in Python and FastAPI',
              style_tags: ['backend'],
              variants: ['Built distributed orchestrator in Python.'],
            },
            valid: true,
            problems: [],
            rule_broken: null,
            is_duplicate: false,
            duplicate_fact_id: null,
            duplicate_fact_text: null,
          },
        ],
        rejected_candidates: [
          {
            candidate: {
              text: 'Managed team of 10 engineers in production Kubernetes deployment.',
              skills: ['Kubernetes'],
              metric: null,
              evidence_quote: 'Engineered a distributed task coordinator',
              style_tags: ['devops'],
              variants: [],
            },
            valid: false,
            problems: ["Contains unsupported claim 'managed team of 10 engineers' not grounded in write-up"],
            rule_broken: 'Unsupported claim words',
            is_duplicate: false,
            duplicate_fact_id: null,
            duplicate_fact_text: null,
          },
        ],
      }),
      'POST /api/projects/1/approve-facts': () => ({
        status: 'ok',
        approved_count: 1,
        facts: [],
        facts_hash: 'new_hash_999',
      }),
    })

    renderWithProviders(<ProjectsPage />, '/projects')
    await user.click(await screen.findByText('Distributed Orchestrator'))

    expect(await screen.findByDisplayValue(/Engineered a distributed task coordinator/)).toBeInTheDocument()
    const suggestBtn = screen.getByRole('button', { name: /Suggest facts from this project/ })
    expect(screen.getByText(/1 interactive Gemini call/)).toBeInTheDocument()

    await user.click(suggestBtn)

    // Verify boundary announcement banner
    expect(
      await screen.findByText(/they also appear as new project blocks on a\s+tailored resume, in your template’s own style/i)
    ).toBeInTheDocument()

    // Valid candidate fact displayed within candidate facts review region
    const reviewRegion = screen.getByRole('region', { name: 'Candidate facts review' })
    expect(within(reviewRegion).getByText('Engineered a distributed task coordinator in Python and FastAPI.')).toBeInTheDocument()
    expect(within(reviewRegion).getByText('Source quote:')).toBeInTheDocument()
    expect(within(reviewRegion).getByText('Metric: 50k events/sec')).toBeInTheDocument()

    // Rejected candidate listed with rule broken
    expect(within(reviewRegion).getByText(/Managed team of 10 engineers/)).toBeInTheDocument()
    expect(within(reviewRegion).getByText(/Rule broken: Unsupported claim words/)).toBeInTheDocument()

    // Approve candidate
    const approveBtn = within(reviewRegion).getByRole('button', { name: 'Approve' })
    await user.click(approveBtn)

    await waitFor(() => {
      expect(api.calls.some((c) => c.url.pathname.includes('/approve-facts'))).toBe(true)
    })
  })

  it('splits into candidate sentences deterministically as fallback', async () => {
    const user = userEvent.setup()
    mockApi({
      ...handlers(),
      'POST /api/projects/1/split-sentences': () => ({
        status: 'ok',
        valid_count: 1,
        rejected_count: 0,
        valid_candidates: [
          {
            candidate: {
              text: 'Integrated Redis for lock orchestration and Postgres for persistence.',
              skills: ['Redis', 'Postgres'],
              metric: null,
              evidence_quote: 'Integrated Redis for lock orchestration and Postgres for persistence.',
              style_tags: ['backend'],
              variants: [],
            },
            valid: true,
            problems: [],
            rule_broken: null,
            is_duplicate: false,
            duplicate_fact_id: null,
            duplicate_fact_text: null,
          },
        ],
        rejected_candidates: [],
      }),
    })

    renderWithProviders(<ProjectsPage />, '/projects')
    await user.click(await screen.findByText('Distributed Orchestrator'))

    expect(await screen.findByDisplayValue(/Engineered a distributed task coordinator/)).toBeInTheDocument()
    const splitBtn = screen.getByRole('button', { name: /Split into candidate sentences/ })
    await user.click(splitBtn)

    const reviewRegion = await screen.findByRole('region', { name: 'Candidate facts review' })
    expect(
      within(reviewRegion).getAllByText(/Integrated Redis for lock orchestration and Postgres for persistence\./).length
    ).toBeGreaterThanOrEqual(1)
  })

  it('displays stale facts warning when project write-up text changed', async () => {
    mockApi(handlers())
    renderWithProviders(<ProjectsPage />, '/projects')

    const user = userEvent.setup()
    await user.click(await screen.findByText('RAG Evaluator'))

    expect(await screen.findByText(/Write-up changed: Stale facts detected/)).toBeInTheDocument()
    expect(screen.getByText(/Original quote: "Built an offline evaluation framework/)).toBeInTheDocument()
  })

  it('shows an unrecognised-term warning and "Approve All Valid" skips that candidate', async () => {
    const user = userEvent.setup()
    const base = {
      valid: true,
      problems: [] as string[],
      rule_broken: null,
      is_duplicate: false,
      duplicate_fact_id: null,
      duplicate_fact_text: null,
    }
    const api = mockApi({
      ...handlers(),
      'POST /api/projects/1/suggest-facts': () => ({
        status: 'ok',
        valid_count: 2,
        rejected_count: 0,
        valid_candidates: [
          {
            ...base,
            candidate: {
              text: 'Engineered a distributed task coordinator in Python and FastAPI.',
              skills: ['Python'],
              metric: null,
              evidence_quote: 'Engineered a distributed task coordinator in Python and FastAPI',
              style_tags: ['backend'],
              variants: [],
            },
            warnings: [],
            has_warnings: false,
          },
          {
            ...base,
            candidate: {
              text: 'Deployed the coordinator on Kubernetes.',
              skills: [],
              metric: null,
              evidence_quote: 'Engineered a distributed task coordinator',
              style_tags: ['devops'],
              variants: [],
            },
            warnings: ['term not found in your write-up: Kubernetes, check it'],
            unrecognised_terms: ['Kubernetes'],
            has_warnings: true,
          },
        ],
        rejected_candidates: [],
      }),
      'POST /api/projects/1/approve-facts': () => ({ status: 'ok', approved_count: 1, skipped_count: 0, facts: [] }),
    })

    renderWithProviders(<ProjectsPage />, '/projects')
    await user.click(await screen.findByText('Distributed Orchestrator'))
    await screen.findByDisplayValue(/Engineered a distributed task coordinator/)
    await user.click(screen.getByRole('button', { name: /Suggest facts from this project/ }))

    const reviewRegion = await screen.findByRole('region', { name: 'Candidate facts review' })
    expect(within(reviewRegion).getByText(/term not found in your write-up: Kubernetes, check it/)).toBeInTheDocument()
    // the button shows the clean count alongside total valid when a warning holds one back
    const bulk = within(reviewRegion).getByRole('button', { name: 'Approve All Valid (1 of 2)' })
    await user.click(bulk)

    await waitFor(() => {
      const call = api.calls.find((c) => c.url.pathname.includes('/approve-facts'))
      expect(call).toBeTruthy()
      const body = (call?.body ?? {}) as { mode: string; candidates: Array<{ text: string; evidence_quote: string }> }
      expect(body.mode).toBe('approve_all')
      expect(body.candidates).toHaveLength(1)
      expect(body.candidates[0]?.text).toMatch(/FastAPI/)
      expect(body.candidates[0]?.evidence_quote).toMatch(/FastAPI/)
    })
    // the warned candidate stays on screen for the user to check
    expect(within(reviewRegion).getByText('Deployed the coordinator on Kubernetes.')).toBeInTheDocument()
  })

  it('sends flat candidate payload for approve-all with empty optional fields and shows derived stack prompt', async () => {
    const user = userEvent.setup()
    const emptyProj = {
      ...sampleProject1,
      id: 3,
      slug: 'empty-opts',
      title: 'Empty Opts Project',
      stack: [],
      links: [],
      one_liner: '',
      detail_text: 'Built a FastAPI pipeline in Python with 100% coverage ($0.028 measured).',
    }
    const api = mockApi({
      'GET /api/projects': () => ({ projects: [emptyProj], total: 1, facets: sampleFacets }),
      'GET /api/projects/3': () => ({
        status: 'ok',
        project: emptyProj,
        facts: [],
        suggested_stack: ['Python', 'FastAPI'],
      }),
      'POST /api/projects/3/suggest-facts': () => ({
        status: 'ok',
        valid_count: 1,
        rejected_count: 0,
        suggested_stack: ['Python', 'FastAPI'],
        valid_candidates: [
          {
            candidate: {
              text: 'Built a FastAPI pipeline in Python with 100% coverage ($0.028 measured).',
              skills: ['Python', 'FastAPI'],
              metric: '$0.028',
              evidence_quote: 'Built a FastAPI pipeline in Python with 100% coverage ($0.028 measured)',
              style_tags: ['backend'],
              variants: [],
            },
            valid: true,
            problems: [],
            warnings: [],
            has_warnings: false,
            rule_broken: null,
            is_duplicate: false,
            duplicate_fact_id: null,
            duplicate_fact_text: null,
          },
        ],
        rejected_candidates: [],
      }),
      'POST /api/projects/3/approve-facts': () => ({ status: 'ok', approved_count: 1, skipped_count: 0, facts: [] }),
    })

    renderWithProviders(<ProjectsPage />, '/projects')
    await user.click(await screen.findByText('Empty Opts Project'))
    expect(await screen.findByText(/Tech stack is empty: derived from the write-up, confirm\?/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Suggest facts from this project/ }))

    const reviewRegion = await screen.findByRole('region', { name: 'Candidate facts review' })
    await user.click(within(reviewRegion).getByRole('button', { name: 'Approve All Valid (1)' }))

    await waitFor(() => {
      const call = api.calls.find((c) => c.url.pathname.includes('/api/projects/3/approve-facts'))
      expect(call).toBeTruthy()
      const body = (call?.body ?? {}) as { mode: string; candidates: Array<Record<string, unknown>> }
      expect(body.mode).toBe('approve_all')
      expect(body.candidates).toHaveLength(1)
      expect(body.candidates[0]).toHaveProperty('text')
      expect(body.candidates[0]).not.toHaveProperty('candidate')
    })
  })
})

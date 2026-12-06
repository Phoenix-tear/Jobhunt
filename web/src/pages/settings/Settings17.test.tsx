import { fireEvent, screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { jsonResponse, mockApi, renderWithProviders } from '../../test/utils'
import { GeminiTab } from './GeminiTab'
import { ResumesTab } from './ResumesTab'
import { FactsTab } from './FactsTab'
import { FactForm } from './FactForm'
import { SettingsPage } from '../SettingsPage'

const stored = { present: true, last4: '…1111', source: 'saved in Settings', mtime: '2026-11-07T04:47:46+00:00', shadowed_keys: [] }

describe('Settings > Gemini', () => {
  it('shows the stored key from the server on load (a refresh keeps it)', async () => {
    mockApi({ 'GET /api/settings/secrets-status': () => ({ gemini_key: stored }) })
    renderWithProviders(<GeminiTab modelsData={null} />)
    expect(await screen.findByText(/Present \(ending in …1111\)/)).toBeInTheDocument()
    expect(screen.getByText(/from saved in Settings/)).toBeInTheDocument()
  })

  it('saves, then re-reads the status and keeps the message on screen', async () => {
    let current: any = { present: false, last4: '' }
    const api = mockApi({
      'GET /api/settings/secrets-status': () => ({ gemini_key: current }),
      'POST /api/settings/gemini-key': () => {
        current = stored
        return stored
      },
    })
    renderWithProviders(<GeminiTab modelsData={null} />)
    expect(await screen.findByText(/Not configured/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Update API Key/i), { target: { value: 'AIzaSy' + 'NEWkeyNEWkeyNEWkeyNEWkeyNEWkey1111' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save Key' }))
    expect(await screen.findByText(/Present \(ending in …1111\)/)).toBeInTheDocument()
    expect(screen.getByText(/Key saved/)).toBeInTheDocument()
    expect(api.callsTo('GET', '/api/settings/secrets-status').length).toBeGreaterThanOrEqual(2)
    expect(JSON.stringify(api.calls.map((c) => c.url.search))).not.toContain('AIza')
  })

  it('warns about a different older key and removes it from .env only after a confirmation', async () => {
    const api = mockApi({
      'GET /api/settings/secrets-status': () => ({ gemini_key: { ...stored, shadowed_keys: [{ source: '.env', last4: '…2222' }] } }),
      'POST /api/settings/gemini-key/remove-from-env': () => ({ removed: true, backup: '.env.bak', status: stored }),
    })
    renderWithProviders(<GeminiTab modelsData={null} />)
    expect(await screen.findByTestId('shadow-warning')).toHaveTextContent('.env: key ending in …2222')
    fireEvent.click(screen.getByRole('button', { name: /Remove the old key from .env/ }))
    expect(api.callsTo('POST', '/api/settings/gemini-key/remove-from-env')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: /Yes, remove it/ }))
    await waitFor(() => expect(api.lastCall('POST', '/api/settings/gemini-key/remove-from-env')?.body).toEqual({ confirm: true }))
    expect(await screen.findByText(/\.env\.bak/)).toBeInTheDocument()
  })

  it('lists a line per task model and explains failures in words', async () => {
    mockApi({
      'GET /api/settings/secrets-status': () => ({ gemini_key: stored }),
      'POST /api/settings/test-gemini-key': () => ({
        success: true,
        message: 'The key is accepted. 61 models are visible.',
        task_models: [
          { task: 'score', model: 'gemini-3.8-flash', ok: true, message: "'gemini-3.8-flash' is available." },
          { task: 'writing', model: 'gemini-9', ok: false, message: "'gemini-9' is not in your key's model list." },
        ],
        tested: 'stored key',
      }),
    })
    renderWithProviders(<GeminiTab modelsData={null} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Test Stored Key' }))
    expect(await screen.findByText(/The key is accepted/)).toBeInTheDocument()
    expect(screen.getByText(/'gemini-3.8-flash' is available/)).toBeInTheDocument()
    expect(screen.getByText(/'gemini-9' is not in your key's model list/)).toBeInTheDocument()
  })

  it('shows the cost estimate before the optional single request is sent', async () => {
    const api = mockApi({
      'GET /api/settings/secrets-status': () => ({ gemini_key: stored }),
      'GET /api/settings/gemini-ping/estimate': () => ({ model: 'm', estimated_usd: 0.00001, message: 'Uses 1 Gemini call on m (about 30 tokens, about $0.00001).' }),
      'POST /api/settings/gemini-ping': () => ({ ok: true, message: 'Gemini answered the test request.' }),
    })
    renderWithProviders(<GeminiTab modelsData={null} />)
    fireEvent.click(await screen.findByRole('button', { name: /Send one tiny test request/ }))
    expect(await screen.findByText(/Uses 1 Gemini call/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/api/settings/gemini-ping')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: /Send it \(1 call\)/ }))
    expect(await screen.findByText(/Gemini answered the test request/)).toBeInTheDocument()
  })

  it('SettingsPage mounts the tab and reads the status route that exists', async () => {
    const api = mockApi({
      'GET /api/settings/secrets-status': () => ({ gemini_key: stored }),
      'GET /api/settings/models': () => ({ current: { score: 'gemini-3.8-flash' }, warnings: {}, available_models: [] }),
      'GET /api/settings': () => ({ sources: { ashby: { enabled: true } }, stored_overrides: {} }),
      'GET /api/settings/budget': () => ({ budget: {}, usage: {} }),
      'GET /api/profile/role-families/presets': () => ({ presets: [] }),
      'GET /api/profile/application-answers': () => ({}),
      'GET /api/profile/summaries': () => ({ variants: [] }),
      'GET /api/settings/schedule': () => ({ ingest_times: ['09:00'], match_time: '10:00', timezone: 'UTC' }),
      'GET /api/settings/gmail/status': () => ({}),
    })
    renderWithProviders(<SettingsPage />, '/settings?tab=gemini')
    expect(await screen.findByText(/Present \(ending in …1111\)/)).toBeInTheDocument()
    expect(api.callsTo('GET', '/api/settings/secrets-status').length).toBeGreaterThan(0)
  })

  it('shows 403 exact Google message in Settings > Gemini and clears on Re-check button click', async () => {
    const api = mockApi({
      'GET /api/settings/secrets-status': () => ({
        gemini_key: stored,
        gemini_billing: {
          status: 'billing',
          label: 'billing error (403) since 2026-12-04',
          message: 'Pay the outstanding balance at the billing page; adding credits may not fix it.',
          detail: 'HTTP 403 PERMISSION_DENIED: Your billing account has an outstanding balance.',
          recent_error_24h: true,
          recent_code: 403,
        },
      }),
      'POST /api/settings/gemini-billing/recheck': () => ({
        ok: true,
        code: 'ok',
        message: 'Gemini answered the test request.',
        billing: { status: 'ok', label: 'OK', message: 'OK', recent_error_24h: false },
      }),
    })
    renderWithProviders(<GeminiTab modelsData={null} />)
    const box = await screen.findByTestId('gemini-billing-status')
    expect(box).toHaveTextContent('Pay the outstanding balance at the billing page')
    expect(box).toHaveTextContent('Google message: HTTP 403 PERMISSION_DENIED')
    fireEvent.click(screen.getByRole('button', { name: 'Re-check Gemini billing now' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/settings/gemini-billing/recheck')).toHaveLength(1))
    expect(await screen.findByTestId('gemini-billing-status')).toHaveTextContent('Billing Status: OK')
  })
})

const card = {
  id: 'ai',
  label: 'AI resume',
  filename: 'resume_ai.tex',
  exists: true,
  has_pdf: true,
  pages: 1,
  facts_count: 42,
  last_compiled: '2026-11-01T10:00:00Z',
  last_modified: '2026-10-30T10:00:00Z',
  pdf_is_stale: false,
  can_tailor: true,
  compiles: true,
  parses_facts: false,
  template: { template_name: "Jake's Resume" },
  flag_reasons: { compiles: 'Structure is coherent.', parses_facts: 'Cannot read facts from this layout.', can_tailor: 'Safe to reorder.' },
  warnings: [{ line: 3, message: 'Unclosed brace', hint: 'Close it' }],
}

describe('Settings > Resumes', () => {
  it('shows a card with flags, reasons, counts and warnings, and loads the .tex read-only', async () => {
    const api = mockApi({
      'GET /api/resumes/bases': () => ({ bases: [card] }),
      'GET /api/resumes/bases/ai/tex': () => ({ text: '\\documentclass{article}\n\\begin{document}\nHi {\n\\end{document}', warnings: [{ line: 3, message: 'Unclosed brace' }] }),
    })
    renderWithProviders(<ResumesTab />)
    expect(await screen.findByText('AI resume')).toBeInTheDocument()
    expect(screen.getByText("Template: Jake's Resume")).toBeInTheDocument()
    expect(screen.getByText('Cannot read facts from this layout.')).toBeInTheDocument()
    expect(screen.getByText('42')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Facts from this resume' })).toHaveAttribute('href', '/settings?tab=facts&resume=ai')
    fireEvent.click(screen.getByRole('button', { name: 'line 3' }))
    expect(await screen.findByText('Hi {')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copy' })).toBeInTheDocument()
    // opening the page reads only; no state-changing call
    expect(api.calls.every((c) => c.method === 'GET')).toBe(true)
  })

  it('compiles on demand with a progress message and the first-run explanation', async () => {
    let resolveCompile: (value: Response) => void = () => {}
    const api = mockApi({
      'GET /api/resumes/bases': () => ({ bases: [{ ...card, has_pdf: false, last_compiled: null }] }),
      'POST /api/resumes/bases/ai/compile': () => new Promise<Response>((resolve) => (resolveCompile = resolve)),
    })
    renderWithProviders(<ResumesTab />)
    fireEvent.click(await screen.findByRole('button', { name: 'View PDF' }))
    fireEvent.click(screen.getByRole('button', { name: 'Compile now' }))
    expect(await screen.findByText(/first compile can take a minute or two/i)).toBeInTheDocument()
    resolveCompile(jsonResponse({ success: true, message: 'Compiled with tectonic: 1 page(s).' }))
    expect(await screen.findByText(/Compiled with tectonic/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/api/resumes/bases/ai/compile')).toHaveLength(1)
  })

  it('replacing a version asks first and posts multipart to the base id route', async () => {
    const api = mockApi({
      'GET /api/resumes/bases': () => ({ bases: [card] }),
      'POST /api/resumes/bases/ai/replace': () => ({ status: 'ok' }),
    })
    renderWithProviders(<ResumesTab />)
    const input = (await screen.findByLabelText(/Upload a new version/)) as HTMLInputElement
    fireEvent.change(input, { target: { files: [new File(['\\documentclass{article}'], 'new.tex')] } })
    expect(await screen.findByText(/old version is copied to data\/trash first/)).toBeInTheDocument()
    expect(api.callsTo('POST', '/api/resumes/bases/ai/replace')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Replace' }))
    await waitFor(() => expect(api.callsTo('POST', '/api/resumes/bases/ai/replace')).toHaveLength(1))
  })
})

const entries = [{ id: 'T-aaaaaaaa', name: 'Acadmate' }]

describe('Facts: add form', () => {
  it('shows a live counter and the problems the server reports', async () => {
    mockApi({
      'POST /api/facts/validate': () => ({
        cleaned_text: 'Mail me a@b.com',
        characters: 15,
        max: 220,
        line_hint: 1,
        problems: ['Remove the e-mail address; contact details do not belong in a fact.'],
        duplicate: null,
        suggested_keywords: ['python'],
      }),
    })
    renderWithProviders(<FactForm entries={entries} onSaved={() => {}} />)
    fireEvent.change(screen.getByLabelText(/Fact \(one claim/), { target: { value: 'Mail me a@b.com' } })
    expect(await screen.findByText(/Remove the e-mail address/)).toBeInTheDocument()
    expect(screen.getByTestId('fact-counter')).toHaveTextContent('15/220 characters')
    expect(screen.getByRole('button', { name: 'Add fact' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'python' })).toBeInTheDocument()
  })

  it('asks to confirm a near-duplicate and then adds it', async () => {
    let attempts = 0
    const api = mockApi({
      'POST /api/facts/validate': () => ({ cleaned_text: 'x', characters: 1, max: 220, line_hint: 1, problems: [], duplicate: null, suggested_keywords: [] }),
      'POST /api/facts/add': (call) => {
        attempts += 1
        if ((call.body as any).confirm_duplicate) return { fact: { id: 'U-1' } }
        return jsonResponse({ detail: { duplicate: { id: 'T-1', text: 'Built an API' }, message: 'similar' } }, 409)
      },
    })
    let saved = false
    renderWithProviders(<FactForm entries={entries} onSaved={() => (saved = true)} />)
    fireEvent.change(screen.getByLabelText(/Fact \(one claim/), { target: { value: 'Built an API quickly' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add fact' }))
    expect(await screen.findByText(/A very similar fact already exists/)).toBeInTheDocument()
    expect(screen.getByText('“Built an API”')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Add it anyway' }))
    await waitFor(() => expect(saved).toBe(true))
    expect(attempts).toBe(2)
    expect((api.lastCall('POST', '/api/facts/add')?.body as any).confirm_duplicate).toBe(true)
  })
})

describe('Settings > Facts', () => {
  const userFact = {
    id: 'U-1',
    kind: 'user_project',
    text: 'Added by me',
    ticked: true,
    source: 'user_added',
    section: 'project',
    archived: false,
    used_in: 3,
    history: [{ at: '2026-11-07T00:00:00Z', text: 'older wording' }],
  }
  const baseFact = { id: 'T-1', kind: 'project', text: 'From the tex', ticked: true, source: 'base_tex', section: 'project', archived: false, used_in: 0 }

  it('shows provenance, usage counts and history; archive and restore call the API', async () => {
    let archived = false
    const api = mockApi({
      'GET /api/facts': () => ({ facts: [{ ...userFact, archived }, baseFact], entries, total_count: 2, ticked_count: 2, archived_count: archived ? 1 : 0 }),
      'POST /api/facts/archive': (call) => {
        archived = (call.body as any).archived
        return { status: 'ok' }
      },
    })
    renderWithProviders(<FactsTab />, '/settings?tab=facts')
    expect(await screen.findByText('Added by me')).toBeInTheDocument()
    expect(screen.getByText('added by you')).toBeInTheDocument()
    expect(screen.getByText('from your .tex')).toBeInTheDocument()
    expect(screen.getByText('used in 3 tailored resumes')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'History (1)' }))
    expect(screen.getByText(/older wording/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Archive fact U-1' }))
    await waitFor(() => expect(api.lastCall('POST', '/api/facts/archive')?.body).toEqual({ fact_id: 'U-1', archived: true }))
    expect(await screen.findByRole('button', { name: 'Restore fact U-1' })).toBeInTheDocument()
  })

  it('sends the filters to the server and starts from the ?resume= link', async () => {
    const api = mockApi({ 'GET /api/facts': () => ({ facts: [baseFact], entries }) })
    renderWithProviders(<FactsTab />, '/settings?tab=facts&resume=ai')
    await screen.findByText('From the tex')
    expect(api.lastCall('GET', '/api/facts')?.url.searchParams.get('resume')).toBe('ai')
    fireEvent.change(screen.getByLabelText('Used'), { target: { value: 'unused' } })
    await waitFor(() => expect(api.lastCall('GET', '/api/facts')?.url.searchParams.get('used')).toBe('unused'))
  })

  it('opens the add form from the Add fact button', async () => {
    mockApi({ 'GET /api/facts': () => ({ facts: [], entries }) })
    renderWithProviders(<FactsTab />, '/settings?tab=facts')
    fireEvent.click(await screen.findByRole('button', { name: 'Add fact' }))
    expect(await screen.findByRole('form', { name: 'Add a fact' })).toBeInTheDocument()
  })
})

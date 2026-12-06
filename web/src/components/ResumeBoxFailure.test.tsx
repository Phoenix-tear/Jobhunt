import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { mockApi, renderWithProviders } from '../test/utils'
import { ResumeBox } from './ResumeBox'

const version = {
  id: 7, code: 'R-0204', version: 1, lifecycle: 'draft', created_at: '2026-11-06T10:00:00Z', base: 'ai', has_pdf: true,
  advice_source: 'deterministic', model: 'gemini-3.8-flash', cost_usd: 0, stale_profile: false, tailoring_strength: null,
  model_failure: { code: 'billing', text: 'Google says your prepaid credits are used up, so the model was not used. Add credits, then retry.' },
}

describe('ResumeBox model failure', () => {
  it('shows the specific reason and a Retry that opens the cost estimate first', async () => {
    const api = mockApi({
      'GET /api/resumes': () => ({ total: 1, items: [version] }),
      'GET /api/jobs/5/tailor-estimate': () => ({ job_id: 5, model: 'gemini-3.8-flash', estimated_usd: 0.004, interactive_calls_today: 0, interactive_call_cap: 20, blocked: false, message: '', existing_versions: 1, will_use_model: true }),
    })
    renderWithProviders(<ResumeBox job={{ id: 5, best_profile: 'ai' } as any} />)
    expect(await screen.findByText(/prepaid credits are used up/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('group', { name: 'Confirm re-tailor' })).toBeInTheDocument()
    expect(api.callsTo('POST', '/api/jobs/5/tailor')).toHaveLength(0) // nothing is sent until the user confirms
  })
})

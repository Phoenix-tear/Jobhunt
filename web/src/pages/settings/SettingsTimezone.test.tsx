import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../components/Toast'
import { SettingsPage } from '../SettingsPage'
import { SetupWizardPage } from '../SetupWizardPage'

function mockJsonFetch(routes: Record<string, (body?: any) => any>) {
  const calls: Array<{ method: string; url: string; body?: any }> = []
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString()
    const path = url.replace(/^https?:\/\/[^/]+/, '').split('?')[0] ?? ''
    const method = (init?.method || 'GET').toUpperCase()
    const parsedBody = init?.body && typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    calls.push({ method, url: path, body: parsedBody })
    const handler = routes[`${method} ${path}`] || routes[path]
    const payload = handler ? handler(parsedBody) : {}
    return new Response(JSON.stringify(payload), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  return { calls, spy }
}

describe('Settings & Setup Wizard timezone controls (v22)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('shows detected timezone in Settings > Schedule and saves selected timezone', async () => {
    const api = mockJsonFetch({
      'GET /api/settings/secrets-status': () => ({ gemini_key: { present: false } }),
      'GET /api/settings/models': () => ({ current: {}, warnings: {}, available_models: [] }),
      'GET /api/settings': () => ({ sources: {}, stored_overrides: {} }),
      'GET /api/settings/budget': () => ({ budget: {}, usage: {} }),
      'GET /api/profile/role-families/presets': () => ({ presets: [] }),
      'GET /api/profile/application-answers': () => ({}),
      'GET /api/profile/summaries': () => ({ variants: [] }),
      'GET /api/settings/gmail/status': () => ({}),
      'GET /api/settings/schedule': () => ({
        ingest_times: ['06:30', '19:00'],
        match_time: '06:45',
        timezone: 'Asia/Kolkata',
        configured_timezone: 'auto',
        detected_timezone: 'Asia/Kolkata',
        available_timezones: ['auto', 'Asia/Kolkata', 'America/New_York', 'UTC'],
        daily_reset_note: 'resets 05:30 IST',
      }),
      'POST /api/settings/schedule': () => ({ status: 'ok' }),
    })

    render(
      <MemoryRouter initialEntries={['/settings?tab=schedule']}>
        <ToastProvider>
          <SettingsPage />
        </ToastProvider>
      </MemoryRouter>,
    )

    expect(await screen.findByText(/Detected machine timezone:/i)).toBeInTheDocument()
    const select = await screen.findByLabelText('Timezone')
    fireEvent.change(select, { target: { value: 'America/New_York' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save schedule' }))

    await waitFor(() => {
      const saveCall = api.calls.find((c) => c.method === 'POST' && c.url === '/api/settings/schedule')
      expect(saveCall?.body?.timezone).toBe('America/New_York')
    })
  })

  it('shows detected timezone in Setup Wizard Step 7 and saves changes cleanly', async () => {
    const api = mockJsonFetch({
      'GET /api/setup/state': () => ({ completed: false, step: 'schedule' }),
      'GET /api/profile/role-families/presets': () => ({ presets: [] }),
      'GET /api/resumes/bases': () => ({ bases: [] }),
      'GET /api/settings/schedule': () => ({
        timezone: 'America/New_York',
        configured_timezone: 'auto',
        detected_timezone: 'America/New_York',
        available_timezones: ['auto', 'Asia/Kolkata', 'America/New_York', 'UTC'],
      }),
      'POST /api/settings/schedule': () => ({ status: 'ok' }),
      'POST /api/setup/step': () => ({ status: 'ok' }),
    })

    render(
      <MemoryRouter>
        <ToastProvider>
          <SetupWizardPage />
        </ToastProvider>
      </MemoryRouter>,
    )

    expect(await screen.findByText(/Detected local timezone:/i)).toBeInTheDocument()
    const select = await screen.findByLabelText('Timezone')
    fireEvent.change(select, { target: { value: 'UTC' } })
    fireEvent.click(screen.getByRole('button', { name: /Continue to Gmail Alerts/i }))

    await waitFor(() => {
      const saveCall = api.calls.find((c) => c.method === 'POST' && c.url === '/api/settings/schedule')
      expect(saveCall?.body?.timezone).toBe('UTC')
    })
  })
})

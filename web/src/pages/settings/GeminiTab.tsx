import { useCallback, useEffect, useState } from 'react'
import { requestJson } from '../../api/client'
import type { GeminiBillingHealth } from '../../api/types'

export interface KeyStatus {
  present: boolean
  last4: string
  source?: string
  mtime?: string | null
  shadowed_keys?: { source: string; last4: string }[]
}

interface TaskModelLine {
  task: string
  model: string
  ok: boolean
  message: string
}

interface KeyTestResult {
  success: boolean
  message?: string
  error?: string
  models?: string[]
  task_models?: TaskModelLine[]
  tested?: string
}

interface PingEstimate {
  model: string
  message: string
  estimated_usd: number
}

interface PingResult {
  ok: boolean
  message: string
  detail?: string | null
  billing?: GeminiBillingHealth | null
}

const NEUTRAL_BOX = 'p-3 rounded-lg text-xs border shadow-xs'
const OK_BOX = `${NEUTRAL_BOX} bg-success-soft border-success/40 text-on-success-soft font-medium`
const ERR_BOX = `${NEUTRAL_BOX} bg-danger-soft border-danger/40 text-on-danger-soft font-medium`
const WARN_BOX = `${NEUTRAL_BOX} bg-warning-soft border-warning/40 text-on-warning-soft`
const BUTTON =
  'px-3 py-1.5 border border-border rounded-md text-xs font-medium text-text bg-surface hover:bg-surface-raised disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring'

/**
 * Settings > Gemini. The status line always shows what the SERVER has stored (re-read after every action and on
 * load), and messages stay on screen until the next action: a banner is never the only evidence.
 */
export function GeminiTab({ modelsData, onChanged }: { modelsData: any; onChanged?: () => void }) {
  const [status, setStatus] = useState<KeyStatus>({ present: false, last4: '' })
  const [statusError, setStatusError] = useState<string | null>(null)
  const [newKey, setNewKey] = useState('')
  const [showKey, setShowKey] = useState(false)
  const [busy, setBusy] = useState(false)
  const [banner, setBanner] = useState<{ text: string; ok: boolean } | null>(null)
  const [test, setTest] = useState<KeyTestResult | null>(null)
  const [estimate, setEstimate] = useState<PingEstimate | null>(null)
  const [ping, setPing] = useState<PingResult | null>(null)
  const [billing, setBilling] = useState<GeminiBillingHealth | null>(null)
  const [recheckMsg, setRecheckMsg] = useState<{ ok: boolean; message: string; detail?: string | null } | null>(null)
  const [confirmEnv, setConfirmEnv] = useState(false)

  const loadStatus = useCallback(async () => {
    try {
      const res = await requestJson<{ gemini_key: KeyStatus; gemini_billing?: GeminiBillingHealth | null }>('/api/settings/secrets-status')
      setStatus(res.gemini_key ?? { present: false, last4: '' })
      if (res.gemini_billing) setBilling(res.gemini_billing)
      setStatusError(null)
    } catch (err: any) {
      setStatusError(err?.message || 'Could not read the stored key status.')
    }
  }, [])

  useEffect(() => {
    void loadStatus()
  }, [loadStatus])

  const save = async () => {
    if (!newKey.trim()) return
    setBusy(true)
    setTest(null)
    setPing(null)
    try {
      await requestJson<KeyStatus>('/api/settings/gemini-key', { method: 'POST', body: JSON.stringify({ key: newKey }) })
      setNewKey('')
      await loadStatus() // what is stored now, read back from the server
      setBanner({ text: 'Key saved. The status line above shows what is stored on disk.', ok: true })
      onChanged?.()
    } catch (err: any) {
      setBanner({ text: err?.message || 'The key could not be saved.', ok: false })
    } finally {
      setBusy(false)
    }
  }

  const runTest = async () => {
    setBusy(true)
    setTest(null)
    try {
      const res = await requestJson<KeyTestResult>('/api/settings/test-gemini-key', {
        method: 'POST',
        body: JSON.stringify({ key: newKey }),
      })
      setTest(res)
    } catch (err: any) {
      setTest({ success: false, error: err?.message || 'The test could not run.' })
    } finally {
      setBusy(false)
    }
  }

  const loadEstimate = async () => {
    setPing(null)
    try {
      setEstimate(await requestJson<PingEstimate>('/api/settings/gemini-ping/estimate'))
    } catch (err: any) {
      setPing({ ok: false, message: err?.message || 'Could not compute the estimate.' })
    }
  }

  const sendPing = async () => {
    setBusy(true)
    try {
      const res = await requestJson<PingResult>('/api/settings/gemini-ping', { method: 'POST', body: '{}' })
      setPing(res)
      if (res.billing) setBilling(res.billing)
      setEstimate(null)
      onChanged?.()
    } catch (err: any) {
      setPing({ ok: false, message: err?.message || 'The test request failed.' })
    } finally {
      setBusy(false)
    }
  }

  const recheckBilling = async () => {
    setBusy(true)
    setRecheckMsg(null)
    try {
      const res = await requestJson<PingResult>('/api/settings/gemini-billing/recheck', { method: 'POST', body: '{}' })
      if (res.billing) setBilling(res.billing)
      setRecheckMsg({ ok: res.ok, message: res.message, detail: res.detail })
      onChanged?.()
    } catch (err: any) {
      setRecheckMsg({ ok: false, message: err?.message || 'Billing re-check failed.' })
    } finally {
      setBusy(false)
    }
  }

  const removeFromEnv = async () => {
    setBusy(true)
    try {
      const res = await requestJson<{ removed: boolean; backup: string | null }>('/api/settings/gemini-key/remove-from-env', {
        method: 'POST',
        body: JSON.stringify({ confirm: true }),
      })
      setConfirmEnv(false)
      await loadStatus()
      setBanner({
        text: res.removed ? `The old key was removed from .env. A copy of the old file is in ${res.backup}.` : 'There was no key line in .env.',
        ok: true,
      })
    } catch (err: any) {
      setBanner({ text: err?.message || 'Could not change .env.', ok: false })
    } finally {
      setBusy(false)
    }
  }

  const shadowed = status.shadowed_keys ?? []
  const envShadow = shadowed.find((item) => item.source === '.env')

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-bold text-text">Gemini API Key &amp; Models</h2>
        <p className="text-xs text-text-muted mt-1">
          The key you save here is stored under{' '}
          <code className="font-mono text-text bg-surface-raised px-1 py-0.5 rounded border border-border-subtle">.secrets/gemini_api_key</code>{' '}
          (owner-only) and wins over <code className="font-mono">.env</code> and environment variables, for the website, the command line and
          scheduled tasks alike.
        </p>
      </div>

      <div className="p-4 bg-surface-raised/40 rounded-xl border border-border flex flex-wrap justify-between items-center gap-3 text-xs" data-testid="key-status">
        <div>
          <span className="font-semibold text-text">Current Key: </span>
          {statusError ? (
            <span className="text-on-danger-soft bg-danger-soft rounded px-1 font-bold ml-1">Unknown ({statusError})</span>
          ) : status.present ? (
            <span className="font-mono text-success font-bold ml-1">Present (ending in {status.last4})</span>
          ) : (
            <span className="text-warning font-bold ml-1">Not configured</span>
          )}
          {status.present && status.source ? <span className="ml-2 text-text-muted">from {status.source}</span> : null}
          {status.present && status.mtime ? <span className="ml-2 text-text-muted">saved {status.mtime.slice(0, 16).replace('T', ' ')} UTC</span> : null}
        </div>
        <button type="button" onClick={runTest} disabled={busy} className={BUTTON}>
          Test Stored Key
        </button>
      </div>

      <div
        className={
          billing && billing.status === 'billing'
            ? ERR_BOX
            : billing && billing.status === 'quota'
              ? WARN_BOX
              : `${NEUTRAL_BOX} bg-surface-raised/40 border-border text-text`
        }
        data-testid="gemini-billing-status"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <span className="font-semibold">Billing Status: </span>
            <span className="font-mono font-bold">{billing?.label ?? 'OK'}</span>
          </div>
          <button
            type="button"
            onClick={() => void recheckBilling()}
            disabled={busy || !status.present}
            className={BUTTON}
          >
            Re-check Gemini billing now
          </button>
        </div>
        {billing && billing.status !== 'ok' ? (
          <>
            <p className="mt-1">{billing.message}</p>
            {billing.detail ? (
              <p className="mt-1 font-mono opacity-90 break-words">Google message: {billing.detail}</p>
            ) : null}
          </>
        ) : null}
        {recheckMsg ? (
          <p className="mt-1.5 font-medium">
            {recheckMsg.ok ? '✓' : '✕'} {recheckMsg.message}
            {recheckMsg.detail ? ` (${recheckMsg.detail})` : ''}
          </p>
        ) : null}
      </div>

      {shadowed.length > 0 ? (
        <div role="status" className={WARN_BOX} data-testid="shadow-warning">
          <p className="font-semibold">Another, different key exists in a lower-priority place.</p>
          <ul className="mt-1 list-disc pl-5">
            {shadowed.map((item) => (
              <li key={item.source}>
                {item.source}: key ending in {item.last4}
              </li>
            ))}
          </ul>
          <p className="mt-1">
            It is ignored: the key saved in Settings wins everywhere. Remove the old one so nobody mistakes it for the active key.
          </p>
          {envShadow ? (
            confirmEnv ? (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <span>Remove the GEMINI_API_KEY line from .env? A copy is saved first as .env.bak.</span>
                <button type="button" onClick={removeFromEnv} disabled={busy} className="px-3 py-1 rounded-md bg-danger text-on-danger text-xs font-semibold cursor-pointer">
                  Yes, remove it
                </button>
                <button type="button" onClick={() => setConfirmEnv(false)} className={BUTTON}>
                  Cancel
                </button>
              </div>
            ) : (
              <button type="button" onClick={() => setConfirmEnv(true)} className={`${BUTTON} mt-2`}>
                Remove the old key from .env
              </button>
            )
          ) : null}
        </div>
      ) : null}

      <div className="space-y-3">
        <label htmlFor="gemini-key-input" className="text-xs font-semibold uppercase text-text-muted">
          Update API Key
        </label>
        <div className="flex gap-2">
          <input
            id="gemini-key-input"
            type={showKey ? 'text' : 'password'}
            value={newKey}
            onChange={(e) => setNewKey(e.target.value)}
            placeholder="Enter new AIzaSy... key"
            autoComplete="off"
            className="flex-1 p-2 rounded-md border border-border text-xs font-mono bg-surface text-text placeholder:text-text-muted focus-visible:ring-2 focus-visible:ring-focus-ring"
          />
          <button type="button" onClick={() => setShowKey(!showKey)} className={BUTTON}>
            {showKey ? 'Hide' : 'Show'}
          </button>
          <button
            type="button"
            onClick={save}
            disabled={busy || !newKey.trim()}
            className="px-4 py-1.5 bg-accent text-on-accent rounded-md text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer shadow-xs transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
          >
            Save Key
          </button>
        </div>
        {banner ? (
          <div role="status" className={banner.ok ? OK_BOX : ERR_BOX}>
            {banner.text}
          </div>
        ) : null}
      </div>

      {test ? (
        <div className="space-y-2" data-testid="key-test">
          <div className={test.success ? OK_BOX : ERR_BOX}>
            {test.success ? `✓ ${test.message ?? 'The key is accepted.'}` : `✕ ${test.error ?? test.message ?? 'The key test failed.'}`}
            {test.tested ? <span className="ml-2 opacity-80">(tested the {test.tested})</span> : null}
          </div>
          {(test.task_models ?? []).length > 0 ? (
            <ul className="space-y-1 text-xs">
              {(test.task_models ?? []).map((line) => (
                <li key={line.task} className={line.ok ? OK_BOX : WARN_BOX}>
                  <span className="font-semibold capitalize">{line.task}</span>: {line.ok ? '✓' : '⚠'} {line.message}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <div className="border-t border-border pt-4 space-y-2">
        <h3 className="text-xs font-bold uppercase text-text-muted">Optional: send one tiny test request</h3>
        <p className="text-xs text-text-muted">The key test above is free (it only lists models). This sends one real request.</p>
        {estimate ? (
          <div className={`${NEUTRAL_BOX} bg-info-soft border-info/40 text-on-info-soft`} data-testid="ping-estimate">
            <p>{estimate.message}</p>
            <div className="mt-2 flex gap-2">
              <button type="button" onClick={sendPing} disabled={busy} className="px-3 py-1 rounded-md bg-accent text-on-accent text-xs font-semibold cursor-pointer">
                Send it (1 call)
              </button>
              <button type="button" onClick={() => setEstimate(null)} className={BUTTON}>
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <button type="button" onClick={loadEstimate} disabled={busy || !status.present} className={BUTTON}>
            Send one tiny test request…
          </button>
        )}
        {ping ? <div className={ping.ok ? OK_BOX : ERR_BOX}>{ping.ok ? '✓' : '✕'} {ping.message}</div> : null}
      </div>

      {modelsData ? (
        <div className="border-t border-border pt-4">
          <h3 className="text-xs font-bold uppercase text-text-muted mb-2">Active Task Models</h3>
          {modelsData.list_error ? <p className="text-xs text-text-muted mb-2">Model list unavailable: {modelsData.list_error}</p> : null}
          <div className="grid grid-cols-2 gap-2 text-xs">
            {Object.entries(modelsData.current || {}).map(([task, model]: any) => (
              <div key={task} className="p-2.5 border border-border rounded-lg bg-surface-raised/30 flex justify-between">
                <span className="capitalize font-semibold text-text">{task}:</span>
                <span className="font-mono text-text-muted">{String(model)}</span>
              </div>
            ))}
          </div>
          {Object.keys(modelsData.warnings || {}).length > 0 ? (
            <ul className="mt-2 space-y-1">
              {Object.entries(modelsData.warnings).map(([task, text]: any) => (
                <li key={task} className={WARN_BOX}>
                  ⚠ {String(text)}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

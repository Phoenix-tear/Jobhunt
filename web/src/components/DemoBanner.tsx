import { useState } from 'react'
import { requestJson } from '../api/client'
import { Button } from './ui'

export interface DemoBannerProps {
  onExit?: () => void
}

export function DemoBanner({ onExit }: DemoBannerProps) {
  const [loading, setLoading] = useState(false)

  const handleExit = async () => {
    setLoading(true)
    try {
      await requestJson('/api/setup/demo/exit', { method: 'POST' })
      if (onExit) {
        onExit()
      } else {
        window.location.href = '/'
      }
    } catch (err) {
      console.error('Failed to exit demo mode:', err)
      setLoading(false)
    }
  }

  return (
    <div
      role="banner"
      aria-label="Demo mode active"
      className="bg-warning-soft text-on-warning-soft border-b border-warning/40 px-4 py-2 text-sm font-medium flex flex-wrap items-center justify-between gap-3 shadow-xs sticky top-0 z-40"
    >
      <div className="flex items-center gap-2">
        <span
          className="inline-flex items-center justify-center size-5 rounded-full bg-warning text-on-warning font-bold text-xs"
          aria-hidden="true"
        >
          !
        </span>
        <span className="text-xs sm:text-sm">
          <strong>Demo Mode Active (Alex Chen Persona)</strong> &mdash; You are exploring an isolated sandbox with mock data. Real data is untouched and no live Gemini API calls are made ($0).
        </span>
      </div>
      <Button
        variant="secondary"
        size="xs"
        onClick={handleExit}
        disabled={loading}
        className="ml-auto shrink-0"
      >
        {loading ? 'Exiting…' : 'Exit Demo Mode'}
      </Button>
    </div>
  )
}

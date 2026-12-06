import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { useBoard, useHealth, useResumes, useSetupState } from '../api/hooks'
import { DemoBanner } from './DemoBanner'

function useTheme(): [boolean, () => void] {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
    try {
      localStorage.setItem('jobhunt-theme', dark ? 'dark' : 'light')
    } catch {
      // private mode / storage disabled: the theme just will not persist
    }
  }, [dark])
  return [dark, () => setDark((value) => !value)]
}

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-1.5 text-sm font-medium transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring ${
    isActive
      ? 'bg-accent text-on-accent font-semibold shadow-xs'
      : 'text-text-muted hover:bg-surface-raised hover:text-text'
  }`

export function AppShell() {
  const [dark, toggleTheme] = useTheme()
  const board = useBoard()
  const health = useHealth()
  const resumes = useResumes()
  const setup = useSetupState()
  const isDemo = Boolean(setup.data?.demo_mode)
  const warningCount = health.data?.warnings.length ?? 0

  return (
    <div className="flex min-h-dvh flex-col bg-background text-text">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2 focus:text-text focus:ring-2 focus:ring-focus-ring"
      >
        Skip to content
      </a>
      {isDemo && <DemoBanner />}
      <header className="sticky top-0 z-30 border-b border-border bg-surface/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-2.5">
          <NavLink to="/today" className="flex items-center gap-2 font-semibold tracking-tight text-text">
            <span aria-hidden="true" className="grid size-7 place-items-center rounded-lg bg-accent text-sm font-bold text-on-accent shadow-xs">
              j
            </span>
            jobhunt
          </NavLink>
          <nav aria-label="Main" className="order-last flex w-full flex-wrap items-center gap-1 sm:order-none sm:w-auto">
            <NavLink to="/today" className={linkClass}>
              Today
            </NavLink>
            <NavLink to="/jobs" className={linkClass}>
              Jobs
            </NavLink>
            <NavLink to="/resumes" className={linkClass}>
              Resumes
              {resumes.data && (resumes.data.counts.visible ?? 0) > 0 ? (
                <span
                  className="ml-1.5 rounded-full bg-accent-soft px-1.5 py-0.2 text-xs font-semibold text-on-accent-soft border border-accent/40"
                  aria-label={`${resumes.data.counts.visible} resumes`}
                  title={`${resumes.data.counts.visible} active tailored resumes`}
                >
                  {resumes.data.counts.visible}
                </span>
              ) : null}
            </NavLink>
            <NavLink to="/projects" className={linkClass}>
              Projects
            </NavLink>
            <NavLink to="/tracker" className={linkClass}>
              Tracker
              {board.data && board.data.total > 0 ? (
                <span
                  className="ml-1.5 rounded-full bg-accent-soft px-1.5 py-0.2 text-xs font-semibold text-on-accent-soft border border-accent/40"
                  aria-label={`${board.data.total} tracked jobs`}
                  title={`${board.data.total} jobs in tracker board`}
                >
                  {board.data.total}
                </span>
              ) : null}
            </NavLink>
            <NavLink to="/health" className={linkClass}>
              Health
              {warningCount > 0 ? (
                <span
                  className="ml-1.5 rounded-full bg-warning-soft px-1.5 py-0.2 text-xs font-semibold text-on-warning-soft border border-warning/40"
                  aria-label={`${warningCount} warnings`}
                  title={`${warningCount} system warnings require attention`}
                >
                  {warningCount}
                </span>
              ) : null}
            </NavLink>
            <NavLink to="/settings" className={linkClass}>
              Settings
            </NavLink>
          </nav>
          <button
            type="button"
            onClick={toggleTheme}
            className="ml-auto rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-text hover:bg-surface-raised cursor-pointer transition-colors focus-visible:ring-2 focus-visible:ring-focus-ring"
            aria-pressed={dark}
            aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
          >
            {dark ? 'Light mode' : 'Dark mode'}
          </button>
        </div>
      </header>
      <main id="main" className="mx-auto w-full min-w-0 max-w-[1500px] flex-1 px-4 py-5">
        <Outlet />
      </main>
    </div>
  )
}

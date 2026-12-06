import { Link } from 'react-router-dom'
import { useBoard } from '../api/hooks'
import { AddJobForm } from '../components/AddJobForm'
import { KanbanBoard } from '../components/KanbanBoard'
import { EmptyState, ErrorState, Spinner } from '../components/ui'

export function TrackerPage() {
  const board = useBoard()

  return (
    <div className="space-y-4 text-text">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-text">Tracker</h1>
          <p className="text-xs text-text-muted mt-0.5">
            Track application progress across recruitment stages from saved through offers.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <p className="text-xs text-text-muted hidden sm:block">
            Drag a card (or use <em>Move to</em>) to change stage.
          </p>
          <a className="text-xs font-semibold text-accent underline hover:opacity-85" href="/api/applications/export.csv" download>
            Export CSV
          </a>
        </div>
      </div>

      <AddJobForm />

      {board.isPending ? <Spinner label="Loading your board" /> : null}
      {board.isError ? <ErrorState message={board.error.message} onRetry={() => void board.refetch()} /> : null}
      {board.data && board.data.total === 0 ? (
        <EmptyState title="Nothing tracked yet">
          Save a job from the <Link to="/jobs" className="text-accent font-semibold underline">Jobs</Link> page, or add one by URL above.
        </EmptyState>
      ) : null}
      {board.data ? <KanbanBoard board={board.data} /> : null}
    </div>
  )
}

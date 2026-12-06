import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Button, Chip, EmptyState, ErrorState, HelpDialog, StageBadge } from '../components/ui'

describe('UI Accessibility & Semantic Consistency', () => {
  describe('Chip Component', () => {
    it('renders as non-interactive span without onClick', () => {
      render(<Chip>Passive Tag</Chip>)
      const el = screen.getByText('Passive Tag')
      expect(el.tagName).toBe('SPAN')
      expect(screen.queryByText('✓')).toBeNull()
    })

    it('renders with button role and aria-pressed=false when interactive and unselected', () => {
      const handleClick = vi.fn()
      render(<Chip onClick={handleClick}>Role Family</Chip>)
      const btn = screen.getByRole('button', { name: 'Role Family' })
      expect(btn).toHaveAttribute('aria-pressed', 'false')
      expect(screen.queryByText('✓')).toBeNull()
    })

    it('renders with checkmark and aria-pressed=true when selected', () => {
      const handleClick = vi.fn()
      render(
        <Chip selected onClick={handleClick}>
          Full Stack Software Engineering
        </Chip>
      )
      const btn = screen.getByRole('button')
      expect(btn).toHaveAttribute('aria-pressed', 'true')
      expect(screen.getByText('✓')).toBeInTheDocument()
      expect(screen.getByText('Full Stack Software Engineering')).toBeInTheDocument()
    })
  })

  describe('EmptyState Component', () => {
    it('renders semantic title, guidance, and actionable button', async () => {
      const user = userEvent.setup()
      const onAction = vi.fn()
      render(
        <EmptyState
          title="No jobs found matching your filters"
          action={{ label: 'Reset filters', onClick: onAction }}
        >
          Try clearing one or more filters to broaden your search.
        </EmptyState>
      )

      expect(screen.getByText('No jobs found matching your filters')).toBeInTheDocument()
      expect(screen.getByText(/Try clearing one or more filters/)).toBeInTheDocument()

      const btn = screen.getByRole('button', { name: 'Reset filters' })
      expect(btn).toBeInTheDocument()
      await user.click(btn)
      expect(onAction).toHaveBeenCalledTimes(1)
    })
  })

  describe('ErrorState Component', () => {
    it('renders with role="alert" and optional retry action', async () => {
      const user = userEvent.setup()
      const onRetry = vi.fn()
      render(<ErrorState message="Network timeout while connecting to server" onRetry={onRetry} />)

      const alert = screen.getByRole('alert')
      expect(alert).toBeInTheDocument()
      expect(screen.getByText('Something went wrong')).toBeInTheDocument()
      expect(screen.getByText('Network timeout while connecting to server')).toBeInTheDocument()

      const retryBtn = screen.getByRole('button', { name: 'Try again' })
      await user.click(retryBtn)
      expect(onRetry).toHaveBeenCalledTimes(1)
    })
  })

  describe('HelpDialog Component', () => {
    it('renders modal dialog with shortcuts list and accessible close button', async () => {
      const user = userEvent.setup()
      const onClose = vi.fn()
      const shortcuts = [
        { key: 'j', description: 'Next item' },
        { key: 'k', description: 'Previous item' },
        { key: '?', description: 'Show keyboard shortcuts' },
      ]

      render(
        <HelpDialog
          open={true}
          onClose={onClose}
          title="Keyboard Shortcuts"
          shortcuts={shortcuts}
        />
      )

      const dialog = screen.getByRole('dialog')
      expect(dialog).toBeInTheDocument()
      expect(screen.getByText('Keyboard Shortcuts')).toBeInTheDocument()
      expect(screen.getByText('Next item')).toBeInTheDocument()
      expect(screen.getByText('Previous item')).toBeInTheDocument()

      const closeBtn = screen.getByRole('button', { name: /close/i })
      await user.click(closeBtn)
      expect(onClose).toHaveBeenCalledTimes(1)
    })
  })

  describe('Button Component', () => {
    it('supports primary, secondary, danger variants and loading indicator', () => {
      const { rerender } = render(<Button variant="primary">Submit</Button>)
      expect(screen.getByRole('button', { name: 'Submit' })).toBeInTheDocument()

      rerender(<Button variant="secondary">Cancel</Button>)
      expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()

      rerender(<Button variant="danger">Delete</Button>)
      expect(screen.getByRole('button', { name: 'Delete' })).toBeInTheDocument()

      rerender(<Button loading>Processing</Button>)
      const loadingBtn = screen.getByRole('button')
      expect(loadingBtn).toBeDisabled()
      expect(screen.getByText('Processing')).toBeInTheDocument()
    })
  })

  describe('StageBadge Component', () => {
    it('renders all pipeline stages correctly with readable labels', () => {
      const { rerender } = render(<StageBadge stage="applied" />)
      expect(screen.getByText('Applied')).toBeInTheDocument()

      rerender(<StageBadge stage="oa_interview" />)
      expect(screen.getByText('OA / Interview')).toBeInTheDocument()

      rerender(<StageBadge stage="offer" />)
      expect(screen.getByText('Offer')).toBeInTheDocument()

      rerender(<StageBadge stage="rejected" />)
      expect(screen.getByText('Rejected')).toBeInTheDocument()
    })
  })
})

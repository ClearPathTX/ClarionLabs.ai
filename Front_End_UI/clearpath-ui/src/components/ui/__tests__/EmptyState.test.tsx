import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { EmptyState } from '../EmptyState'

describe('EmptyState', () => {
  it('renders default custom type', () => {
    render(<EmptyState />)
    expect(screen.getByText('Nothing here')).toBeInTheDocument()
  })

  it('renders correct default text for no-leads type', () => {
    render(<EmptyState type="no-leads" />)
    expect(screen.getByText('No leads found')).toBeInTheDocument()
  })

  it('renders correct default text for no-search-results', () => {
    render(<EmptyState type="no-search-results" />)
    expect(screen.getByText('No results found')).toBeInTheDocument()
  })

  it('renders custom title and description overrides', () => {
    render(
      <EmptyState
        title="Custom Title"
        description="Custom description text"
      />
    )
    expect(screen.getByText('Custom Title')).toBeInTheDocument()
    expect(screen.getByText('Custom description text')).toBeInTheDocument()
  })

  it('renders action button when provided', async () => {
    const user = userEvent.setup()
    const onClick = vi.fn()

    render(
      <EmptyState
        action={{ label: 'Start Search', onClick }}
      />
    )

    const button = screen.getByRole('button', { name: /start search/i })
    expect(button).toBeInTheDocument()

    await user.click(button)
    expect(onClick).toHaveBeenCalled()
  })

  it('renders secondary action when provided', () => {
    render(
      <EmptyState
        action={{ label: 'Primary', onClick: vi.fn() }}
        secondaryAction={{ label: 'Secondary', onClick: vi.fn() }}
      />
    )

    expect(screen.getByRole('button', { name: 'Primary' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Secondary' })).toBeInTheDocument()
  })

  it('does not render buttons when no actions provided', () => {
    render(<EmptyState />)
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})

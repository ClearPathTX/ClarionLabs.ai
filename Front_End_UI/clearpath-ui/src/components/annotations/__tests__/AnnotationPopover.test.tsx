/**
 * Phase 8 Track B1 — AnnotationPopover tests.
 *
 * Cover the author-only edit/delete gating, outside-click close,
 * and date-range vs single-point label formatting.
 */
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AnnotationPopover } from '../AnnotationPopover'
import type { ChartAnnotation } from '../../../services/chartAnnotationsApi'

function makeAnn(partial: Partial<ChartAnnotation> = {}): ChartAnnotation {
  return {
    id: 1,
    author_user_id: 7,
    author_name: 'Test User',
    label: 'Budget paused',
    description: 'Awaiting CFO sign-off',
    starts_at: '2026-05-15T00:00:00Z',
    ends_at: null,
    platform: 'meta',
    entity_type: null,
    entity_id: null,
    category: 'pause',
    created_at: '2026-05-15T00:00:00Z',
    updated_at: '2026-05-15T00:00:00Z',
    ...partial,
  }
}

describe('AnnotationPopover', () => {
  it('renders label, category, description, and author', () => {
    const ann = makeAnn()
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={7}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    expect(screen.getByText('Budget paused')).toBeInTheDocument()
    expect(screen.getByText('Pause')).toBeInTheDocument()
    expect(screen.getByText('Awaiting CFO sign-off')).toBeInTheDocument()
    expect(screen.getByText(/Added by user #7/)).toBeInTheDocument()
  })

  it('shows Edit + Delete buttons when current user is author', () => {
    const ann = makeAnn({ author_user_id: 7 })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={7}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    expect(screen.getByTestId('annotation-edit-btn')).toBeInTheDocument()
    expect(screen.getByTestId('annotation-delete-btn')).toBeInTheDocument()
  })

  it('hides Edit + Delete buttons when current user is NOT author', () => {
    const ann = makeAnn({ author_user_id: 7 })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={42}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    expect(screen.queryByTestId('annotation-edit-btn')).not.toBeInTheDocument()
    expect(screen.queryByTestId('annotation-delete-btn')).not.toBeInTheDocument()
  })

  it('hides Edit + Delete when currentUserId is null (read-only)', () => {
    const ann = makeAnn({ author_user_id: 7 })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={null}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    expect(screen.queryByTestId('annotation-edit-btn')).not.toBeInTheDocument()
  })

  it('formats a single-point annotation as one date', () => {
    const ann = makeAnn({ starts_at: '2026-05-15T00:00:00Z', ends_at: null })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={null}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    const popover = screen.getByTestId('annotation-popover')
    // Whichever locale's short month/day formatting applies, it must
    // contain the year and exactly NO arrow separator.
    expect(popover.textContent).toMatch(/2026/)
    expect(popover.textContent).not.toContain('→')
  })

  it('formats a range annotation with start → end', () => {
    const ann = makeAnn({
      starts_at: '2026-05-15T00:00:00Z',
      ends_at: '2026-05-20T00:00:00Z',
    })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={null}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    expect(screen.getByTestId('annotation-popover').textContent).toContain('→')
  })

  it('fires onClose when the X button is clicked', async () => {
    const onClose = vi.fn()
    const user = userEvent.setup()
    render(
      <AnnotationPopover
        annotation={makeAnn()}
        currentUserId={null}
        onClose={onClose}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )
    await user.click(screen.getByLabelText('Close annotation popover'))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('fires onClose on outside click', () => {
    const onClose = vi.fn()
    render(
      <div data-testid="outside">
        <AnnotationPopover
          annotation={makeAnn()}
          currentUserId={null}
          onClose={onClose}
          onEdit={vi.fn()}
          onDelete={vi.fn()}
        />
      </div>,
    )
    fireEvent.mouseDown(screen.getByTestId('outside'))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('passes the annotation to onEdit when Edit clicked', async () => {
    const onEdit = vi.fn()
    const user = userEvent.setup()
    const ann = makeAnn({ author_user_id: 7 })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={7}
        onClose={vi.fn()}
        onEdit={onEdit}
        onDelete={vi.fn()}
      />,
    )
    await user.click(screen.getByTestId('annotation-edit-btn'))
    expect(onEdit).toHaveBeenCalledWith(ann)
  })

  it('passes the annotation to onDelete when Delete clicked', async () => {
    const onDelete = vi.fn()
    const user = userEvent.setup()
    const ann = makeAnn({ author_user_id: 7 })
    render(
      <AnnotationPopover
        annotation={ann}
        currentUserId={7}
        onClose={vi.fn()}
        onEdit={vi.fn()}
        onDelete={onDelete}
      />,
    )
    await user.click(screen.getByTestId('annotation-delete-btn'))
    expect(onDelete).toHaveBeenCalledWith(ann)
  })
})

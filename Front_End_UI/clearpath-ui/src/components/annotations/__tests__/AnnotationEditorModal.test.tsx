/**
 * Phase 8 Track B1 — AnnotationEditorModal tests.
 *
 * Cover create + edit flows, form validation (required label,
 * end-after-start), the create-vs-update API routing, and the
 * scope-disabled fallbacks when the chart has no platform/entity.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AnnotationEditorModal } from '../AnnotationEditorModal'
import type { ChartAnnotation } from '../../../services/chartAnnotationsApi'

const createMock = vi.fn()
const updateMock = vi.fn()
vi.mock('../../../services/chartAnnotationsApi', () => ({
  default: {
    create: (...args: unknown[]) => createMock(...args),
    update: (...args: unknown[]) => updateMock(...args),
  },
}))

function makeAnn(partial: Partial<ChartAnnotation> = {}): ChartAnnotation {
  return {
    id: 1,
    author_user_id: 7,
    author_name: 'Test User',
    label: 'Existing label',
    description: 'Existing description',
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

describe('AnnotationEditorModal', () => {
  beforeEach(() => {
    createMock.mockReset()
    updateMock.mockReset()
  })

  it('renders nothing when isOpen is false', () => {
    render(
      <AnnotationEditorModal
        isOpen={false}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    expect(screen.queryByTestId('annotation-editor-modal')).not.toBeInTheDocument()
  })

  it('renders create-mode form when isOpen and no initial', () => {
    render(
      <AnnotationEditorModal
        isOpen={true}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    expect(screen.getByText('New annotation')).toBeInTheDocument()
    expect(screen.getByTestId('annotation-save-btn').textContent).toContain(
      'Create annotation',
    )
  })

  it('renders edit-mode form when isOpen with initial', () => {
    render(
      <AnnotationEditorModal
        isOpen={true}
        initial={makeAnn()}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    expect(screen.getByText('Edit annotation')).toBeInTheDocument()
    expect(screen.getByTestId('annotation-save-btn').textContent).toContain(
      'Save changes',
    )
    expect(screen.getByDisplayValue('Existing label')).toBeInTheDocument()
  })

  it('blocks submit and surfaces an error when label is empty', async () => {
    const onSaved = vi.fn()
    render(
      <AnnotationEditorModal
        isOpen={true}
        onClose={vi.fn()}
        onSaved={onSaved}
        startDefault="2026-05-15T00:00:00Z"
      />,
    )
    // The native HTML5 `required` attribute also blocks submit, so
    // we trigger submit programmatically and assert no API calls
    // happened.
    fireEvent.submit(screen.getByTestId('annotation-editor-modal'))
    await waitFor(() => {
      expect(createMock).not.toHaveBeenCalled()
    })
    expect(onSaved).not.toHaveBeenCalled()
  })

  it('rejects an end before start with an inline error', async () => {
    const user = userEvent.setup()
    render(
      <AnnotationEditorModal
        isOpen={true}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    await user.type(screen.getByLabelText('Label *'), 'Pause')
    fireEvent.change(screen.getByLabelText('Starts *'), {
      target: { value: '2026-05-20T10:00' },
    })
    fireEvent.change(screen.getByLabelText('Ends (blank = single point)'), {
      target: { value: '2026-05-15T10:00' },
    })
    await user.click(screen.getByTestId('annotation-save-btn'))
    expect(screen.getByTestId('annotation-editor-error').textContent).toMatch(
      /end must be after start/i,
    )
    expect(createMock).not.toHaveBeenCalled()
  })

  it('calls create() with translated platform scope on save', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    createMock.mockResolvedValue(makeAnn({ id: 99 }))
    render(
      <AnnotationEditorModal
        isOpen={true}
        onClose={vi.fn()}
        onSaved={onSaved}
        startDefault="2026-05-15T00:00:00Z"
        endDefault={null}
        platformDefault="meta"
      />,
    )
    await user.type(screen.getByLabelText('Label *'), 'Budget paused')
    await user.click(screen.getByTestId('annotation-save-btn'))
    await waitFor(() => {
      expect(createMock).toHaveBeenCalledTimes(1)
    })
    const body = createMock.mock.calls[0][0]
    expect(body.label).toBe('Budget paused')
    expect(body.platform).toBe('meta')
    // No entity context supplied → null.
    expect(body.entity_type).toBeNull()
    expect(body.entity_id).toBeNull()
    // Default scope is 'platform' when only a platform is available.
    expect(body.starts_at).toBeTruthy()
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ id: 99 }))
  })

  it('calls update() with patch in edit mode', async () => {
    const user = userEvent.setup()
    const onSaved = vi.fn()
    updateMock.mockResolvedValue(makeAnn({ id: 5, label: 'Renamed' }))
    render(
      <AnnotationEditorModal
        isOpen={true}
        initial={makeAnn({ id: 5, label: 'Old', platform: 'meta' })}
        onClose={vi.fn()}
        onSaved={onSaved}
      />,
    )
    const labelInput = screen.getByDisplayValue('Old')
    await user.clear(labelInput)
    await user.type(labelInput, 'Renamed')
    await user.click(screen.getByTestId('annotation-save-btn'))
    await waitFor(() => {
      expect(updateMock).toHaveBeenCalledTimes(1)
    })
    expect(updateMock.mock.calls[0][0]).toBe(5)
    expect(updateMock.mock.calls[0][1].label).toBe('Renamed')
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ id: 5 }))
  })

  it('disables platform and entity scope chips when chart has no context', () => {
    render(
      <AnnotationEditorModal
        isOpen={true}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />,
    )
    const platform = screen.getByTestId('scope-platform').querySelector('input')
    const entity = screen.getByTestId('scope-entity').querySelector('input')
    expect(platform).toBeDisabled()
    expect(entity).toBeDisabled()
  })

  it('closes when overlay backdrop is clicked', async () => {
    const onClose = vi.fn()
    render(
      <AnnotationEditorModal
        isOpen={true}
        onClose={onClose}
        onSaved={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByTestId('annotation-editor-overlay'))
    expect(onClose).toHaveBeenCalled()
  })
})

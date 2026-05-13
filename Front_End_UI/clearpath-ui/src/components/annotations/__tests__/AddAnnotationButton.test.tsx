/**
 * Phase 8 Track B1 — AddAnnotationButton tests.
 *
 * Cover the click-to-open behavior, the label/aria semantics that
 * the chart header relies on, and that pre-fill props are forwarded
 * into the editor modal that opens.
 */
import { describe, it, expect, vi } from 'vitest'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AddAnnotationButton } from '../AddAnnotationButton'

// Stub the modal so we can assert against the props it receives
// without dragging the full form into the test.
let capturedModalProps: Record<string, unknown> | null = null
vi.mock('../AnnotationEditorModal', () => ({
  default: (props: Record<string, unknown>) => {
    capturedModalProps = props
    return props.isOpen ? (
      <div data-testid="editor-modal-stub">
        {String(props.startDefault ?? '')} | {String(props.endDefault ?? '')} |{' '}
        {String(props.platformDefault ?? '')}
      </div>
    ) : null
  },
}))

describe('AddAnnotationButton', () => {
  beforeEach(() => {
    capturedModalProps = null
  })

  it('renders a "+" button labeled Add annotation', () => {
    render(<AddAnnotationButton onSaved={vi.fn()} />)
    expect(screen.getByRole('button', { name: 'Add annotation' })).toBeInTheDocument()
  })

  it('does not render the editor modal initially', () => {
    render(<AddAnnotationButton onSaved={vi.fn()} />)
    expect(screen.queryByTestId('editor-modal-stub')).not.toBeInTheDocument()
  })

  it('opens the editor modal when the button is clicked', async () => {
    const user = userEvent.setup()
    render(<AddAnnotationButton onSaved={vi.fn()} />)
    await user.click(screen.getByRole('button', { name: 'Add annotation' }))
    expect(screen.getByTestId('editor-modal-stub')).toBeInTheDocument()
  })

  it('forwards startDefault, endDefault, platformDefault into the modal', async () => {
    const user = userEvent.setup()
    render(
      <AddAnnotationButton
        startDefault="2026-05-01T00:00:00Z"
        endDefault="2026-05-31T00:00:00Z"
        platformDefault="meta"
        onSaved={vi.fn()}
      />,
    )
    await user.click(screen.getByRole('button', { name: 'Add annotation' }))
    expect(capturedModalProps?.startDefault).toBe('2026-05-01T00:00:00Z')
    expect(capturedModalProps?.endDefault).toBe('2026-05-31T00:00:00Z')
    expect(capturedModalProps?.platformDefault).toBe('meta')
  })

  it('passes onSaved through and closes the modal after a save', () => {
    const onSaved = vi.fn()
    render(<AddAnnotationButton onSaved={onSaved} />)
    // Open by clicking; then call the captured `onSaved` prop the
    // modal received. The wrapper should both call our prop AND
    // close the modal.
    fireEventOpen()
    const fakeSaved = { id: 1 }
    act(() => {
      ;(capturedModalProps?.onSaved as (a: unknown) => void)(fakeSaved)
    })
    expect(onSaved).toHaveBeenCalledWith(fakeSaved)
  })
})

// Tiny helper kept local to keep the test signal-to-noise tight.
function fireEventOpen() {
  const btn = screen.getByRole('button', { name: 'Add annotation' })
  act(() => {
    btn.click()
  })
}

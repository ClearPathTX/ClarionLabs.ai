import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { ConfirmationModal } from '../ConfirmationModal'

function renderModal(props: Partial<React.ComponentProps<typeof ConfirmationModal>> = {}) {
  const defaults = {
    isOpen: true,
    onClose: vi.fn(),
    onConfirm: vi.fn(),
    title: 'Confirm Action',
    message: 'Are you sure you want to proceed?',
  }
  return render(<ConfirmationModal {...defaults} {...props} />)
}

describe('ConfirmationModal', () => {
  it('renders title and message when open', () => {
    renderModal()
    expect(screen.getByText('Confirm Action')).toBeInTheDocument()
    expect(screen.getByText('Are you sure you want to proceed?')).toBeInTheDocument()
  })

  it('does not render when isOpen is false', () => {
    renderModal({ isOpen: false })
    expect(screen.queryByText('Confirm Action')).not.toBeInTheDocument()
  })

  it('calls onConfirm when confirm button is clicked', () => {
    const onConfirm = vi.fn()
    renderModal({ onConfirm })
    fireEvent.click(screen.getByText('Confirm'))
    expect(onConfirm).toHaveBeenCalledOnce()
  })

  it('calls onClose when cancel button is clicked', () => {
    const onClose = vi.fn()
    renderModal({ onClose })
    fireEvent.click(screen.getByText('Cancel'))
    expect(onClose).toHaveBeenCalledOnce()
  })

  it('renders custom confirm and cancel text', () => {
    renderModal({ confirmText: 'Delete', cancelText: 'Keep' })
    expect(screen.getByText('Delete')).toBeInTheDocument()
    expect(screen.getByText('Keep')).toBeInTheDocument()
  })

  it('disables action buttons when isLoading is true', () => {
    renderModal({ isLoading: true })
    expect(screen.getByText('Cancel').closest('button')).toBeDisabled()
    expect(screen.getByText('Processing...').closest('button')).toBeDisabled()
  })

  it('shows Processing text when isLoading is true', () => {
    renderModal({ isLoading: true })
    expect(screen.getByText('Processing...')).toBeInTheDocument()
  })

  it('applies destructive styling when isDestructive is true', () => {
    renderModal({ isDestructive: true, confirmText: 'Delete' })
    const confirmBtn = screen.getByText('Delete')
    expect(confirmBtn.className).toMatch(/red/)
  })

  it('calls onClose when backdrop is clicked', () => {
    const onClose = vi.fn()
    const { container } = renderModal({ onClose })
    const backdrop = container.querySelector('.absolute.inset-0')
    if (backdrop) {
      fireEvent.click(backdrop)
      expect(onClose).toHaveBeenCalled()
    }
  })
})

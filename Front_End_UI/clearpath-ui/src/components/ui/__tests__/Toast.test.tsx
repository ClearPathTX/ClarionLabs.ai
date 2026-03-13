import { describe, it, expect, vi } from 'vitest'
import { render, screen, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ToastProvider, useToast } from '../Toast'

// Helper component that triggers toasts via buttons
function ToastTrigger() {
  const toast = useToast()
  return (
    <div>
      <button onClick={() => toast.success('Success message')}>Success</button>
      <button onClick={() => toast.error('Error message')}>Error</button>
      <button onClick={() => toast.warning('Warning message')}>Warning</button>
      <button onClick={() => toast.info('Info message')}>Info</button>
    </div>
  )
}

describe('Toast', () => {
  it('shows a success toast', async () => {
    const user = userEvent.setup()
    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>
    )

    await user.click(screen.getByText('Success'))
    expect(screen.getByText('Success message')).toBeInTheDocument()
  })

  it('shows an error toast', async () => {
    const user = userEvent.setup()
    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>
    )

    await user.click(screen.getByText('Error'))
    expect(screen.getByText('Error message')).toBeInTheDocument()
  })

  it('shows warning and info toasts', async () => {
    const user = userEvent.setup()
    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>
    )

    await user.click(screen.getByText('Warning'))
    expect(screen.getByText('Warning message')).toBeInTheDocument()

    await user.click(screen.getByText('Info'))
    expect(screen.getByText('Info message')).toBeInTheDocument()
  })

  it('can show multiple toasts at once', async () => {
    const user = userEvent.setup()
    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>
    )

    await user.click(screen.getByText('Success'))
    await user.click(screen.getByText('Error'))

    expect(screen.getByText('Success message')).toBeInTheDocument()
    expect(screen.getByText('Error message')).toBeInTheDocument()
  })

  it('auto-dismisses after duration', async () => {
    vi.useFakeTimers()

    render(
      <ToastProvider>
        <ToastTrigger />
      </ToastProvider>
    )

    // Manually trigger the toast via the context
    const successBtn = screen.getByText('Success')
    await act(async () => {
      successBtn.click()
    })

    expect(screen.getByText('Success message')).toBeInTheDocument()

    // Advance past the 4000ms default timeout
    await act(async () => {
      vi.advanceTimersByTime(5000)
    })

    expect(screen.queryByText('Success message')).not.toBeInTheDocument()

    vi.useRealTimers()
  })

  it('throws when useToast is used outside provider', () => {
    function BadComponent() {
      useToast()
      return null
    }

    expect(() => render(<BadComponent />)).toThrow(
      'useToast must be used within a ToastProvider'
    )
  })
})

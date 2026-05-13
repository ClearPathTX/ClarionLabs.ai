import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { useEffect, type ReactNode } from 'react'
import { MiniCallBar } from '../MiniCallBar'
import { ActiveCallProvider, useActiveCall } from '../../../contexts/ActiveCallContext'
import { ToastProvider } from '../../ui/Toast'

const Wrap = ({
  initialPath = '/crm',
  children,
}: { initialPath?: string; children: ReactNode }) => (
  <ToastProvider>
    <MemoryRouter initialEntries={[initialPath]}>
      <ActiveCallProvider>
        {children}
        <Routes>
          <Route path="*" element={<div>page</div>} />
        </Routes>
      </ActiveCallProvider>
    </MemoryRouter>
  </ToastProvider>
)

/** Helper that flips the call state on for tests. */
const StartCall = ({ data = { lead_id: 1, call_sid: 'CA1', lead_name: 'Jane Doe', lead_phone: '+15551234567' } }: { data?: Parameters<ReturnType<typeof useActiveCall>['setClaimModalData']>[0] }) => {
  const ctx = useActiveCall()
  useEffect(() => {
    ctx.setIsCallActive(true)
    ctx.setClaimModalData(data)
  }, [])
  return null
}

describe('MiniCallBar', () => {
  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
  })

  it('does not render when there is no live call', () => {
    render(
      <Wrap>
        <MiniCallBar />
      </Wrap>,
    )
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('renders the caller name and phone when a call is live', async () => {
    render(
      <Wrap>
        <StartCall />
        <MiniCallBar />
      </Wrap>,
    )
    expect(await screen.findByText('Jane Doe')).toBeInTheDocument()
    expect(screen.getByText('+15551234567')).toBeInTheDocument()
  })

  it('hides on /auto-dialer when the modal is open (page has its own UI)', async () => {
    render(
      <Wrap initialPath="/auto-dialer">
        <StartCall />
        <MiniCallBar />
      </Wrap>,
    )
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('shows on /auto-dialer ONLY when the rep minimized the modal (so they have a re-open handle)', async () => {
    const Minimize = () => {
      const ctx = useActiveCall()
      useEffect(() => { ctx.setClaimModalMinimized(true) }, [])
      return null
    }
    render(
      <Wrap initialPath="/auto-dialer">
        <StartCall />
        <Minimize />
        <MiniCallBar />
      </Wrap>,
    )
    expect(await screen.findByRole('status')).toBeInTheDocument()
  })

  it('hides on auth pages', async () => {
    render(
      <Wrap initialPath="/login">
        <StartCall />
        <MiniCallBar />
      </Wrap>,
    )
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('shows a fallback name when claim modal data has not arrived yet (twilio audio only)', async () => {
    const TwilioOnlyCall = () => {
      const ctx = useActiveCall()
      useEffect(() => {
        ctx.setHasTwilioCall(true)
      }, [])
      return null
    }
    render(
      <Wrap>
        <TwilioOnlyCall />
        <MiniCallBar />
      </Wrap>,
    )
    expect(await screen.findByText('Active call')).toBeInTheDocument()
  })

  it('Expand button calls registered reopenClaimModal handler WITHOUT navigating', async () => {
    const user = userEvent.setup()
    let opened = 0
    let dialerMounted = false

    const RegisterHandlers = () => {
      const ctx = useActiveCall()
      useEffect(() => {
        return ctx.registerHandlers({ reopenClaimModal: () => { opened += 1 } })
      }, [ctx.registerHandlers])
      return null
    }

    render(
      <ToastProvider>
        <MemoryRouter initialEntries={['/crm']}>
          <ActiveCallProvider>
            <RegisterHandlers />
            <StartCall />
            <MiniCallBar />
            <Routes>
              <Route path="/crm" element={<div data-testid="crm-page">crm</div>} />
              <Route
                path="/auto-dialer"
                element={
                  <div
                    data-testid="dialer-page"
                    ref={() => { dialerMounted = true }}
                  >dialer</div>
                }
              />
            </Routes>
          </ActiveCallProvider>
        </MemoryRouter>
      </ToastProvider>,
    )

    await user.click(screen.getByRole('button', { name: /expand claim modal/i }))

    // Reopen handler fired exactly once.
    expect(opened).toBe(1)
    // We did NOT navigate to /auto-dialer — the rep stays on /crm so
    // they can disposition over their current page via the portaled modal.
    expect(dialerMounted).toBe(false)
    expect(screen.getByTestId('crm-page')).toBeInTheDocument()
  })

  it('Hangup button calls the registered hangup handler', async () => {
    const user = userEvent.setup()
    let hung = 0

    const RegisterHandlers = () => {
      const ctx = useActiveCall()
      useEffect(() => {
        return ctx.registerHandlers({ hangup: async () => { hung += 1 } })
      }, [ctx.registerHandlers])
      return null
    }

    render(
      <Wrap>
        <RegisterHandlers />
        <StartCall />
        <MiniCallBar />
      </Wrap>,
    )

    await user.click(screen.getByRole('button', { name: /hang up/i }))
    expect(hung).toBe(1)
  })

  it('drag handle button is rendered (drag mechanics tested via integration)', async () => {
    render(
      <Wrap>
        <StartCall />
        <MiniCallBar />
      </Wrap>,
    )
    // The grip is its own button so the rep can grab it without
    // triggering Expand/Hangup. Pointer-event-based drag is hard to
    // exercise meaningfully in jsdom (no layout, getBoundingClientRect
    // returns zeros), so this test just validates the affordance is
    // present and labelled. Real drag behavior is verified in browser.
    expect(await screen.findByRole('button', { name: /drag to reposition/i })).toBeInTheDocument()
  })

  it('persists position to localStorage when one was previously saved', async () => {
    localStorage.setItem(
      'clarion:mini_call_bar_pos',
      JSON.stringify({ left: 24, top: 100 }),
    )
    render(
      <Wrap>
        <StartCall />
        <MiniCallBar />
      </Wrap>,
    )
    const bar = await screen.findByRole('status')
    // Inline style should reflect the saved anchors.
    expect(bar.style.left).toBe('24px')
    expect(bar.style.top).toBe('100px')
    expect(bar.style.right).toBe('auto')
    expect(bar.style.bottom).toBe('auto')
  })
})

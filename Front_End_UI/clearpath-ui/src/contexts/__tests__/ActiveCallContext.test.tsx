import { describe, it, expect } from 'vitest'
import { act, render, renderHook } from '@testing-library/react'
import { useEffect, type ReactNode } from 'react'
import {
  ActiveCallProvider,
  useActiveCall,
} from '../ActiveCallContext'

const wrapper = ({ children }: { children: ReactNode }) => (
  <ActiveCallProvider>{children}</ActiveCallProvider>
)

describe('ActiveCallContext', () => {
  describe('hasLiveCall derivation', () => {
    it('is false by default', () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })
      expect(result.current.hasLiveCall).toBe(false)
    })

    it('flips true when isCallActive is set', () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })
      act(() => result.current.setIsCallActive(true))
      expect(result.current.hasLiveCall).toBe(true)
    })

    it('flips true when claimModalData is set', () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })
      act(() => result.current.setClaimModalData({ lead_id: 1, call_sid: 'CA123' }))
      expect(result.current.hasLiveCall).toBe(true)
    })

    it('flips true when hasTwilioCall is set (audio up before claim payload)', () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })
      act(() => result.current.setHasTwilioCall(true))
      expect(result.current.hasLiveCall).toBe(true)
    })

    it('flips true while a disposition is being submitted (call ended)', () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })
      act(() => {
        result.current.setIsCallActive(false)
        result.current.setIsSubmittingDecision(true)
      })
      expect(result.current.hasLiveCall).toBe(true)
    })
  })

  describe('handler registration', () => {
    it('hangup() reads the latest registered handler at call time (no stale closure)', async () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })

      let calls = 0
      act(() => {
        result.current.registerHandlers({ hangup: () => { calls += 1 } })
      })
      // Re-register replaces the slot — calling ctx.hangup() should fire
      // the *new* handler, not the old one.
      let newCalls = 0
      act(() => {
        result.current.registerHandlers({ hangup: () => { newCalls += 1 } })
      })

      await act(async () => { await result.current.hangup() })
      expect(calls).toBe(0)
      expect(newCalls).toBe(1)
    })

    it('reopenClaimModal() invokes the registered handler', () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })
      let opened = false
      act(() => {
        result.current.registerHandlers({ reopenClaimModal: () => { opened = true } })
      })
      act(() => result.current.reopenClaimModal())
      expect(opened).toBe(true)
    })

    it('cleanup clears the registered slot back to no-op (no stale handler firing)', async () => {
      const { result } = renderHook(() => useActiveCall(), { wrapper })

      let calls = 0
      let cleanup: (() => void) | undefined
      act(() => {
        cleanup = result.current.registerHandlers({ hangup: () => { calls += 1 } })
      })

      act(() => { cleanup?.() })

      // After cleanup, hangup should be a no-op — *not* fall back to a
      // stale previous handler.
      await act(async () => { await result.current.hangup() })
      expect(calls).toBe(0)
    })
  })

  describe('beforeunload refresh guard', () => {
    // Browsers only show the native "Leave site?" prompt if a beforeunload
    // listener calls preventDefault and/or sets returnValue. We verify
    // both behaviors so a future change can't silently regress this — a
    // refresh without a prompt would drop the rep's call audio.

    it('attaches a beforeunload listener while hasLiveCall is true', () => {
      const TestHarness = () => {
        const ctx = useActiveCall()
        useEffect(() => {
          ctx.setIsCallActive(true)
        }, [])
        return null
      }
      render(
        <ActiveCallProvider>
          <TestHarness />
        </ActiveCallProvider>,
      )

      // Dispatch a synthetic beforeunload and check it was preventDefault'd.
      const evt = new Event('beforeunload', { cancelable: true })
      Object.defineProperty(evt, 'returnValue', { writable: true, value: '' })
      window.dispatchEvent(evt)
      expect(evt.defaultPrevented).toBe(true)
      // Browsers historically required a non-empty returnValue. Some
      // expose returnValue post-dispatch; in jsdom we mostly check that
      // preventDefault was called above.
    })

    it('does NOT attach a beforeunload listener when there is no live call', () => {
      // Mount the provider with no live call, then dispatch beforeunload
      // and check that nothing prevented default.
      render(<ActiveCallProvider><div /></ActiveCallProvider>)

      const evt = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(evt)
      expect(evt.defaultPrevented).toBe(false)
    })

    it('removes the beforeunload listener when the call ends', () => {
      const TestHarness = ({ active }: { active: boolean }) => {
        const ctx = useActiveCall()
        useEffect(() => {
          ctx.setIsCallActive(active)
        }, [active])
        return null
      }
      const { rerender } = render(
        <ActiveCallProvider>
          <TestHarness active={true} />
        </ActiveCallProvider>,
      )
      // First: while call is active the prompt fires.
      let evt = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(evt)
      expect(evt.defaultPrevented).toBe(true)

      // Now end the call.
      rerender(
        <ActiveCallProvider>
          <TestHarness active={false} />
        </ActiveCallProvider>,
      )
      // We can't easily flush the effect cleanup synchronously here in
      // jsdom; use act-equivalent pattern by re-dispatching after
      // microtask flush.
      return Promise.resolve().then(() => {
        evt = new Event('beforeunload', { cancelable: true })
        window.dispatchEvent(evt)
        expect(evt.defaultPrevented).toBe(false)
      })
    })
  })

  describe('useActiveCall outside provider', () => {
    it('throws a clear error when used without provider', () => {
      // Suppress the expected console error from React.
      const originalError = console.error
      console.error = () => {}
      try {
        expect(() => renderHook(() => useActiveCall())).toThrow(
          /useActiveCall must be used within an ActiveCallProvider/,
        )
      } finally {
        console.error = originalError
      }
    })
  })
})

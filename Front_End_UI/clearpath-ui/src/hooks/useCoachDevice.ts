/**
 * useCoachDevice — a minimal Twilio Voice SDK Device for the LiveCalls page.
 *
 * Reps use useTwilioDevice (which handles outbound dialing, mic/speaker
 * pickers, and a richer call lifecycle). A coach only needs to be on the
 * receiving end of a `Conferences().participants.create(to=client:coach_X)`
 * call — auto-accept it, route audio to the default device, hang up when
 * asked. This file is intentionally a slim parallel implementation rather
 * than a parameterization of useTwilioDevice so changes to the rep flow
 * can't accidentally break listen-in.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { Device, Call } from '@twilio/voice-sdk'

import { API_BASE_URL } from '../config'
import { authApi } from '../services/authApi'
import { apiFetch } from '../services/apiFetch'

export interface CoachDeviceState {
  isRegistered: boolean
  activeCall: Call | null
  audioUnlocked: boolean
  error: string | null
  /** True when the coach's mic is muted (client-side via call.mute(true)).
   *  The coach can still HEAR the rep+lead; their own audio just isn't
   *  transmitted. Resets to false on each new active call. */
  isMicMuted: boolean
  unlockAudio: () => void
  disconnectActiveCall: () => void
  /** Toggle the coach's mic. Safe to call when there's no active call —
   *  noop in that case. */
  toggleMicMute: () => void
}

async function fetchCoachToken(): Promise<{ token: string; identity: string }> {
  const authToken = authApi.getToken()
  if (!authToken) throw new Error('Not authenticated — cannot fetch coach token')
  const res = await apiFetch(
    `${API_BASE_URL}/auto-dialer/my/twilio-token?as_role=coach`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${authToken}`,
      },
    },
  )
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`Failed to fetch coach token: ${res.status} ${text}`)
  }
  return res.json()
}

export function useCoachDevice(enabled: boolean): CoachDeviceState {
  const [isRegistered, setIsRegistered] = useState(false)
  const [activeCall, setActiveCall] = useState<Call | null>(null)
  const [audioUnlocked, setAudioUnlocked] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isMicMuted, setIsMicMuted] = useState(false)

  const deviceRef = useRef<Device | null>(null)

  const toggleMicMute = useCallback(() => {
    if (!activeCall) return
    const next = !isMicMuted
    try {
      activeCall.mute(next)
      setIsMicMuted(next)
    } catch {
      /* swallow — SDK may have torn down mid-call */
    }
  }, [activeCall, isMicMuted])

  const unlockAudio = useCallback(() => {
    // Best-effort AudioContext resume — required after user gesture on
    // some browsers; safe to call multiple times.
    const dev = deviceRef.current
    if (!dev) return
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const audio = (dev as any).audio as Record<string, unknown> | undefined
      const candidates = [audio?.audioContext, audio?._audioContext, audio?.ctx]
      for (const c of candidates) {
        if (c && typeof c === 'object' && 'resume' in (c as object)) {
          ;(c as AudioContext).resume().then(
            () => setAudioUnlocked(true),
            () => {},
          )
        }
      }
    } catch {
      /* swallow */
    }
  }, [])

  const disconnectActiveCall = useCallback(() => {
    activeCall?.disconnect()
  }, [activeCall])

  useEffect(() => {
    if (!enabled) return

    let cancelled = false
    let device: Device | null = null

    const init = async () => {
      try {
        const { token } = await fetchCoachToken()
        if (cancelled) return

        device = new Device(token, {
          logLevel: 'error',
          // Audio constraints kept default — coach only needs to listen.
        })
        deviceRef.current = device

        device.on('registered', () => {
          if (cancelled) return
          setIsRegistered(true)
        })
        device.on('unregistered', () => {
          if (cancelled) return
          setIsRegistered(false)
        })
        device.on('error', (e: { message?: string }) => {
          if (cancelled) return
          setError(e?.message || 'Twilio Device error')
        })
        device.on('incoming', (call: Call) => {
          if (cancelled) return
          // Auto-accept — the only incoming calls to a coach identity are
          // backend-initiated participant.create from /my/listen-in.
          call.accept()
          setActiveCall(call)
          // Each new call starts un-muted; the SDK's internal mute flag is
          // also reset by accepting a new Call object.
          setIsMicMuted(false)
          call.on('disconnect', () => {
            if (cancelled) return
            setActiveCall(null)
            setIsMicMuted(false)
          })
          call.on('cancel', () => {
            if (cancelled) return
            setActiveCall(null)
            setIsMicMuted(false)
          })
          call.on('reject', () => {
            if (cancelled) return
            setActiveCall(null)
            setIsMicMuted(false)
          })
          call.on('mute', (muted: boolean) => {
            if (cancelled) return
            setIsMicMuted(!!muted)
          })
        })

        await device.register()
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : String(e))
        }
      }
    }

    init()

    return () => {
      cancelled = true
      if (device) {
        try {
          device.destroy()
        } catch {
          /* ignore */
        }
      }
      deviceRef.current = null
      setIsRegistered(false)
      setActiveCall(null)
    }
  }, [enabled])

  return {
    isRegistered,
    activeCall,
    audioUnlocked,
    error,
    isMicMuted,
    unlockAudio,
    disconnectActiveCall,
    toggleMicMute,
  }
}

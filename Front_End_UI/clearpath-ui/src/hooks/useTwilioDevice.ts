/**
 * useTwilioDevice — Custom React hook for managing a Twilio Voice SDK Device.
 *
 * Handles the full lifecycle:
 * 1. Fetches an access token from the backend
 * 2. Initializes and registers a Twilio Device
 * 3. Auto-accepts incoming calls (bridged from the dialer's <Dial><Client>)
 * 4. Provides call controls (mute, disconnect)
 * 5. Refreshes tokens before expiry
 * 6. Cleans up on unmount
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { Device, Call } from '@twilio/voice-sdk'
import { API_BASE_URL } from '../config'
import { authApi } from '../services/authApi'
import { apiFetch } from '../services/apiFetch'

export interface AudioDeviceInfo {
  deviceId: string
  label: string
}

export interface TwilioDeviceState {
  /** Whether the Device is registered and ready to receive calls */
  isRegistered: boolean
  /** The currently active call, if any */
  activeCall: Call | null
  /** Whether the active call is muted */
  isMuted: boolean
  /** Duration of the active call in seconds */
  callDuration: number
  /** The caller's phone number (from parameter) on the active call */
  callerPhone: string | null
  /** Error message if something went wrong */
  error: string | null
  /**
   * Whether the browser's AudioContext has been unlocked (resumed) via a user
   * gesture. Browsers suspend any AudioContext created before the first user
   * interaction; if `false` when a call is accepted the rep will hear nothing
   * even though the call is live on Twilio's side. We auto-attempt resume on
   * the first pointer/key/touch event, but pages can also call `unlockAudio()`
   * from a click handler (e.g., the Start button) to be safe.
   */
  audioUnlocked: boolean
  /** Force-attempt to resume the SDK's AudioContext. Safe to call repeatedly. */
  unlockAudio: () => void
  /** Toggle mute on the active call */
  toggleMute: () => void
  /** Disconnect the active call */
  disconnectCall: () => void
  /** Available input (microphone) devices */
  inputDevices: AudioDeviceInfo[]
  /** Available output (speaker) devices */
  outputDevices: AudioDeviceInfo[]
  /** Currently selected input device ID */
  selectedInputId: string | null
  /** Currently selected output device ID */
  selectedOutputId: string | null
  /** Set the input (microphone) device */
  setInputDevice: (deviceId: string) => Promise<void>
  /** Set the output (speaker) device */
  setOutputDevice: (deviceId: string) => Promise<void>
  /** Refresh the list of available devices */
  refreshDevices: () => Promise<void>
}

async function fetchTwilioToken(): Promise<{ token: string; identity: string }> {
  const authToken = authApi.getToken()
  if (!authToken) {
    throw new Error('Not authenticated — cannot fetch Twilio token')
  }
  const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/twilio-token`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${authToken}`,
    },
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`Failed to fetch Twilio token: ${res.status} ${text}`)
  }
  return res.json()
}

/**
 * Forensic breadcrumb. Posts Twilio Voice SDK lifecycle / error / quality
 * events to the backend so we have server-side evidence when reps report
 * mid-call disconnects. Best-effort — never throws, never blocks.
 *
 * `keepalive: true` ensures the request survives page teardown (rep closing
 * tab, navigating away) the same way the /my/stop pagehide handler does.
 */
function postClientEvent(payload: Record<string, unknown>): void {
  const authToken = authApi.getToken()
  if (!authToken) return
  // Augment with cheap environment context so we don't need to thread it
  // through every call site.
  const enriched: Record<string, unknown> = {
    user_agent: navigator.userAgent,
    page_visible: !document.hidden,
    ...payload,
  }
  // navigator.connection is non-standard but available in Chromium.
  const conn = (navigator as unknown as { connection?: { effectiveType?: string; downlink?: number } }).connection
  if (conn) {
    if (conn.effectiveType) enriched.network_type = conn.effectiveType
    if (typeof conn.downlink === 'number') enriched.network_downlink_mbps = conn.downlink
  }
  try {
    fetch(`${API_BASE_URL}/auto-dialer/my/client-event`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        // CSRF middleware (csrf_protection.py:85) blocks any POST without
        // this header — without it the breadcrumb 403s and shows console
        // noise on every Twilio lifecycle event.
        'X-Requested-With': 'xmlhttprequest',
        Authorization: `Bearer ${authToken}`,
      },
      body: JSON.stringify(enriched),
      keepalive: true,
    }).catch(() => {})
  } catch {
    // Never let breadcrumb posting throw into the SDK event loop.
  }
}

/**
 * Pull the AudioContext out of the Twilio Device. The SDK manages a single
 * shared context inside `device.audio` but doesn't expose it via the public
 * type. We probe a couple of property paths since SDK minor versions move it.
 */
function getDeviceAudioContext(device: Device | null): AudioContext | null {
  if (!device) return null
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const audio = (device as any).audio as Record<string, unknown> | undefined
  if (!audio) return null
  const candidates = [audio.audioContext, audio._audioContext, audio.ctx]
  for (const c of candidates) {
    if (c && typeof c === 'object' && 'state' in c && typeof (c as AudioContext).resume === 'function') {
      return c as AudioContext
    }
  }
  return null
}

export function useTwilioDevice(enabled: boolean): TwilioDeviceState {
  const [isRegistered, setIsRegistered] = useState(false)
  const [activeCall, setActiveCall] = useState<Call | null>(null)
  const [isMuted, setIsMuted] = useState(false)
  const [callDuration, setCallDuration] = useState(0)
  const [callerPhone, setCallerPhone] = useState<string | null>(null)
  const [audioUnlocked, setAudioUnlocked] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [inputDevices, setInputDevices] = useState<AudioDeviceInfo[]>([])
  const [outputDevices, setOutputDevices] = useState<AudioDeviceInfo[]>([])
  const [selectedInputId, setSelectedInputId] = useState<string | null>(null)
  const [selectedOutputId, setSelectedOutputId] = useState<string | null>(null)

  const deviceRef = useRef<Device | null>(null)
  const durationIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const callStartTimeRef = useRef<number | null>(null)

  // Start a timer that updates callDuration every second while a call is active
  const startDurationTimer = useCallback(() => {
    callStartTimeRef.current = Date.now()
    setCallDuration(0)
    durationIntervalRef.current = setInterval(() => {
      if (callStartTimeRef.current) {
        setCallDuration(Math.floor((Date.now() - callStartTimeRef.current) / 1000))
      }
    }, 1000)
  }, [])

  const stopDurationTimer = useCallback(() => {
    if (durationIntervalRef.current) {
      clearInterval(durationIntervalRef.current)
      durationIntervalRef.current = null
    }
    callStartTimeRef.current = null
  }, [])

  const toggleMute = useCallback(() => {
    if (activeCall) {
      const newMuted = !isMuted
      activeCall.mute(newMuted)
      setIsMuted(newMuted)
    }
  }, [activeCall, isMuted])

  const disconnectCall = useCallback(() => {
    // Disconnect the browser audio leg only — does NOT end the parent Twilio call.
    // The hangup button and transfer button handle parent call termination separately.
    if (activeCall) {
      activeCall.disconnect()
    }
  }, [activeCall])

  /**
   * Resume the SDK's AudioContext. Browsers suspend any AudioContext created
   * before the user has interacted with the page; if a call is auto-accepted
   * while the context is suspended the rep hears silence even though the
   * call is live on Twilio's side. Calling this from a user gesture handler
   * unlocks playback for the rest of the session.
   *
   * Safe to call repeatedly — no-op once running.
   */
  const unlockAudio = useCallback(() => {
    const ctx = getDeviceAudioContext(deviceRef.current)
    if (!ctx) return
    if (ctx.state === 'running') {
      setAudioUnlocked(true)
      return
    }
    if (ctx.state === 'suspended') {
      ctx.resume().then(() => {
        console.log('[TwilioDevice] AudioContext resumed via user gesture')
        setAudioUnlocked(true)
        postClientEvent({ event_type: 'audio_context_resumed' })
      }).catch((e) => {
        console.warn('[TwilioDevice] AudioContext.resume() failed:', e)
      })
    }
  }, [])

  const refreshDevices = useCallback(async () => {
    try {
      const devices = await navigator.mediaDevices.enumerateDevices()
      const inputs = devices
        .filter(d => d.kind === 'audioinput' && d.deviceId)
        .map(d => ({ deviceId: d.deviceId, label: d.label || `Microphone ${d.deviceId.slice(0, 5)}` }))
      const outputs = devices
        .filter(d => d.kind === 'audiooutput' && d.deviceId)
        .map(d => ({ deviceId: d.deviceId, label: d.label || `Speaker ${d.deviceId.slice(0, 5)}` }))
      setInputDevices(inputs)
      setOutputDevices(outputs)
    } catch (err) {
      console.error('[TwilioDevice] Failed to enumerate devices:', err)
    }
  }, [])

  const setInputDevice = useCallback(async (deviceId: string) => {
    try {
      if (deviceRef.current?.audio) {
        await deviceRef.current.audio.setInputDevice(deviceId)
      }
      setSelectedInputId(deviceId)
      console.log(`[TwilioDevice] Input device set to: ${deviceId}`)
    } catch (err) {
      console.error('[TwilioDevice] Failed to set input device:', err)
    }
  }, [])

  const setOutputDevice = useCallback(async (deviceId: string) => {
    try {
      if (deviceRef.current?.audio) {
        deviceRef.current.audio.speakerDevices.set(deviceId)
      }
      setSelectedOutputId(deviceId)
      console.log(`[TwilioDevice] Output device set to: ${deviceId}`)
    } catch (err) {
      console.error('[TwilioDevice] Failed to set output device:', err)
    }
  }, [])

  useEffect(() => {
    if (!enabled) {
      // Cleanup if disabled
      if (deviceRef.current) {
        deviceRef.current.unregister()
        deviceRef.current.destroy()
        deviceRef.current = null
      }
      setIsRegistered(false)
      setActiveCall(null)
      setError(null)
      stopDurationTimer()
      return
    }

    let destroyed = false
    let retryTimeout: ReturnType<typeof setTimeout> | null = null

    async function init(attempt = 1) {
      if (destroyed) return
      try {
        setError(null)
        console.log(`[TwilioDevice] Fetching token (attempt ${attempt})...`)
        const { token, identity } = await fetchTwilioToken()
        if (destroyed) return

        console.log(`[TwilioDevice] Initializing Device with identity: ${identity}`)

        // Destroy old device if retrying
        if (deviceRef.current) {
          deviceRef.current.destroy()
          deviceRef.current = null
        }

        const device = new Device(token, {
          edge: 'ashburn',
          closeProtection: true,
          logLevel: 1, // warn
        })

        deviceRef.current = device

        // Device registered — ready to receive calls
        device.on('registered', () => {
          if (destroyed) return
          console.log('[TwilioDevice] Device registered and ready')
          setIsRegistered(true)
          setError(null)
          // Enumerate audio devices after registration
          refreshDevices()
        })

        // Device unregistered
        device.on('unregistered', () => {
          if (destroyed) return
          console.log('[TwilioDevice] Device unregistered')
          setIsRegistered(false)
          postClientEvent({ event_type: 'device_unregistered' })
        })

        // Device error — retry registration
        device.on('error', (err) => {
          if (destroyed) return
          console.error('[TwilioDevice] Device error:', err)
          setError(err.message || 'Device error')
          postClientEvent({
            event_type: 'device_error',
            error_code: (err as { code?: number }).code,
            error_message: err.message,
          })
          // Retry after 5s on device errors
          retryTimeout = setTimeout(() => init(attempt + 1), 5000)
        })

        // Token about to expire — refresh it
        device.on('tokenWillExpire', async () => {
          if (destroyed) return
          console.log('[TwilioDevice] Token expiring, refreshing...')
          try {
            const { token: newToken } = await fetchTwilioToken()
            if (!destroyed && deviceRef.current) {
              deviceRef.current.updateToken(newToken)
              console.log('[TwilioDevice] Token refreshed')
            }
          } catch (err) {
            console.error('[TwilioDevice] Failed to refresh token:', err)
            if (!destroyed) {
              setError('Failed to refresh voice token — retrying...')
              retryTimeout = setTimeout(() => init(1), 3000)
            }
          }
        })

        // Incoming call — auto-accept since the dialer is bridging to us
        device.on('incoming', (call: Call) => {
          if (destroyed) return

          // Extract caller info from call parameters
          const from = call.parameters?.From || null
          console.log(`[TwilioDevice] Incoming call from ${from} — auto-accepting`)

          setCallerPhone(from)
          setActiveCall(call)
          setIsMuted(false)

          // Helper: snapshot the call's perceived duration for forensic events.
          const snapshotDuration = () =>
            callStartTimeRef.current
              ? Math.floor((Date.now() - callStartTimeRef.current) / 1000)
              : null

          // The Twilio Call object carries the parent call SID from <Dial>;
          // use it as `call_sid` on breadcrumbs so backend logs can correlate
          // browser events with the Twilio call leg.
          const breadcrumbCallSid = (call.parameters?.CallSid as string | undefined) || null

          // If the AudioContext is still suspended at accept time, the rep
          // will hear silence — try to unlock and emit a forensic breadcrumb
          // so the backend log shows it. Browser autoplay policy: an
          // AudioContext created before the first user gesture starts in
          // "suspended" state and stays there until .resume() is called from
          // a gesture handler.
          const ctxAtAccept = getDeviceAudioContext(device)
          if (ctxAtAccept && ctxAtAccept.state !== 'running') {
            console.warn(
              `[TwilioDevice] AudioContext is "${ctxAtAccept.state}" at call accept — `
              + `rep may not hear audio. Attempting resume.`
            )
            postClientEvent({
              event_type: 'audio_context_suspended_at_accept',
              call_sid: breadcrumbCallSid,
              call_state: ctxAtAccept.state,
            })
            // Best-effort. If there's been no user gesture this will reject;
            // our window-level listener will catch the next gesture.
            ctxAtAccept.resume().then(() => {
              setAudioUnlocked(true)
              postClientEvent({ event_type: 'audio_context_resumed', call_sid: breadcrumbCallSid })
            }).catch(() => {})
          }

          // Listen for call events
          call.on('accept', () => {
            if (destroyed) return
            console.log('[TwilioDevice] Call accepted — audio connected')
            startDurationTimer()
          })

          call.on('disconnect', () => {
            if (destroyed) return
            console.log('[TwilioDevice] Call disconnected')
            postClientEvent({
              event_type: 'call_disconnect',
              call_sid: breadcrumbCallSid,
              call_state: (call as unknown as { status?: () => string }).status?.() ?? null,
              call_duration_seconds: snapshotDuration(),
            })
            setActiveCall(null)
            setIsMuted(false)
            setCallerPhone(null)
            stopDurationTimer()
          })

          call.on('cancel', () => {
            if (destroyed) return
            console.log('[TwilioDevice] Call cancelled')
            postClientEvent({
              event_type: 'call_cancel',
              call_sid: breadcrumbCallSid,
              call_duration_seconds: snapshotDuration(),
            })
            setActiveCall(null)
            setIsMuted(false)
            setCallerPhone(null)
            stopDurationTimer()
          })

          call.on('error', (err) => {
            if (destroyed) return
            console.error('[TwilioDevice] Call error:', err)
            setError(err.message || 'Call error')
            postClientEvent({
              event_type: 'call_error',
              call_sid: breadcrumbCallSid,
              error_code: (err as { code?: number }).code,
              error_message: err.message,
              call_duration_seconds: snapshotDuration(),
            })
          })

          // Quality / connectivity diagnostics. The SDK fires these for
          // ice-connectivity-lost-on-network, low-mos, high-jitter, high-rtt,
          // high-packet-loss, etc. — exactly the signals we want when a rep
          // reports "lost connection mid-call".
          ;(call as unknown as { on: (e: string, cb: (...args: unknown[]) => void) => void }).on(
            'warning',
            (warningName: unknown, warningData: unknown) => {
              if (destroyed) return
              console.warn('[TwilioDevice] Call warning:', warningName, warningData)
              const data = warningData as { threshold?: Record<string, unknown>; values?: Record<string, unknown> } | undefined
              postClientEvent({
                event_type: 'call_warning',
                call_sid: breadcrumbCallSid,
                warning_name: typeof warningName === 'string' ? warningName : String(warningName),
                warning_threshold: data?.threshold,
                warning_values: data?.values,
                call_duration_seconds: snapshotDuration(),
              })
            }
          )
          ;(call as unknown as { on: (e: string, cb: (...args: unknown[]) => void) => void }).on(
            'warning-cleared',
            (warningName: unknown) => {
              if (destroyed) return
              postClientEvent({
                event_type: 'call_warning_cleared',
                call_sid: breadcrumbCallSid,
                warning_name: typeof warningName === 'string' ? warningName : String(warningName),
              })
            }
          )
          ;(call as unknown as { on: (e: string, cb: (...args: unknown[]) => void) => void }).on(
            'reconnecting',
            (err: unknown) => {
              if (destroyed) return
              console.warn('[TwilioDevice] Call reconnecting', err)
              const e = err as { code?: number; message?: string } | undefined
              postClientEvent({
                event_type: 'call_reconnecting',
                call_sid: breadcrumbCallSid,
                error_code: e?.code,
                error_message: e?.message,
                call_duration_seconds: snapshotDuration(),
              })
            }
          )
          ;(call as unknown as { on: (e: string, cb: (...args: unknown[]) => void) => void }).on(
            'reconnected',
            () => {
              if (destroyed) return
              console.log('[TwilioDevice] Call reconnected')
              postClientEvent({
                event_type: 'call_reconnected',
                call_sid: breadcrumbCallSid,
                call_duration_seconds: snapshotDuration(),
              })
            }
          )

          // Auto-accept the call
          call.accept()
        })

        // Register the device (opens WebSocket to Twilio signaling)
        await device.register()
        console.log('[TwilioDevice] Registration initiated')

      } catch (err) {
        if (destroyed) return
        const msg = err instanceof Error ? err.message : 'Failed to initialize Twilio Device'
        console.error(`[TwilioDevice] Init error (attempt ${attempt}):`, msg)
        setError(msg)
        // Retry with backoff: 3s, 6s, 12s, max 30s
        if (attempt < 10) {
          const delay = Math.min(3000 * Math.pow(2, attempt - 1), 30000)
          console.log(`[TwilioDevice] Retrying in ${delay / 1000}s...`)
          retryTimeout = setTimeout(() => init(attempt + 1), delay)
        }
      }
    }

    init()

    return () => {
      destroyed = true
      if (retryTimeout) clearTimeout(retryTimeout)
      stopDurationTimer()
      if (deviceRef.current) {
        deviceRef.current.unregister()
        deviceRef.current.destroy()
        deviceRef.current = null
      }
    }
  }, [enabled, startDurationTimer, stopDurationTimer])

  // Auto-unlock audio on the first user gesture anywhere on the page.
  // Browsers (Chrome especially) suspend any AudioContext created before the
  // user has clicked, tapped, or pressed a key. We initialize the Twilio
  // Device on page mount, so without this the SDK's AudioContext stays
  // suspended and the rep hears silence on auto-accepted calls — exactly
  // what Jesse reported. See screenshot showing "AudioContext was not
  // allowed to start. It must be resumed (or created) after a user gesture."
  useEffect(() => {
    if (!enabled) return
    if (audioUnlocked) return

    const events: (keyof DocumentEventMap)[] = ['pointerdown', 'keydown', 'touchstart']
    const handler = () => {
      const ctx = getDeviceAudioContext(deviceRef.current)
      if (!ctx) return
      if (ctx.state === 'running') {
        setAudioUnlocked(true)
        return
      }
      if (ctx.state === 'suspended') {
        ctx.resume().then(() => {
          console.log('[TwilioDevice] AudioContext auto-resumed on user gesture')
          setAudioUnlocked(true)
          postClientEvent({ event_type: 'audio_context_resumed' })
        }).catch(() => {})
      }
    }
    events.forEach(evt => document.addEventListener(evt, handler, { passive: true }))
    return () => {
      events.forEach(evt => document.removeEventListener(evt, handler))
    }
  }, [enabled, audioUnlocked])

  return {
    isRegistered,
    activeCall,
    isMuted,
    callDuration,
    callerPhone,
    error,
    audioUnlocked,
    unlockAudio,
    toggleMute,
    disconnectCall,
    inputDevices,
    outputDevices,
    selectedInputId,
    selectedOutputId,
    setInputDevice,
    setOutputDevice,
    refreshDevices,
  }
}

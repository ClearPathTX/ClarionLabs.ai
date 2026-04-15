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

export function useTwilioDevice(enabled: boolean): TwilioDeviceState {
  const [isRegistered, setIsRegistered] = useState(false)
  const [activeCall, setActiveCall] = useState<Call | null>(null)
  const [isMuted, setIsMuted] = useState(false)
  const [callDuration, setCallDuration] = useState(0)
  const [callerPhone, setCallerPhone] = useState<string | null>(null)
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
    // Disconnect the browser audio leg
    if (activeCall) {
      activeCall.disconnect()
    }
    // Also end the parent Twilio call via backend API to ensure both legs terminate
    const authToken = authApi.getToken()
    apiFetch(`${API_BASE_URL}/auto-dialer/my/hangup`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(authToken && { Authorization: `Bearer ${authToken}` }),
      },
    }).catch((err) => console.error('[TwilioDevice] Backend hangup failed:', err))
  }, [activeCall])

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
        })

        // Device error — retry registration
        device.on('error', (err) => {
          if (destroyed) return
          console.error('[TwilioDevice] Device error:', err)
          setError(err.message || 'Device error')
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

          // Listen for call events
          call.on('accept', () => {
            if (destroyed) return
            console.log('[TwilioDevice] Call accepted — audio connected')
            startDurationTimer()
          })

          call.on('disconnect', () => {
            if (destroyed) return
            console.log('[TwilioDevice] Call disconnected')
            setActiveCall(null)
            setIsMuted(false)
            setCallerPhone(null)
            stopDurationTimer()
          })

          call.on('cancel', () => {
            if (destroyed) return
            console.log('[TwilioDevice] Call cancelled')
            setActiveCall(null)
            setIsMuted(false)
            setCallerPhone(null)
            stopDurationTimer()
          })

          call.on('error', (err) => {
            if (destroyed) return
            console.error('[TwilioDevice] Call error:', err)
            setError(err.message || 'Call error')
          })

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

  return {
    isRegistered,
    activeCall,
    isMuted,
    callDuration,
    callerPhone,
    error,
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

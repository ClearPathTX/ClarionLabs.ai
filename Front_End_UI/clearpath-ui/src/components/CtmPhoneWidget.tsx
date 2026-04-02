/**
 * CtmPhoneWidget — Global floating CTM softphone.
 *
 * Mounted on every authenticated page (except /live-coach which has its own).
 * Loads the CTM softphone embed, intercepts WebRTC caller audio, and streams
 * it to the backend via its own WebSocket connection.
 *
 * Rep workflow: make/answer calls through this widget on any page.
 * Coaching cards are visible on /live-coach.
 */

import { useEffect, useRef, useCallback, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Brain, Phone } from 'lucide-react'
import { authApi } from '../services/authApi'

declare global {
  namespace JSX {
    interface IntrinsicElements {
      'ctm-phone-embed': React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & {
        access?: string
      }
    }
  }
}

export const CtmPhoneWidget = () => {
  const navigate = useNavigate()

  // WebSocket
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectAttempts = useRef(0)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const handleMessageRef = useRef<((msg: Record<string, unknown>) => void) | null>(null)

  // Caller audio
  const callerStreamRef = useRef<MediaStream | null>(null)
  const stopCallerAudioRef = useRef<(() => void) | null>(null)
  const currentCallIdRef = useRef<string | null>(null)

  // CTM embed container — hidden div; CTM renders its own position:fixed widget
  const containerRef = useRef<HTMLDivElement | null>(null)

  const [callActive, setCallActive] = useState(false)

  // ─── Stream caller audio to backend ────────────────────────────────────────

  const streamCallerAudio = useCallback((callId: string, stream: MediaStream) => {
    const audioContext = new AudioContext({ sampleRate: 24000 })
    Promise.all([audioContext.resume(), audioContext.audioWorklet.addModule('/pcm-processor.js')]).then(() => {
      const source = audioContext.createMediaStreamSource(stream)
      const workletNode = new AudioWorkletNode(audioContext, 'pcm-processor')
      let active = true
      const BATCH_SAMPLES = 2400  // 100ms @ 24kHz
      let batchBuf: Float32Array[] = []
      let batchLen = 0

      workletNode.port.onmessage = (event: MessageEvent<Float32Array>) => {
        if (!active || wsRef.current?.readyState !== WebSocket.OPEN) return
        batchBuf.push(event.data)
        batchLen += event.data.length
        if (batchLen < BATCH_SAMPLES) return

        const merged = new Float32Array(batchLen)
        let offset = 0
        for (const chunk of batchBuf) { merged.set(chunk, offset); offset += chunk.length }
        batchBuf = []; batchLen = 0

        const int16 = new Int16Array(merged.length)
        for (let i = 0; i < merged.length; i++) {
          const s = Math.max(-1, Math.min(1, merged[i]))
          int16[i] = s < 0 ? s * 32768 : s * 32767
        }
        const uint8 = new Uint8Array(int16.buffer)
        let binary = ''
        for (let i = 0; i < uint8.length; i++) binary += String.fromCharCode(uint8[i])
        wsRef.current!.send(JSON.stringify({
          type: 'caller_audio_stream',
          call_id: callId,
          audio: btoa(binary),
        }))
      }

      source.connect(workletNode)
      // Do NOT connect workletNode to audioContext.destination — would echo caller audio
      // back through the rep's speakers, causing feedback into their own ear.

      stopCallerAudioRef.current = () => {
        active = false
        workletNode.disconnect()
        source.disconnect()
        audioContext.close()
      }
    }).catch(err => console.error('[CtmWidget] AudioWorklet failed:', err))
  }, [])

  // ─── Called by all three interception strategies ────────────────────────────

  const captureCallerStream = useCallback((stream: MediaStream, source: string) => {
    if (callerStreamRef.current === stream) return
    stopCallerAudioRef.current?.()
    stopCallerAudioRef.current = null
    callerStreamRef.current = stream
    console.log(`[CtmWidget] Caller stream captured via ${source}`, stream)
    const callId = currentCallIdRef.current
    if (callId) {
      streamCallerAudio(callId, stream)
    }
    // else: stored in ref — call_started handler will pick it up
  }, [streamCallerAudio])

  // ─── WebSocket ──────────────────────────────────────────────────────────────

  const connect = useCallback(() => {
    const token = authApi.getToken()
    if (!token) return
    const wsBase = import.meta.env.VITE_WS_BASE_URL ||
      (import.meta.env.VITE_API_URL
        ? import.meta.env.VITE_API_URL.replace(/^https/, 'wss').replace(/^http/, 'ws')
        : window.location.origin.replace(/^http/, 'ws').replace(':5173', ':8000'))
    try {
      // Token sent as first message, not in URL, to prevent JWT exposure in nginx logs
      const ws = new WebSocket(`${wsBase}/live-coach/ws`)
      wsRef.current = ws
      ws.onopen = () => {
        ws.send(JSON.stringify({ type: 'auth', token }))
        reconnectAttempts.current = 0
      }
      ws.onmessage = (event) => {
        try { handleMessageRef.current?.(JSON.parse(event.data)) } catch { /* ignore */ }
      }
      ws.onclose = () => {
        wsRef.current = null
        const delay = Math.min(1000 * 2 ** Math.min(reconnectAttempts.current, 8), 30000)
        reconnectAttempts.current += 1
        reconnectTimer.current = setTimeout(connect, delay)
      }
      ws.onerror = () => ws.close()
    } catch { /* will retry on close */ }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    connect()
    return () => {
      reconnectTimer.current && clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
    }
  }, [connect])

  // Heartbeat
  useEffect(() => {
    const interval = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'ping' }))
      }
    }, 25000)
    return () => clearInterval(interval)
  }, [])

  // ─── Message handler ────────────────────────────────────────────────────────

  const handleMessage = (msg: Record<string, unknown>) => {
    if (msg.type === 'call_started') {
      const callId = msg.ctm_call_id as string
      currentCallIdRef.current = callId
      setCallActive(true)
      if (callerStreamRef.current) {
        streamCallerAudio(callId, callerStreamRef.current)
      }
    }
    if (msg.type === 'call_ended') {
      if (currentCallIdRef.current && msg.ctm_call_id !== currentCallIdRef.current) return
      currentCallIdRef.current = null
      setCallActive(false)
      stopCallerAudioRef.current?.()
      stopCallerAudioRef.current = null
      callerStreamRef.current = null
    }
  }
  handleMessageRef.current = handleMessage

  // ─── WebRTC interception + CTM embed ────────────────────────────────────────

  useEffect(() => {
    // Strategy A: patch RTCPeerConnection constructor
    // Capture the true original before any patching — if already patched (remount), unwrap first
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const OriginalRTC = (window.RTCPeerConnection as any).__originalRTC ?? window.RTCPeerConnection
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const PatchedRTC = function (this: RTCPeerConnection, ...args: any[]) {
      const pc = new OriginalRTC(...args as ConstructorParameters<typeof RTCPeerConnection>)
      console.log('[CtmWidget] RTCPeerConnection created (constructor patch)')
      pc.addEventListener('track', (event: RTCTrackEvent) => {
        if (event.track.kind === 'audio' && event.streams[0]) {
          captureCallerStream(event.streams[0], 'constructor-patch')
        }
      })
      return pc
    } as unknown as typeof RTCPeerConnection
    Object.setPrototypeOf(PatchedRTC, OriginalRTC)
    PatchedRTC.prototype = OriginalRTC.prototype
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ;(PatchedRTC as any).__originalRTC = OriginalRTC
    window.RTCPeerConnection = PatchedRTC

    // Strategy B: patch RTCPeerConnection.prototype.addEventListener
    const OriginalProtoAddEventListener = RTCPeerConnection.prototype.addEventListener
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    RTCPeerConnection.prototype.addEventListener = function (type: string, listener: any, options?: any) {
      if (type === 'track') {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const wrapped = (event: any) => {
          if (event.track?.kind === 'audio' && event.streams?.[0]) {
            captureCallerStream(event.streams[0], 'prototype-patch')
          }
          if (typeof listener === 'function') listener.call(this, event)
          else listener?.handleEvent(event)
        }
        return OriginalProtoAddEventListener.call(this, type, wrapped, options)
      }
      return OriginalProtoAddEventListener.call(this, type, listener, options)
    }

    // Strategy C: intercept HTMLAudioElement.srcObject setter
    // Twilio always does audio.srcObject = remoteStream — fires regardless of RTC patching
    const srcObjectDescriptor = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'srcObject')
    if (srcObjectDescriptor?.set) {
      Object.defineProperty(HTMLMediaElement.prototype, 'srcObject', {
        set(stream: unknown) {
          if (
            this instanceof HTMLAudioElement &&
            stream instanceof MediaStream &&
            stream.getAudioTracks().length > 0 &&
            stream.getVideoTracks().length === 0
          ) {
            console.log('[CtmWidget] HTMLAudioElement.srcObject set (Strategy C)', stream)
            captureCallerStream(stream, 'srcObject-intercept')
          }
          srcObjectDescriptor.set!.call(this, stream)
        },
        get() { return srcObjectDescriptor.get!.call(this) },
        configurable: true,
      })
    }

    // Load CTM softphone embed script (patches must be in place first)
    const apiBase = import.meta.env.VITE_API_URL || window.location.origin

    const CTM_EMBED_ID = 'ctm-phone-embed-widget'
    const mountEmbed = (attempt = 0) => {
      if (document.getElementById(CTM_EMBED_ID)) return   // already mounted
      if (!containerRef.current) return
      // Get token — fall back to either storage key to survive brief SaaS token refresh cycles
      const token = authApi.getToken()
        || localStorage.getItem('saas_token')
        || localStorage.getItem('auth_token')
      if (!token) {
        // Retry up to 3 times with backoff (covers timing window during token refresh)
        if (attempt < 3) {
          setTimeout(() => mountEmbed(attempt + 1), 500 * (attempt + 1))
        } else {
          console.warn('[CtmWidget] No auth token after retries — CTM embed not mounted')
        }
        return
      }
      const container = containerRef.current
      const accessUrl = `${apiBase}/live-coach/ctm-phone-access?token=${token}`
      // CTM widget calls accessUrl itself to get a phone access token — no pre-fetch needed
      const embed = document.createElement('ctm-phone-embed')
      embed.setAttribute('access', accessUrl)
      embed.setAttribute('id', CTM_EMBED_ID)
      container.appendChild(embed)
    }

    const CTM_SCRIPT_SRC = 'https://app.calltrackingmetrics.com/ctm-phone-embed-1.0.js'

    if (customElements.get('ctm-phone-embed')) {
      // Script already ran (e.g. component remounted) — mount directly, don't reload
      console.warn('[CtmWidget] ctm-phone-embed already registered — mounting embed directly')
      mountEmbed()
    } else if (!document.querySelector(`script[src="${CTM_SCRIPT_SRC}"]`)) {
      // First load — inject script once
      const script = document.createElement('script')
      script.src = CTM_SCRIPT_SRC
      script.async = true
      script.onload = () => {
        console.warn('[CtmWidget] CTM script loaded — custom element registered:', !!customElements.get('ctm-phone-embed'))
        mountEmbed()
      }
      script.onerror = (e) => console.error('[CtmWidget] CTM phone embed script failed', e)
      document.head.appendChild(script)
      // Do NOT remove the script tag on cleanup — re-executing CTM's script crashes
      // with "Identifier 'CtmPhoneSkeleton' has already been declared"
    } else {
      // Script tag exists but custom element not yet defined — wait for it
      customElements.whenDefined('ctm-phone-embed').then(() => {
        console.warn('[CtmWidget] ctm-phone-embed defined (waited)')
        mountEmbed()
      })
    }

    return () => {
      window.RTCPeerConnection = OriginalRTC
      RTCPeerConnection.prototype.addEventListener = OriginalProtoAddEventListener
      if (srcObjectDescriptor) {
        Object.defineProperty(HTMLMediaElement.prototype, 'srcObject', srcObjectDescriptor)
      }
      // Script tag intentionally NOT removed — see comment above
    }
  }, [captureCallerStream]) // eslint-disable-line react-hooks/exhaustive-deps

  // ─── Render ─────────────────────────────────────────────────────────────────
  // CTM renders its own floating "?" widget at bottom-right — we don't touch it.
  // Our button stays at bottom-left as a status indicator / live-coach shortcut.

  return (
    <>
    {/* CTM embed anchor — matches LiveCallCoach pattern; CTM renders its own position:fixed widget */}
    <div ref={containerRef} className="fixed bottom-4 right-4 z-40" style={{ width: 0, height: 0, overflow: 'visible' }} />
    <div className="fixed bottom-4 left-4 z-50 flex flex-col items-start gap-2">
      {callActive && (
        <button
          onClick={() => navigate('/live-coach')}
          className="flex items-center gap-2 px-3 py-2 rounded-full bg-red-600 hover:bg-red-500 text-white text-xs font-semibold shadow-xl transition-colors"
        >
          <span className="w-2 h-2 rounded-full bg-white animate-pulse" />
          <Brain className="w-3 h-3" />
          LIVE · View Coaching
        </button>
      )}

      <button
        onClick={() => navigate('/live-coach')}
        className={`flex items-center gap-2 px-3 py-2 rounded-full text-white text-xs font-semibold shadow-xl transition-colors ${
          callActive ? 'bg-red-600 hover:bg-red-500' : 'bg-gray-700 hover:bg-gray-600'
        }`}
      >
        {callActive && <span className="w-2 h-2 rounded-full bg-white animate-pulse" />}
        <Phone className="w-3 h-3" />
        {callActive ? 'On Call' : 'Phone'}
      </button>
    </div>
    </>
  )
}

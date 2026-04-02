import { useEffect, useRef, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  Phone,
  PhoneOff,
  Mic,
  Brain,
  User,
  Clock,
  AlertCircle,
  Wifi,
  WifiOff,
  ChevronRight,
  Headphones,
} from 'lucide-react'
import { authApi } from '../services/authApi'

// Tell TypeScript about the CTM web component JSX element
declare global {
  namespace JSX {
    interface IntrinsicElements {
      'ctm-phone-embed': React.DetailedHTMLProps<React.HTMLAttributes<HTMLElement>, HTMLElement> & {
        access?: string
      }
    }
  }
}

// ─── Types ────────────────────────────────────────────────────────────────────

interface LeadInfo {
  id?: number
  name: string
  phone: string
  status?: string
  insurance?: string
  source?: string
  campaign?: string
  state?: string
}

interface CoachingCard {
  id: string
  suggestion: string
  trigger_text: string
  speaker: string
  timestamp: string
  label: string
  color: string
}

interface TranscriptLine {
  id: string
  speaker: string
  text: string
  timestamp: string
}

type AppState = 'idle' | 'live' | 'ended'

// ─── Helpers ─────────────────────────────────────────────────────────────────

const LABEL_COLORS: Record<string, string> = {
  '[Ask]': 'border-cyan-500 bg-cyan-500/10 text-cyan-300',
  '[Empathy]': 'border-purple-500 bg-purple-500/10 text-purple-300',
  '[Insurance]': 'border-green-500 bg-green-500/10 text-green-300',
  '[Objection]': 'border-orange-500 bg-orange-500/10 text-orange-300',
  '[Close]': 'border-emerald-500 bg-emerald-500/10 text-emerald-300',
  '[Warning]': 'border-red-500 bg-red-500/10 text-red-300',
  '[Script]': 'border-yellow-500 bg-yellow-500/10 text-yellow-300',
}

const DEFAULT_COLOR = 'border-slate-500 bg-slate-500/10 text-slate-300'

function parseLabel(suggestion: string): { label: string; color: string; body: string } {
  for (const label of Object.keys(LABEL_COLORS)) {
    if (suggestion.startsWith(label)) {
      return {
        label,
        color: LABEL_COLORS[label],
        body: suggestion.slice(label.length).trim(),
      }
    }
  }
  return { label: '', color: DEFAULT_COLOR, body: suggestion }
}

function formatDuration(seconds: number): string {
  const s = Math.max(0, seconds)
  const m = Math.floor(s / 60)
  const sec = s % 60
  return `${m}:${sec.toString().padStart(2, '0')}`
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  } catch {
    return ''
  }
}

// ─── CoachingCardDisplay ──────────────────────────────────────────────────────

function CoachingCardDisplay({ card, visible }: { card: CoachingCard; visible: boolean }) {
  const { label, color, body } = parseLabel(card.suggestion)
  return (
    <div
      className={`w-full rounded-xl border p-8 transition-opacity duration-300 ${color} ${
        visible ? 'opacity-100' : 'opacity-0'
      }`}
    >
      <div className="flex items-start justify-between gap-2 mb-3">
        {label && (
          <span className="text-sm font-bold uppercase tracking-wider opacity-80">
            {label.replace(/\[|\]/g, '')}
          </span>
        )}
        <span className="text-sm opacity-50 ml-auto shrink-0">
          {formatTime(card.timestamp)}
        </span>
      </div>
      <p className="text-xl leading-relaxed">{body || card.suggestion}</p>
      {card.trigger_text && (
        <div className="mt-4 pt-4 border-t border-white/10 flex items-start gap-1.5 text-sm opacity-50">
          <ChevronRight className="w-4 h-4 mt-0.5 shrink-0" />
          <span className="italic">{card.trigger_text}</span>
        </div>
      )}
    </div>
  )
}

// ─── Component ────────────────────────────────────────────────────────────────

export const LiveCallCoach = () => {
  const navigate = useNavigate()

  // WebSocket
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectAttempts = useRef(0)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const handleServerMessageRef = useRef<((msg: Record<string, unknown>) => void) | null>(null)

  // Audio capture — rep mic
  const audioStreamRef = useRef<MediaStream | null>(null)
  const stopAudioRef = useRef<(() => void) | null>(null)
  const currentCallIdRef = useRef<string | null>(null)
  const recentlyEndedCallIdRef = useRef<string | null>(null)

  // Audio capture — caller (system audio via getDisplayMedia)
  const callerAudioStreamRef = useRef<MediaStream | null>(null)
  const stopCallerAudioRef = useRef<(() => void) | null>(null)
  const [callerMicActive, setCallerMicActive] = useState(false)
  const [callerMicError, setCallerMicError] = useState<string | null>(null)

  // Connection diagnostics (from 'connected' event)
  const [ctmAgentResolved, setCtmAgentResolved] = useState<boolean | null>(null)

  // App state
  const [appState, setAppState] = useState<AppState>('idle')
  const [currentLead, setCurrentLead] = useState<LeadInfo | null>(null)
  const [callStartTime, setCallStartTime] = useState<Date | null>(null)
  const [callDuration, setCallDuration] = useState(0)
  const [endedDuration, setEndedDuration] = useState(0)
  const [micActive, setMicActive] = useState(false)
  const [micError, setMicError] = useState<string | null>(null)
  const [isTestCall, setIsTestCall] = useState(false)
  const [realtimeError, setRealtimeError] = useState<string | null>(null)
  const [realtimeConnected, setRealtimeConnected] = useState(false)
  // Coaching
  const [coachingCards, setCoachingCards] = useState<CoachingCard[]>([])
  const [displayedCard, setDisplayedCard] = useState<CoachingCard | null>(null)
  const [cardVisible, setCardVisible] = useState(true)
  const cardSwapTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const [isProcessingTranscript, setIsProcessingTranscript] = useState(false)
  const [sessionResumedWarning, setSessionResumedWarning] = useState(false)

  // Transcript
  const [transcript, setTranscript] = useState<TranscriptLine[]>([])
  const transcriptRef = useRef<HTMLDivElement>(null)
  const transcriptBottomRef = useRef<HTMLDivElement>(null)
  const lastChunkTimeRef = useRef<Record<string, number>>({})

  // Call timer
  useEffect(() => {
    if (appState !== 'live' || !callStartTime) return
    const interval = setInterval(() => {
      setCallDuration(Math.floor((Date.now() - callStartTime.getTime()) / 1000))
    }, 1000)
    return () => clearInterval(interval)
  }, [appState, callStartTime])

  // Fade-swap coaching card when a new one arrives
  useEffect(() => {
    const latest = coachingCards[coachingCards.length - 1]
    if (!latest) return
    if (cardSwapTimerRef.current) clearTimeout(cardSwapTimerRef.current)
    setCardVisible(false)
    cardSwapTimerRef.current = setTimeout(() => {
      setDisplayedCard(latest)
      setCardVisible(true)
    }, 100)
    return () => {
      if (cardSwapTimerRef.current) clearTimeout(cardSwapTimerRef.current)
    }
  }, [coachingCards]) // eslint-disable-line react-hooks/exhaustive-deps

  // Auto-scroll transcript — use sentinel element so scroll fires after DOM paint
  useEffect(() => {
    transcriptBottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [transcript])

  // ─── Audio Capture ───────────────────────────────────────────────────────────

  const stopMicCapture = useCallback(() => {
    stopAudioRef.current?.()
    stopAudioRef.current = null
    audioStreamRef.current?.getTracks().forEach(t => t.stop())
    audioStreamRef.current = null
    setMicActive(false)
  }, [])

  const stopCallerCapture = useCallback(() => {
    stopCallerAudioRef.current?.()
    stopCallerAudioRef.current = null
    callerAudioStreamRef.current?.getTracks().forEach(t => t.stop())
    callerAudioStreamRef.current = null
    setCallerMicActive(false)
  }, [])

  const startCallerAudioCapture = useCallback((callId: string) => {
    setCallerMicError(null)

    // getDisplayMedia MUST be called first — any calls before it (even sync ones like stopCallerCapture)
    // can exhaust Chrome's transient user activation, causing the dialog to silently not appear.
    // video: true required on Chrome/Mac — we drop the video tracks immediately
    navigator.mediaDevices.getDisplayMedia({ audio: true, video: true })
      .then(stream => {
        stopCallerCapture() // stop any previous capture now that we have the new stream
        stream.getVideoTracks().forEach(t => t.stop())
        const audioTracks = stream.getAudioTracks()
        if (audioTracks.length === 0) {
          setCallerMicError('No audio captured — make sure to check "Share audio" in the dialog.')
          stream.getTracks().forEach(t => t.stop())
          return
        }

        callerAudioStreamRef.current = stream
        setCallerMicActive(true)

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
          // Do NOT connect to audioContext.destination — would echo caller audio back to speakers

          // Handle user stopping the share via browser UI
          audioTracks[0].addEventListener('ended', () => {
            setCallerMicActive(false)
            stopCallerAudioRef.current = null
          })

          stopCallerAudioRef.current = () => {
            active = false
            workletNode.disconnect()
            source.disconnect()
            audioContext.close()
          }
        }).catch(() => {
          setCallerMicError('Audio processor failed to load.')
          audioContext.close()
        })
      })
      .catch(() => {
        setCallerMicError('Audio sharing cancelled.')
      })
  }, [stopCallerCapture])

  const startMicCapture = useCallback((callId: string) => {
    currentCallIdRef.current = callId
    stopMicCapture()
    setMicError(null)

    navigator.mediaDevices.getUserMedia({
        // sampleRate + channelCount at track level ensures browser AEC runs at
        // 24kHz mono — same rate as the AudioContext — so echo cancellation
        // isn't weakened by a post-capture resample step.
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
          sampleRate: 24000,
        },
        video: false,
      })
      .then(stream => {
        audioStreamRef.current = stream
        setMicActive(true)

        const audioContext = new AudioContext({ sampleRate: 24000 })
        Promise.all([audioContext.resume(), audioContext.audioWorklet.addModule('/pcm-processor.js')]).then(() => {
          const source = audioContext.createMediaStreamSource(stream)
          const workletNode = new AudioWorkletNode(audioContext, 'pcm-processor')
          let active = true
          // Batch 100ms of audio (2400 samples @ 24kHz) before sending — sending 128-sample
          // chunks individually (~190 msg/sec) overwhelms the connection and degrades Whisper quality.
          // 100ms halves first-word latency vs 200ms while keeping message rate at ~10/sec (well under the limit).
          const BATCH_SAMPLES = 2400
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
              type: 'audio_stream',
              call_id: currentCallIdRef.current,
              audio: btoa(binary),
            }))
          }

          source.connect(workletNode)
          // Do NOT connect to audioContext.destination — would play mic back through speakers,
          // causing the caller's voice to be re-captured by the mic and mixed into the agent
          // audio stream sent to OpenAI, which destroys transcription quality.

          stopAudioRef.current = () => {
            active = false
            workletNode.disconnect()
            source.disconnect()
            audioContext.close()
          }
        }).catch(err => {
          console.error('[LiveCoach] AudioWorklet load failed:', err)
          setMicError('Audio processor failed to load — please refresh.')
          audioContext.close()
        })
      })
      .catch(err => {
        console.warn('[LiveCoach] Mic access denied:', err)
        setMicError('Mic blocked — click the lock icon in the address bar to allow microphone access.')
      })
  }, [stopMicCapture])

  // ─── Caller audio capture (called from both interception strategies) ──────────

  // ─── WebSocket ──────────────────────────────────────────────────────────────

  const connect = useCallback(() => {
    const token = authApi.getToken()
    if (!token) return

    const _viteDevPorts = ['5173', '5174', '5175', '5176', '3000', '3001', '3002']
    const wsBase = import.meta.env.VITE_WS_BASE_URL ||
      (import.meta.env.VITE_API_URL
        ? import.meta.env.VITE_API_URL.replace(/^https/, 'wss').replace(/^http/, 'ws')
        : (() => {
            const { protocol, hostname, port } = window.location
            const wsProtocol = protocol === 'https:' ? 'wss:' : 'ws:'
            const backendPort = _viteDevPorts.includes(port) ? '8000' : port
            return `${wsProtocol}//${hostname}${backendPort ? `:${backendPort}` : ''}`
          })())

    // Token is NOT in the URL — sent as the first message after connection to prevent
    // JWT exposure in nginx access logs and CloudWatch.
    const url = `${wsBase}/live-coach/ws`

    try {
      const ws = new WebSocket(url)
      wsRef.current = ws

      ws.onopen = () => {
        // Send auth as first message before any other traffic
        ws.send(JSON.stringify({ type: 'auth', token }))
        setWsConnected(true)
        reconnectAttempts.current = 0
      }

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data)
          handleServerMessageRef.current?.(msg)
        } catch {
          // ignore
        }
      }

      ws.onclose = () => {
        setWsConnected(false)
        wsRef.current = null
        stopMicCapture()
        scheduleReconnect()
      }

      ws.onerror = () => {
        ws.close()
      }
    } catch {
      scheduleReconnect()
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const scheduleReconnect = useCallback(() => {
    const delay = Math.min(1000 * 2 ** Math.min(reconnectAttempts.current, 8), 30000)
    reconnectAttempts.current += 1
    reconnectTimer.current = setTimeout(() => connect(), delay)
  }, [connect])

  // Heartbeat ping
  useEffect(() => {
    const interval = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'ping' }))
      }
    }, 25000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    connect()
    return () => {
      reconnectTimer.current && clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
    }
  }, [connect])

  // Pre-grant mic permission on page load so no dialog interrupts a live call
  useEffect(() => {
    navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1, sampleRate: 24000 },
      video: false,
    })
      .then(stream => {
        stream.getTracks().forEach(t => t.stop())
        setMicError(null)
      })
      .catch(err => {
        console.warn('[LiveCoach] Mic pre-grant failed:', err)
        setMicError('Mic access required. Click the lock icon in the address bar → allow Microphone, then refresh.')
      })
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // ─── Message Handler ────────────────────────────────────────────────────────

  const handleServerMessage = (msg: Record<string, unknown>) => {
    console.log('[LiveCoach] WS message received:', msg.type, msg)
    const type = msg.type as string

    if (type === 'connected') {
      setCtmAgentResolved(msg.ctm_agent_resolved as boolean)
    }

    if (type === 'call_started') {
      const callId = msg.ctm_call_id as string
      const callerNumber = msg.caller_number as string

      // Ignore stale call_started for a call we just ended. Happens when request_status
      // races with the backend's call-end cleanup — the ended call is still in _active_calls
      // on the backend and gets re-sent, bouncing the UI back to live state.
      if (recentlyEndedCallIdRef.current === callId) {
        console.log(`[LiveCoach] Ignoring call_started for recently ended call ${callId}`)
        return
      }

      // Dedup: ref is set synchronously on first call_started, so any duplicate
      // (from both webhook + poller firing, or WS reconnect catch-up) is caught here
      // before appState has re-rendered to 'live'. Never wipe an in-progress transcript.
      if (currentCallIdRef.current === callId) {
        if (appState === 'live') startMicCapture(callId)
        return
      }

      currentCallIdRef.current = callId
      setCurrentLead((msg.lead as LeadInfo) || { name: 'Unknown Caller', phone: callerNumber })
      setCallStartTime(msg.started_at ? new Date((msg.started_at as string).replace(/Z?$/, 'Z')) : new Date())
      setCallDuration(0)
      setCoachingCards([])
      setDisplayedCard(null)
      setCardVisible(true)
      setTranscript([])
      setIsProcessingTranscript(false)
      setIsTestCall(!!(msg.test_mode))
      setRealtimeError(null)
      setRealtimeConnected(false)
      setAppState('live')
      startMicCapture(callId)
    }

    if (type === 'call_ended') {
      if (currentCallIdRef.current && msg.ctm_call_id !== currentCallIdRef.current) {
        console.log(`[LiveCoach] Ignoring call_ended for ${msg.ctm_call_id} — current call is ${currentCallIdRef.current}`)
        return
      }
      recentlyEndedCallIdRef.current = currentCallIdRef.current
      setEndedDuration(msg.duration_seconds as number || callDuration)
      setAppState('ended')
      stopMicCapture()
      stopCallerCapture()
    }

    if (type === 'realtime_status') {
      const status = msg.status as string
      if (status === 'connected') {
        setRealtimeConnected(true)
        setRealtimeError(null)
      } else if (status === 'error') {
        setRealtimeConnected(false)
        setRealtimeError(msg.error as string || 'OpenAI transcription unavailable')
      }
    }

    if (type === 'session_resumed') {
      setSessionResumedWarning(true)
      // Auto-dismiss after 8s — it's informational, not an error
      setTimeout(() => setSessionResumedWarning(false), 8000)
    }

    if (type === 'processing_transcript') {
      setIsProcessingTranscript(true)
    }

    if (type === 'transcript_ready') {
      setIsProcessingTranscript(false)
      const segs = (msg.segments as Array<{ speaker: string; speaker_name?: string; text: string }>) || []
      const lines: TranscriptLine[] = segs.map((s, i) => ({
        id: `post-${i}`,
        speaker: s.speaker,
        text: s.speaker_name ? `${s.speaker_name}: ${s.text}` : s.text,
        timestamp: new Date().toISOString(),
      }))
      setTranscript(lines)
    }

    // Streaming partial transcript — update the existing partial for this speaker in-place.
    // Scan backwards rather than only checking the last line: during crosstalk both speakers
    // produce deltas concurrently, so partial-agent and partial-caller interleave and the
    // target partial is often not the last entry.
    if (type === 'transcript_delta') {
      const speaker = msg.speaker as string
      // Ignore stale deltas that arrive after a chunk has already committed for this speaker
      if (Date.now() - (lastChunkTimeRef.current[speaker] || 0) < 2000) return
      const partialId = `partial-${speaker}`
      setTranscript(prev => {
        let idx = -1
        for (let i = prev.length - 1; i >= 0; i--) {
          if (prev[i].id === partialId) { idx = i; break }
        }
        if (idx !== -1) {
          const updated = [...prev]
          updated[idx] = { ...updated[idx], text: msg.text as string }
          return updated
        }
        return [...prev.slice(-199), {
          id: partialId,
          speaker,
          text: msg.text as string,
          timestamp: msg.timestamp as string,
        }]
      })
    }

    if (type === 'transcript_chunk') {
      const speaker = msg.speaker as string
      const partialId = `partial-${speaker}`
      const speakerName = msg.speaker_name as string | undefined
      const finalLine: TranscriptLine = {
        id: `${Date.now()}-${Math.random()}`,
        speaker,
        text: speakerName ? `${speakerName}: ${msg.text as string}` : msg.text as string,
        timestamp: msg.timestamp as string,
      }
      // Record when this chunk fired so stale deltas can be suppressed
      lastChunkTimeRef.current[speaker] = Date.now()
      // Replace the partial delta line (if present) with the finalized transcript line.
      // Also dedup: if the last committed line for this speaker has identical text, drop it —
      // OpenAI occasionally fires completed twice for the same turn.
      setTranscript(prev => {
        const withoutPartial = prev.filter(l => l.id !== partialId)
        // Find the last committed (non-partial) line for this speaker
        let lastSameIdx = -1
        for (let i = withoutPartial.length - 1; i >= 0; i--) {
          if (withoutPartial[i].speaker === speaker && !withoutPartial[i].id.startsWith('partial-')) {
            lastSameIdx = i
            break
          }
        }
        if (lastSameIdx !== -1) {
          const lastSame = withoutPartial[lastSameIdx]
          // Exact dedup: same text (OpenAI double-fire of completed event)
          if (lastSame.text === finalLine.text) return withoutPartial
          // VAD fragmentation: OpenAI re-transcribes the same audio with more context,
          // producing a longer version that starts with the previous committed line.
          // Replace in-place so the transcript doesn't stutter/duplicate.
          const prevClean = lastSame.text.replace(/[.!?,]$/, '').trim()
          if (
            prevClean.length >= 20 &&
            finalLine.text.startsWith(prevClean) &&
            finalLine.text.length > lastSame.text.length
          ) {
            const updated = [...withoutPartial]
            updated[lastSameIdx] = { ...finalLine, id: lastSame.id }
            return updated.slice(-199)
          }
        }
        return [...withoutPartial.slice(-199), finalLine]
      })
    }

    if (type === 'coaching_suggestion') {
      const { label, color } = parseLabel(msg.suggestion as string)
      const card: CoachingCard = {
        id: `${Date.now()}-${Math.random()}`,
        suggestion: msg.suggestion as string,
        trigger_text: msg.trigger_text as string,
        speaker: msg.speaker as string,
        timestamp: msg.timestamp as string,
        label,
        color,
      }
      setCoachingCards(prev => {
        const last = prev[prev.length - 1]
        if (last && last.suggestion === card.suggestion) return prev
        return [...prev.slice(-19), card]
      })
    }
  }

  handleServerMessageRef.current = handleServerMessage

  // ─── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className="h-screen bg-gray-950 text-white flex flex-col overflow-hidden">

      {/* Header */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-gray-800 bg-gray-900">
        <div className="flex items-center gap-4">
          <button
            onClick={() => navigate('/home')}
            className="text-gray-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <Brain className="w-5 h-5 text-cyan-400" />
            <span className="font-semibold text-lg">Live Call Coach</span>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div className={`flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full ${
            wsConnected
              ? 'bg-green-500/10 text-green-400 border border-green-500/30'
              : 'bg-red-500/10 text-red-400 border border-red-500/30'
          }`}>
            {wsConnected ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
            {wsConnected ? 'Connected' : 'Reconnecting...'}
          </div>
          {appState === 'live' && (
            <div className="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full bg-red-500/10 text-red-400 border border-red-500/30">
              <span className="w-2 h-2 rounded-full bg-red-500 animate-pulse" />
              LIVE · {formatDuration(callDuration)}
            </div>
          )}
        </div>
      </div>

      {/* ── IDLE STATE ─────────────────────────────────────────────────────── */}
      {appState === 'idle' && (
        <div className="flex-1 flex flex-col items-center justify-center gap-5 text-center px-4">
          <div className="relative">
            <div className="w-20 h-20 rounded-full bg-gray-800 flex items-center justify-center">
              <Phone className="w-9 h-9 text-gray-500" />
            </div>
            <span className="absolute inset-0 rounded-full border-2 border-cyan-500/30 animate-ping" />
          </div>
          <div>
            <h2 className="text-2xl font-semibold text-gray-200 mb-1">Waiting for a call...</h2>
            <p className="text-gray-500 text-sm max-w-sm">
              Use the phone widget below to take calls. Claude will appear here with real-time coaching as you talk.
            </p>
          </div>

          {/* Readiness checklist */}
          <div className="flex flex-col gap-2 w-full max-w-xs text-sm">
            <div className={`flex items-center gap-2.5 px-3 py-2 rounded-lg border ${
              !micError
                ? 'bg-green-500/10 text-green-400 border-green-500/30'
                : 'bg-red-500/10 text-red-400 border-red-500/30'
            }`}>
              <Mic className="w-4 h-4 shrink-0" />
              <span>{!micError ? 'Microphone ready' : micError}</span>
            </div>
            <div className={`flex items-center gap-2.5 px-3 py-2 rounded-lg border ${
              wsConnected
                ? 'bg-green-500/10 text-green-400 border-green-500/30'
                : 'bg-yellow-500/10 text-yellow-400 border-yellow-500/30'
            }`}>
              {wsConnected ? <Wifi className="w-4 h-4 shrink-0" /> : <WifiOff className="w-4 h-4 shrink-0" />}
              <span>{wsConnected ? 'Coaching server connected' : 'Connecting to server...'}</span>
            </div>
            {wsConnected && ctmAgentResolved !== null && (
              <div className={`flex items-center gap-2.5 px-3 py-2 rounded-lg border ${
                ctmAgentResolved
                  ? 'bg-green-500/10 text-green-400 border-green-500/30'
                  : 'bg-red-500/10 text-red-400 border-red-500/30'
              }`}>
                <Phone className="w-4 h-4 shrink-0" />
                <span>
                  {ctmAgentResolved
                    ? 'CTM agent linked · calls will be auto-detected'
                    : 'CTM email mismatch — call detection disabled. Contact your admin.'
                  }
                </span>
              </div>
            )}
          </div>

          {wsConnected && ctmAgentResolved && (
            <div className="flex flex-col items-center gap-1.5">
              <p className="text-xs text-gray-600">Need to test transcription?</p>
              <button
                onClick={() => wsRef.current?.send(JSON.stringify({ type: 'manual_call_start', caller_number: '' }))}
                className="text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-400 border border-gray-700 hover:bg-gray-700 hover:text-gray-200 transition-colors"
              >
                Start test call
              </button>
            </div>
          )}
        </div>
      )}

      {/* ── LIVE STATE ─────────────────────────────────────────────────────── */}
      {appState === 'live' && (
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Lead info row + system status pills */}
          <div className="flex items-center gap-4 px-6 py-3 border-b border-gray-800 bg-gray-900/50">
            <div className="w-9 h-9 rounded-full bg-cyan-500/20 flex items-center justify-center shrink-0">
              <User className="w-4 h-4 text-cyan-400" />
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-white">{currentLead?.name || 'Unknown Caller'}</span>
                {currentLead?.status && (
                  <span className="text-xs px-2 py-0.5 rounded-full bg-blue-500/20 text-blue-300 border border-blue-500/30">
                    {currentLead.status}
                  </span>
                )}
                {isTestCall && (
                  <span className="text-xs px-1.5 py-0.5 rounded bg-yellow-500/20 text-yellow-400 border border-yellow-500/30">TEST</span>
                )}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-0.5 mt-0.5 text-xs text-gray-400">
                {currentLead?.phone && <span>{currentLead.phone}</span>}
                {currentLead?.insurance && <span>Insurance: <span className="text-gray-300">{currentLead.insurance}</span></span>}
                {currentLead?.state && <span>State: <span className="text-gray-300">{currentLead.state}</span></span>}
                {currentLead?.source && <span>Source: <span className="text-gray-300">{currentLead.source}</span></span>}
                {currentLead?.campaign && <span>Campaign: <span className="text-gray-300">{currentLead.campaign}</span></span>}
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              {/* System status pills */}
              <div className="flex items-center gap-1.5 text-xs">
                <span className={`flex items-center gap-1 px-2 py-1 rounded-md border ${
                  micActive
                    ? 'bg-red-500/10 text-red-400 border-red-500/30'
                    : 'bg-gray-800 text-gray-500 border-gray-700'
                }`}>
                  <span className={`w-1.5 h-1.5 rounded-full ${micActive ? 'bg-red-400 animate-pulse' : 'bg-gray-600'}`} />
                  Mic
                </span>
                <span className={`flex items-center gap-1 px-2 py-1 rounded-md border ${
                  realtimeConnected
                    ? 'bg-cyan-500/10 text-cyan-400 border-cyan-500/30'
                    : realtimeError
                      ? 'bg-orange-500/10 text-orange-400 border-orange-500/30'
                      : 'bg-gray-800 text-gray-500 border-gray-700'
                }`}>
                  <span className={`w-1.5 h-1.5 rounded-full ${
                    realtimeConnected ? 'bg-cyan-400 animate-pulse' : realtimeError ? 'bg-orange-400' : 'bg-gray-600'
                  }`} />
                  AI
                </span>
                <span className={`flex items-center gap-1 px-2 py-1 rounded-md border ${
                  callerMicActive
                    ? 'bg-green-500/10 text-green-400 border-green-500/30'
                    : 'bg-gray-800 text-gray-500 border-gray-700'
                }`}>
                  <span className={`w-1.5 h-1.5 rounded-full ${callerMicActive ? 'bg-green-400 animate-pulse' : 'bg-gray-600'}`} />
                  Caller
                </span>
              </div>
              <div className="flex items-center gap-1.5 text-gray-400">
                <Clock className="w-3.5 h-3.5" />
                <span className="font-mono text-white text-sm">{formatDuration(callDuration)}</span>
              </div>
              <button
                onClick={() => {
                  const callId = currentCallIdRef.current
                  if (callId) wsRef.current?.send(JSON.stringify({ type: 'end_call', call_id: callId }))
                }}
                className="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg bg-red-600/20 hover:bg-red-600/40 text-red-400 border border-red-500/40 transition-colors"
                title={isTestCall ? 'End test call' : 'End coaching session for this call'}
              >
                <PhoneOff className="w-3.5 h-3.5" />
                {isTestCall ? 'End test' : 'Hang up'}
              </button>
            </div>
          </div>

          {/* Error banners */}
          {micError && (
            <div className="flex items-center gap-2 px-6 py-2 bg-red-900/40 border-b border-red-500/30 text-red-300 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              {micError}
            </div>
          )}
          {realtimeError && (
            <div className="flex items-center gap-2 px-6 py-2 bg-orange-900/40 border-b border-orange-500/30 text-orange-300 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              Transcription error: {realtimeError} — transcript unavailable for this call
            </div>
          )}
          {sessionResumedWarning && (
            <div className="flex items-center gap-2 px-6 py-2 bg-yellow-900/40 border-b border-yellow-500/30 text-yellow-300 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              Coaching session resumed — some audio may have been missed during the server transition
            </div>
          )}

          {/* Main panels */}
          <div className="flex-1 flex overflow-hidden">

            {/* Left — Coaching */}
            <div className="flex-1 flex flex-col border-r border-gray-800 min-w-0 overflow-hidden">
              <div className="px-4 py-2 border-b border-gray-800 flex items-center gap-2 shrink-0">
                <Brain className="w-4 h-4 text-cyan-400" />
                <span className="text-sm font-medium text-gray-300">AI Coaching</span>
                {isProcessingTranscript && (
                  <span className="ml-auto text-xs text-cyan-400 flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-cyan-400 animate-pulse" />
                    Processing...
                  </span>
                )}
              </div>

              <div className="flex-1 flex flex-col overflow-hidden p-4 gap-4">
                {/* Latest card — prominent */}
                {displayedCard ? (
                  <CoachingCardDisplay card={displayedCard} visible={cardVisible} />
                ) : (
                  <div className="flex flex-col items-center justify-center text-center text-gray-600 gap-2 py-10">
                    <Mic className="w-7 h-7" />
                    <p className="text-sm">Listening to the conversation...</p>
                  </div>
                )}

                {/* History — compact scrollable list */}
                {coachingCards.length > 1 && (
                  <div className="flex flex-col gap-1.5 overflow-y-auto min-h-0">
                    <p className="text-xs text-gray-600 uppercase tracking-wider shrink-0">Earlier tips</p>
                    {[...coachingCards].reverse().slice(1).map(card => {
                      const { label, color, body } = parseLabel(card.suggestion)
                      return (
                        <div key={card.id} className={`rounded-lg border px-3 py-2 text-xs opacity-60 ${color}`}>
                          {label && <span className="font-bold mr-1.5">{label.replace(/\[|\]/g, '')}</span>}
                          {body || card.suggestion}
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Right — Live transcript */}
            <div className="w-[420px] flex flex-col shrink-0">
              <div className="px-4 py-2 border-b border-gray-800 flex items-center gap-2 shrink-0">
                <Mic className={`w-4 h-4 ${micActive ? 'text-red-400' : 'text-gray-400'}`} />
                <span className="text-sm font-medium text-gray-300">Live Transcript</span>
                {!callerMicActive ? (
                  <button
                    onClick={() => startCallerAudioCapture(currentCallIdRef.current!)}
                    className="ml-auto flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-lg bg-cyan-600/20 hover:bg-cyan-600/30 text-cyan-400 border border-cyan-500/30 transition-colors"
                    title="Share system audio to capture the caller's voice"
                  >
                    <Headphones className="w-3.5 h-3.5" />
                    Add caller audio
                  </button>
                ) : (
                  <span className="ml-auto text-xs text-green-400 flex items-center gap-1">
                    <span className="w-1.5 h-1.5 rounded-full bg-green-400 animate-pulse" />
                    Both channels live
                  </span>
                )}
              </div>
              {callerMicError && (
                <div className="px-3 py-1.5 bg-yellow-900/40 border-b border-yellow-500/30 text-yellow-300 text-xs flex items-center gap-1.5 shrink-0">
                  <AlertCircle className="w-3 h-3 shrink-0" />
                  {callerMicError}
                </div>
              )}

              <div ref={transcriptRef} className="flex-1 overflow-y-auto p-3 space-y-3">
                {transcript.length === 0 ? (
                  <p className="text-center mt-4 text-xs text-gray-600">Listening to conversation...</p>
                ) : (
                  transcript.map(line => {
                    const isCaller = line.speaker === 'caller' || line.speaker === 'unknown'
                    const isPartial = line.id.startsWith('partial-')
                    return (
                      <div key={line.id} className={`flex flex-col ${isCaller ? 'items-start' : 'items-end'}`}>
                        <span className={`text-xs font-medium mb-1 ${isCaller ? 'text-cyan-400' : 'text-violet-400'}`}>
                          {isCaller ? 'Patient' : 'Rep'}
                        </span>
                        <div className={`max-w-[88%] px-3 py-2 rounded-xl text-sm leading-relaxed ${
                          isCaller
                            ? 'bg-cyan-950 border border-cyan-800/50 text-cyan-50'
                            : 'bg-violet-950 border border-violet-800/50 text-violet-50'
                        } ${isPartial ? 'opacity-60 italic' : ''}`}>
                          {line.text}
                          {isPartial && <span className="inline-block w-1 h-3.5 ml-1 bg-current animate-pulse align-middle" />}
                        </div>
                      </div>
                    )
                  })
                )}
                <div ref={transcriptBottomRef} />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ── ENDED STATE ────────────────────────────────────────────────────── */}
      {appState === 'ended' && (
        <div className="flex-1 flex flex-col items-center justify-center gap-6 text-center px-4">
          <div className="w-20 h-20 rounded-full bg-gray-800 flex items-center justify-center">
            <PhoneOff className="w-9 h-9 text-gray-500" />
          </div>
          <div>
            <h2 className="text-2xl font-semibold text-gray-200 mb-1">Call Ended</h2>
            {isProcessingTranscript ? (
              <p className="text-cyan-400 text-sm flex items-center gap-2 justify-center">
                <span className="w-2 h-2 rounded-full bg-cyan-400 animate-pulse" />
                Transcribing call — coaching card coming shortly...
              </p>
            ) : (
              <p className="text-gray-500 text-sm">
                Duration: {formatDuration(endedDuration)} · {coachingCards.length} coaching tips · {transcript.length} transcript lines
              </p>
            )}
          </div>

          {coachingCards.length > 0 && (
            <div className="w-full max-w-lg text-left space-y-2 max-h-64 overflow-y-auto">
              <p className="text-xs text-gray-500 uppercase tracking-wider mb-3">Session recap</p>
              {coachingCards.map(card => {
                const { label, color, body } = parseLabel(card.suggestion)
                return (
                  <div key={card.id} className={`rounded-lg border px-3 py-2 text-xs ${color}`}>
                    {label && <span className="font-bold mr-2">{label.replace(/\[|\]/g, '')}</span>}
                    {body || card.suggestion}
                  </div>
                )
              })}
            </div>
          )}

          <button
            onClick={() => {
              currentCallIdRef.current = null
              setAppState('idle')
              setCurrentLead(null)
              setCoachingCards([])
              setDisplayedCard(null)
              setTranscript([])
              setCallDuration(0)
              stopCallerCapture()
              setCallerMicError(null)
              // Ask backend if a new call is already active — handles race where
              // call_started fired while rep was on the ended screen.
              // Clear recentlyEndedCallIdRef after 5s so a genuinely new call on
              // the same CTM id (rare) won't be silently blocked.
              if (wsRef.current?.readyState === WebSocket.OPEN) {
                wsRef.current.send(JSON.stringify({ type: 'request_status' }))
              }
              setTimeout(() => { recentlyEndedCallIdRef.current = null }, 5000)
            }}
            className="mt-2 px-6 py-2.5 bg-cyan-600 hover:bg-cyan-500 text-white rounded-lg text-sm font-medium transition-colors"
          >
            Ready for next call
          </button>
        </div>
      )}

    </div>
  )
}

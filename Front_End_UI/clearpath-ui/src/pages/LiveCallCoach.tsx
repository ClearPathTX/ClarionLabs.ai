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
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${m}:${s.toString().padStart(2, '0')}`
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

  // Audio capture — caller (system audio via getDisplayMedia)
  const callerAudioStreamRef = useRef<MediaStream | null>(null)
  const stopCallerAudioRef = useRef<(() => void) | null>(null)
  const [callerMicActive, setCallerMicActive] = useState(false)
  const [callerMicError, setCallerMicError] = useState<string | null>(null)

  // Connection diagnostics (from 'connected' event)
  const [ctmAgentResolved, setCtmAgentResolved] = useState<boolean | null>(null)
  const [pollingMode, setPollingMode] = useState<string | null>(null)

  // App state
  const [appState, setAppState] = useState<AppState>('idle')
  const [, setCurrentCallId] = useState<string | null>(null)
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

  // Transcript
  const [transcript, setTranscript] = useState<TranscriptLine[]>([])
  const transcriptRef = useRef<HTMLDivElement>(null)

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
    }, 300)
    return () => {
      if (cardSwapTimerRef.current) clearTimeout(cardSwapTimerRef.current)
    }
  }, [coachingCards]) // eslint-disable-line react-hooks/exhaustive-deps

  // Auto-scroll transcript
  useEffect(() => {
    if (transcriptRef.current) {
      transcriptRef.current.scrollTop = transcriptRef.current.scrollHeight
    }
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
          const BATCH_SAMPLES = 4800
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

    navigator.mediaDevices.getUserMedia({ audio: true, video: false })
      .then(stream => {
        audioStreamRef.current = stream
        setMicActive(true)

        const audioContext = new AudioContext({ sampleRate: 24000 })
        Promise.all([audioContext.resume(), audioContext.audioWorklet.addModule('/pcm-processor.js')]).then(() => {
          const source = audioContext.createMediaStreamSource(stream)
          const workletNode = new AudioWorkletNode(audioContext, 'pcm-processor')
          let active = true
          // Batch 200ms of audio (4800 samples @ 24kHz) before sending — sending 128-sample
          // chunks individually (~190 msg/sec) overwhelms the connection and degrades Whisper quality
          const BATCH_SAMPLES = 4800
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
          workletNode.connect(audioContext.destination)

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

    const wsBase = import.meta.env.VITE_WS_BASE_URL ||
      (import.meta.env.VITE_API_URL
        ? import.meta.env.VITE_API_URL.replace(/^https/, 'wss').replace(/^http/, 'ws')
        : window.location.origin.replace(/^http/, 'ws').replace(':5173', ':8000'))

    const url = `${wsBase}/live-coach/ws?token=${token}`

    try {
      const ws = new WebSocket(url)
      wsRef.current = ws

      ws.onopen = () => {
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
    navigator.mediaDevices.getUserMedia({ audio: true, video: false })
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
      setPollingMode(msg.polling_mode as string)
    }

    if (type === 'call_started') {
      const callId = msg.ctm_call_id as string
      const callerNumber = msg.caller_number as string
      currentCallIdRef.current = callId
      setCurrentCallId(callId)
      setCurrentLead((msg.lead as LeadInfo) || { name: 'Unknown Caller', phone: callerNumber })
      setCallStartTime(new Date())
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

    // Streaming partial transcript — update the last line for this speaker in-place
    if (type === 'transcript_delta') {
      const speaker = msg.speaker as string
      const partialId = `partial-${speaker}`
      setTranscript(prev => {
        const last = prev[prev.length - 1]
        if (last && last.id === partialId) {
          return [...prev.slice(0, -1), { ...last, text: msg.text as string }]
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
      // Replace the partial delta line (if present) with the finalized transcript line
      setTranscript(prev => {
        const withoutPartial = prev.filter(l => l.id !== partialId)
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
      setCoachingCards(prev => [...prev.slice(-19), card])
    }
  }

  handleServerMessageRef.current = handleServerMessage

  // ─── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className="min-h-screen bg-gray-950 text-white flex flex-col">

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
          {/* WS connection status */}
          <div className={`flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full ${
            wsConnected
              ? 'bg-green-500/10 text-green-400 border border-green-500/30'
              : 'bg-red-500/10 text-red-400 border border-red-500/30'
          }`}>
            {wsConnected ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
            {wsConnected ? 'Connected' : 'Reconnecting...'}
          </div>

          {/* Call status badge */}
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
        <div className="flex-1 flex flex-col items-center justify-center gap-6 text-center px-4">
          <div className="relative">
            <div className="w-24 h-24 rounded-full bg-gray-800 flex items-center justify-center">
              <Phone className="w-10 h-10 text-gray-500" />
            </div>
            <span className="absolute inset-0 rounded-full border-2 border-cyan-500/30 animate-ping" />
          </div>
          <div>
            <h2 className="text-2xl font-semibold text-gray-200 mb-2">Waiting for a call...</h2>
            <p className="text-gray-500 max-w-sm">
              Use the phone widget below to take calls. Claude will appear here with real-time coaching as you talk.
            </p>
          </div>

          {/* Connection diagnostics — shown once WS connects */}
          {wsConnected && ctmAgentResolved !== null && (
            <div className="flex flex-col gap-2 text-sm">
              <div className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border ${
                ctmAgentResolved
                  ? 'bg-green-500/10 text-green-400 border-green-500/30'
                  : 'bg-yellow-500/10 text-yellow-400 border-yellow-500/30'
              }`}>
                <span>{ctmAgentResolved ? '✓' : '⚠'}</span>
                {ctmAgentResolved
                  ? `CTM agent linked · ${pollingMode === 'targeted' ? 'targeted polling' : 'polling active'}`
                  : 'CTM agent not matched — using account-wide polling (calls will still be detected)'
                }
              </div>
            </div>
          )}

          {!wsConnected && (
            <div className="flex items-center gap-2 text-yellow-400 text-sm bg-yellow-400/10 px-4 py-2 rounded-lg border border-yellow-400/20">
              <AlertCircle className="w-4 h-4 shrink-0" />
              Connecting to coaching server...
            </div>
          )}
          {micError && (
            <div className="flex items-center gap-2 text-red-400 text-sm bg-red-400/10 px-4 py-2 rounded-lg border border-red-400/20">
              <AlertCircle className="w-4 h-4 shrink-0" />
              {micError}
            </div>
          )}

          {/* Test mode — validate the transcript pipeline without a live CTM call */}
          {wsConnected && (
            <div className="mt-2 flex flex-col items-center gap-2">
              <p className="text-xs text-gray-600">Need to test transcription?</p>
              <button
                onClick={() => {
                  wsRef.current?.send(JSON.stringify({ type: 'manual_call_start', caller_number: '' }))
                }}
                className="text-xs px-3 py-1.5 rounded-lg bg-gray-800 text-gray-400 border border-gray-700 hover:bg-gray-700 hover:text-gray-200 transition-colors"
              >
                Start test call (mic only)
              </button>
            </div>
          )}
        </div>
      )}

      {/* ── LIVE STATE ─────────────────────────────────────────────────────── */}
      {appState === 'live' && (
        <div className="flex-1 flex flex-col overflow-hidden">
          {/* Top row: Lead info + timer */}
          <div className="flex items-start gap-4 px-6 py-4 border-b border-gray-800 bg-gray-900/50">
            <div className="w-10 h-10 rounded-full bg-cyan-500/20 flex items-center justify-center shrink-0">
              <User className="w-5 h-5 text-cyan-400" />
            </div>
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-white">
                  {currentLead?.name || 'Unknown Caller'}
                </span>
                {currentLead?.status && (
                  <span className="text-xs px-2 py-0.5 rounded-full bg-blue-500/20 text-blue-300 border border-blue-500/30">
                    {currentLead.status}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 mt-1 text-xs text-gray-400">
                {currentLead?.phone && <span>{currentLead.phone}</span>}
                {currentLead?.insurance && <span>Insurance: <span className="text-gray-300">{currentLead.insurance}</span></span>}
                {currentLead?.state && <span>State: <span className="text-gray-300">{currentLead.state}</span></span>}
                {currentLead?.source && <span>Source: <span className="text-gray-300">{currentLead.source}</span></span>}
                {currentLead?.campaign && <span>Campaign: <span className="text-gray-300">{currentLead.campaign}</span></span>}
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              {isTestCall && (
                <button
                  onClick={() => {
                    const callId = currentCallIdRef.current
                    if (callId) {
                      wsRef.current?.send(JSON.stringify({ type: 'manual_call_end', call_id: callId }))
                    }
                  }}
                  className="text-xs px-2.5 py-1 rounded-lg bg-gray-700 text-gray-300 border border-gray-600 hover:bg-gray-600 transition-colors"
                >
                  End test call
                </button>
              )}
              <div className="flex items-center gap-2 text-sm text-gray-400">
                {isTestCall && (
                  <span className="text-xs px-1.5 py-0.5 rounded bg-yellow-500/20 text-yellow-400 border border-yellow-500/30">TEST</span>
                )}
                <Clock className="w-4 h-4" />
                <span className="font-mono text-white">{formatDuration(callDuration)}</span>
              </div>
            </div>
          </div>

          {/* Mic error banner */}
          {micError && (
            <div className="flex items-center gap-2 px-6 py-2 bg-red-900/40 border-b border-red-500/30 text-red-300 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              {micError}
            </div>
          )}

          {/* Realtime transcription status — only show problems */}
          {realtimeError && (
            <div className="flex items-center gap-2 px-6 py-2 bg-orange-900/40 border-b border-orange-500/30 text-orange-300 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0" />
              Transcription error: {realtimeError} — transcript unavailable for this call
            </div>
          )}

          {/* Main panels */}
          <div className="flex-1 flex overflow-hidden">

            {/* Left — Coaching cards */}
            <div className="flex-1 flex flex-col border-r border-gray-800 min-w-0">
              <div className="px-4 py-2 border-b border-gray-800 flex items-center gap-2">
                <Brain className="w-4 h-4 text-cyan-400" />
                <span className="text-sm font-medium text-gray-300">AI Coaching</span>
                {isProcessingTranscript ? (
                  <span className="ml-auto text-xs text-cyan-400 flex items-center gap-1">
                    <span className="w-2 h-2 rounded-full bg-cyan-400 animate-pulse" />
                    Transcribing...
                  </span>
                ) : (
                  <span className="ml-auto text-xs text-gray-500">{coachingCards.length} suggestions</span>
                )}
              </div>

              <div className="flex-1 flex items-center justify-center p-6">
                {!displayedCard ? (
                  <div className="flex flex-col items-center justify-center text-center text-gray-600 gap-2">
                    <Mic className="w-8 h-8" />
                    <p className="text-sm">Listening to the conversation...</p>
                    <p className="text-xs">Coaching tips will appear as the patient speaks</p>
                  </div>
                ) : (
                  <CoachingCardDisplay card={displayedCard} visible={cardVisible} />
                )}
              </div>
            </div>

            {/* Right — Live transcript */}
            <div className="w-80 flex flex-col shrink-0">
              <div className="px-4 py-2 border-b border-gray-800 flex items-center gap-2">
                <Mic className={`w-4 h-4 ${micActive ? 'text-red-400' : 'text-gray-400'}`} />
                <span className="text-sm font-medium text-gray-300">Live Transcript</span>
                {/* OpenAI Realtime connection status */}
                {realtimeConnected && (
                  <span className="flex items-center gap-1 text-xs text-cyan-500" title="OpenAI transcription active">
                    <span className="w-1.5 h-1.5 rounded-full bg-cyan-500 animate-pulse" />
                    AI
                  </span>
                )}
                {realtimeError && (
                  <span className="text-xs text-orange-400" title={realtimeError}>⚠ AI</span>
                )}
                <div className="ml-auto flex items-center gap-2">
                  {micActive && (
                    <span className="flex items-center gap-1 text-xs text-red-400">
                      <span className="w-1.5 h-1.5 rounded-full bg-red-400 animate-pulse" />
                      Rep
                    </span>
                  )}
                  {callerMicActive ? (
                    <span className="flex items-center gap-1 text-xs text-green-400">
                      <span className="w-1.5 h-1.5 rounded-full bg-green-400 animate-pulse" />
                      Both
                    </span>
                  ) : (
                    <button
                      onClick={() => startCallerAudioCapture(currentCallIdRef.current!)}
                      className="flex items-center gap-1 text-xs px-2 py-0.5 rounded bg-gray-700 hover:bg-gray-600 text-gray-300 hover:text-white transition-colors"
                      title="Share your system audio to capture the caller's voice"
                    >
                      <Headphones className="w-3 h-3" />
                      Caller
                    </button>
                  )}
                  {micError && (
                    <span className="text-xs text-red-400">Mic blocked</span>
                  )}
                </div>
              </div>
              {callerMicError && (
                <div className="px-3 py-1.5 bg-yellow-900/40 border-b border-yellow-500/30 text-yellow-300 text-xs flex items-center gap-1.5">
                  <AlertCircle className="w-3 h-3 shrink-0" />
                  {callerMicError}
                </div>
              )}

              <div
                ref={transcriptRef}
                className="flex-1 overflow-y-auto p-3 space-y-2"
              >
                {transcript.length === 0 ? (
                  <div className="text-center mt-4 space-y-1">
                    <p className="text-xs text-gray-500">Listening to conversation...</p>
                  </div>
                ) : (
                  transcript.map(line => {
                    const isCaller = line.speaker === 'caller' || line.speaker === 'unknown'
                    const isPartial = line.id.startsWith('partial-')
                    return (
                      <div key={line.id} className={`flex flex-col ${isCaller ? 'items-start' : 'items-end'}`}>
                        <span className={`text-xs mb-0.5 ${isCaller ? 'text-cyan-500' : 'text-gray-500'}`}>
                          {isCaller ? 'Patient' : 'Rep'}
                        </span>
                        <div className={`max-w-[90%] px-3 py-2 rounded-xl text-xs leading-relaxed ${
                          isCaller
                            ? 'bg-gray-800 text-gray-200'
                            : 'bg-gray-700 text-gray-300'
                        } ${isPartial ? 'opacity-60 italic' : ''}`}>
                          {line.text}
                          {isPartial && <span className="inline-block w-1 h-3 ml-0.5 bg-current animate-pulse align-middle" />}
                        </div>
                      </div>
                    )
                  })
                )}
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
              setAppState('idle')
              setCurrentCallId(null)
              setCurrentLead(null)
              setCoachingCards([])
              setTranscript([])
              setCallDuration(0)
              stopCallerCapture()
              setCallerMicError(null)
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

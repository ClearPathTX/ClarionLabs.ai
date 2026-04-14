/**
 * TwilioDeviceWidget — Floating softphone indicator for standalone dialer mode.
 *
 * Shows Twilio Device registration status and in-call controls (mute, hangup, timer).
 * Replaces CtmPhoneWidget when DIALER_MODE=standalone.
 */

import { useState } from 'react'
import { Phone, PhoneOff, Mic, MicOff, Wifi, WifiOff } from 'lucide-react'
import { useTwilioDeviceContext } from '../contexts/TwilioDeviceContext'

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${m}:${s.toString().padStart(2, '0')}`
}

export const TwilioDeviceWidget = () => {
  const device = useTwilioDeviceContext()
  const [expanded, setExpanded] = useState(false)

  if (!device) return null

  const { isRegistered, activeCall, isMuted, callDuration, callerPhone, error, toggleMute, disconnectCall } = device

  // Floating button position — bottom-left to match CTM widget area
  return (
    <div style={{ position: 'fixed', bottom: 20, left: 20, zIndex: 9999 }}>
      {/* Expanded panel — shown when call active or user clicks */}
      {expanded && (
        <div
          className="bg-base-100 border border-base-300 rounded-xl shadow-2xl mb-3 p-4"
          style={{ width: 280 }}
        >
          {/* Header */}
          <div className="flex items-center justify-between mb-3">
            <span className="text-sm font-semibold">
              {activeCall ? 'On Call' : 'Standalone Dialer'}
            </span>
            <div className="flex items-center gap-1.5">
              {isRegistered ? (
                <Wifi size={14} className="text-success" />
              ) : (
                <WifiOff size={14} className="text-error" />
              )}
              <span className="text-xs opacity-60">
                {isRegistered ? 'Connected' : 'Disconnected'}
              </span>
            </div>
          </div>

          {/* Error */}
          {error && (
            <div className="bg-error/10 text-error text-xs rounded-lg px-3 py-2 mb-3">
              {error}
            </div>
          )}

          {/* Active call controls */}
          {activeCall ? (
            <div>
              {/* Caller info */}
              {callerPhone && (
                <div className="text-sm opacity-70 mb-2">
                  {callerPhone}
                </div>
              )}

              {/* Duration */}
              <div className="text-2xl font-mono font-bold text-center mb-3">
                {formatDuration(callDuration)}
              </div>

              {/* Controls */}
              <div className="flex items-center justify-center gap-3">
                <button
                  className={`btn btn-circle btn-sm ${isMuted ? 'btn-warning' : 'btn-ghost'}`}
                  onClick={toggleMute}
                  title={isMuted ? 'Unmute' : 'Mute'}
                >
                  {isMuted ? <MicOff size={16} /> : <Mic size={16} />}
                </button>
                <button
                  className="btn btn-circle btn-error btn-sm"
                  onClick={disconnectCall}
                  title="Hang up"
                >
                  <PhoneOff size={16} />
                </button>
              </div>
            </div>
          ) : (
            <div className="text-sm opacity-60 text-center py-2">
              {isRegistered
                ? 'Ready — waiting for calls'
                : 'Connecting to Twilio...'}
            </div>
          )}
        </div>
      )}

      {/* Floating action button */}
      <button
        className={`btn btn-circle shadow-xl ${
          activeCall
            ? 'btn-success animate-pulse'
            : isRegistered
              ? 'btn-primary'
              : 'btn-ghost border-base-300'
        }`}
        onClick={() => setExpanded(!expanded)}
        title={
          activeCall
            ? `On call ${formatDuration(callDuration)}`
            : isRegistered
              ? 'Standalone dialer connected'
              : 'Dialer disconnected'
        }
      >
        {activeCall ? (
          <Phone size={20} className="text-white" />
        ) : isRegistered ? (
          <Phone size={20} />
        ) : (
          <PhoneOff size={20} className="opacity-40" />
        )}
      </button>
    </div>
  )
}

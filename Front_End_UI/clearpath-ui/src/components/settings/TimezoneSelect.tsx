import { useEffect, useState } from 'react'
import { Clock, Check, Loader2 } from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import { TIMEZONES, DEFAULT_TIMEZONE, isValidTimezone } from '../../constants/timezones'
import { authApi } from '../../services/authApi'

type AuthMode = 'internal' | 'saas'

interface TimezoneSelectProps {
  authMode: AuthMode
  initialTimezone?: string | null
  onChange?: (newTimezone: string) => void
}

const tokenKeyFor = (mode: AuthMode) => (mode === 'saas' ? 'saas_token' : 'auth_token')

export const TimezoneSelect = ({ authMode, initialTimezone, onChange }: TimezoneSelectProps) => {
  const [value, setValue] = useState(
    isValidTimezone(initialTimezone || undefined) ? (initialTimezone as string) : DEFAULT_TIMEZONE,
  )
  const [isSaving, setIsSaving] = useState(false)
  const [recentlySaved, setRecentlySaved] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (initialTimezone && initialTimezone !== value && isValidTimezone(initialTimezone)) {
      setValue(initialTimezone)
    }
    // Only sync when initialTimezone changes from parent — local edits shouldn't trigger.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTimezone])

  // Auto-clear the "Saved" badge ~4s after a successful save so the indicator
  // doesn't stick around until the next render.
  useEffect(() => {
    if (!recentlySaved) return
    const timer = window.setTimeout(() => setRecentlySaved(false), 4000)
    return () => window.clearTimeout(timer)
  }, [recentlySaved])

  const persist = async (newTz: string) => {
    setIsSaving(true)
    setError(null)
    try {
      if (authMode === 'internal') {
        await authApi.updateProfile({ timezone: newTz })
      } else {
        // SaaS uses its own token but the same /auth/me endpoint (User table is unified)
        const token = localStorage.getItem(tokenKeyFor('saas'))
        if (!token) throw new Error('Not authenticated')
        await authApi.updateProfile({ timezone: newTz }, { token })
      }
      setRecentlySaved(true)
      onChange?.(newTz)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update timezone')
      // Revert on failure so the UI matches server state
      if (initialTimezone && isValidTimezone(initialTimezone)) {
        setValue(initialTimezone)
      }
    } finally {
      setIsSaving(false)
    }
  }

  const handleChange = (newTz: string) => {
    setValue(newTz)
    void persist(newTz)
  }

  return (
    <div>
      <label className="block text-sm font-medium text-(--ink-soft) mb-2">
        <Clock className="inline w-4 h-4 mr-1.5 -mt-0.5" />
        Time zone
      </label>
      <Select value={value} onValueChange={handleChange} disabled={isSaving}>
        <SelectTrigger className="w-full px-4 py-2 bg-(--surface) border border-(--hairline) text-(--ink) rounded-lg focus-ring">
          <SelectValue placeholder="Select time zone" />
        </SelectTrigger>
        <SelectContent>
          {TIMEZONES.map((tz) => (
            <SelectItem key={tz.value} value={tz.value}>
              {tz.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <div className="mt-2 min-h-[1.25rem] text-xs">
        {isSaving && (
          <span className="text-(--ink-mute) inline-flex items-center gap-1">
            <Loader2 className="w-3 h-3 animate-spin" /> Saving…
          </span>
        )}
        {!isSaving && recentlySaved && !error && (
          <span className="text-(--ok) inline-flex items-center gap-1">
            <Check className="w-3 h-3" /> Saved
          </span>
        )}
        {!isSaving && error && (
          <span className="text-(--crit)" role="alert">{error}</span>
        )}
        {!isSaving && !error && !recentlySaved && (
          <span className="text-(--ink-mute)">Used for date ranges and scheduled reports.</span>
        )}
      </div>
    </div>
  )
}

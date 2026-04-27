// Allowed user timezones. Kept in sync with `ALLOWED_TIMEZONES` in
// `app/routes/auth_api.py` — adding entries here without updating the backend
// will cause PATCH /auth/me to reject them as 422.
export interface TimezoneOption {
  value: string
  label: string
}

export const TIMEZONES: readonly TimezoneOption[] = [
  { value: 'America/New_York', label: 'Eastern (ET)' },
  { value: 'America/Chicago', label: 'Central (CT)' },
  { value: 'America/Denver', label: 'Mountain (MT)' },
  { value: 'America/Los_Angeles', label: 'Pacific (PT)' },
  { value: 'America/Anchorage', label: 'Alaska (AKT)' },
  { value: 'Pacific/Honolulu', label: 'Hawaii (HST)' },
  { value: 'UTC', label: 'UTC' },
] as const

export const DEFAULT_TIMEZONE = 'America/New_York'

export const isValidTimezone = (tz: string | null | undefined): boolean =>
  !!tz && TIMEZONES.some((t) => t.value === tz)

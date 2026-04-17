/**
 * Shared password complexity validation — mirrors backend rules in
 * app/core/password_validation.py so the user gets instant feedback.
 */

export interface PasswordCheck {
  label: string
  met: boolean
}

export interface PasswordValidationResult {
  checks: PasswordCheck[]
  allMet: boolean
  /** 0-4 rough strength score for the meter */
  strength: number
}

export function validatePassword(password: string): PasswordValidationResult {
  const checks: PasswordCheck[] = [
    { label: 'At least 8 characters', met: password.length >= 8 },
    { label: 'One uppercase letter', met: /[A-Z]/.test(password) },
    { label: 'One lowercase letter', met: /[a-z]/.test(password) },
    { label: 'One number', met: /[0-9]/.test(password) },
    { label: 'One special character', met: /[^a-zA-Z0-9]/.test(password) },
  ]

  const metCount = checks.filter((c) => c.met).length

  return {
    checks,
    allMet: metCount === checks.length,
    strength: metCount <= 1 ? 0 : metCount <= 2 ? 1 : metCount <= 3 ? 2 : metCount <= 4 ? 3 : 4,
  }
}

/** Colour for the strength bar segment */
export function strengthColor(strength: number): string {
  switch (strength) {
    case 0: return 'bg-red-500'
    case 1: return 'bg-red-400'
    case 2: return 'bg-amber-500'
    case 3: return 'bg-yellow-400'
    case 4: return 'bg-green-500'
    default: return 'bg-gray-600'
  }
}

export function strengthLabel(strength: number): string {
  switch (strength) {
    case 0: return 'Very weak'
    case 1: return 'Weak'
    case 2: return 'Fair'
    case 3: return 'Good'
    case 4: return 'Strong'
    default: return ''
  }
}

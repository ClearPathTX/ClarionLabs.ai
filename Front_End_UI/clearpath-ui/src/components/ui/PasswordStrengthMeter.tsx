import { validatePassword, strengthColor, strengthLabel } from '../../lib/passwordValidation'

interface PasswordStrengthMeterProps {
  password: string
}

export const PasswordStrengthMeter = ({ password }: PasswordStrengthMeterProps) => {
  const { checks, strength } = validatePassword(password)

  if (!password) return null

  return (
    <div className="space-y-2 mt-1.5">
      {/* Strength bar */}
      <div className="flex gap-1">
        {[0, 1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className={`h-1.5 flex-1 rounded-full transition-colors duration-200 ${
              i <= strength ? strengthColor(strength) : 'bg-gray-700'
            }`}
          />
        ))}
      </div>
      <p className={`text-xs font-medium ${
        strength <= 1 ? 'text-red-400' : strength <= 2 ? 'text-amber-400' : strength <= 3 ? 'text-yellow-400' : 'text-green-400'
      }`}>
        {strengthLabel(strength)}
      </p>

      {/* Requirement checklist */}
      <div className="text-xs text-gray-400 space-y-0.5">
        {checks.map((check) => (
          <p key={check.label} className={check.met ? 'text-green-400' : ''}>
            {check.met ? '\u2713' : '\u25CB'} {check.label}
          </p>
        ))}
      </div>
    </div>
  )
}

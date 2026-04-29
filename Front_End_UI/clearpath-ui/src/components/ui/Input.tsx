import React from 'react'
import { cn } from '../../lib/utils'

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string
  error?: string
  helperText?: string
  variant?: 'default' | 'clarion'
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, label, error, helperText, type, variant = 'default', ...props }, ref) => {
    const id = props.id || props.name
    const isClarion = variant === 'clarion'

    return (
      <div className="w-full">
        {label && (
          <label
            htmlFor={id}
            className={cn(
              'block text-sm font-medium mb-2',
              isClarion ? 'text-clarion-ink' : 'text-(--ink-soft)'
            )}
          >
            {label}
          </label>
        )}
        <input
          type={type}
          className={cn(
            isClarion
              ? cn(
                  'w-full px-3.5 py-3 rounded-r-md transition-all duration-150',
                  'bg-[var(--surface-2)] text-clarion-ink placeholder:text-clarion-ink-mute',
                  'border border-clarion-hairline',
                  'focus:border-clarion-teal focus:bg-[var(--surface)] focus:outline-none',
                  'focus:shadow-[0_0_0_4px_var(--accent-soft)]',
                  error && 'border-clarion-rose focus:shadow-[0_0_0_4px_var(--accent-2-soft)]'
                )
              : cn(
                  // Default variant — theme-aware via Clarion tokens. Light
                  // mode lands on a near-white card surface; dark mode lands
                  // on a navy surface. Same token names, opposite resolved
                  // values via the .mode-light / .mode-dark cascade.
                  'w-full px-4 py-2.5 border rounded-xl transition-all duration-150',
                  'bg-(--surface-2) text-(--ink) placeholder:text-(--ink-mute)',
                  'disabled:opacity-60 disabled:cursor-not-allowed',
                  error
                    ? 'border-(--crit-line) focus:border-(--crit) focus:outline-none focus:shadow-[0_0_0_3px_var(--crit-soft)]'
                    : 'border-(--hairline) hover:border-(--hairline-2) focus:border-(--accent) focus:outline-none focus:shadow-[0_0_0_3px_var(--accent-soft)]'
                ),
            className
          )}
          ref={ref}
          {...props}
        />
        {error && (
          <p className="mt-1.5 text-sm text-(--crit)" role="alert">
            {error}
          </p>
        )}
        {helperText && !error && (
          <p className="mt-1.5 text-sm text-(--ink-mute)">
            {helperText}
          </p>
        )}
      </div>
    )
  }
)

Input.displayName = 'Input'

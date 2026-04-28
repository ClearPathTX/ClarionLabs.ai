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
              isClarion ? 'text-clarion-ink' : 'text-gray-300'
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
                  'w-full px-4 py-2.5 border rounded-brand transition-base focus-ring',
                  'bg-background text-white placeholder:text-gray-500',
                  error
                    ? 'border-red-500 focus:border-red-400'
                    : 'border-navy-500/50 focus:border-primary-500 hover:border-navy-400'
                ),
            className
          )}
          ref={ref}
          {...props}
        />
        {error && (
          <p className="mt-1.5 text-sm text-red-400" role="alert">
            {error}
          </p>
        )}
        {helperText && !error && (
          <p className="mt-1.5 text-sm text-gray-400">
            {helperText}
          </p>
        )}
      </div>
    )
  }
)

Input.displayName = 'Input'

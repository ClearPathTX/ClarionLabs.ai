import React from 'react'
import { cn } from '../../lib/utils'

interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  selected?: boolean
  error?: boolean
  variant?: 'default' | 'clarion'
}

export const Card = React.forwardRef<HTMLDivElement, CardProps>(
  ({ className, selected, error, variant = 'default', ...props }, ref) => {
    if (variant === 'clarion') {
      return (
        <div
          ref={ref}
          className={cn(
            'bg-clarion-surface border border-clarion-hairline rounded-r-card p-6 transition-all duration-150',
            'shadow-[var(--shadow-md)] hover:shadow-[var(--shadow-lg)] hover:-translate-y-0.5 hover:border-clarion-teal-line',
            selected && 'border-clarion-teal',
            error && 'border-clarion-rose',
            className
          )}
          {...props}
        />
      )
    }

    return (
      <div
        ref={ref}
        className={cn(
          'bg-surface rounded-brand-lg p-6 border transition-base glow-border',
          selected && 'border-primary-500 shadow-glow',
          error && 'border-red-500',
          !selected && !error && 'border-navy-500/30 hover:border-primary-500/50',
          className
        )}
        {...props}
      />
    )
  }
)

Card.displayName = 'Card'

export const CardHeader = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn('mb-4', className)} {...props} />
)

export const CardTitle = ({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) => (
  <h3 className={cn('text-xl font-semibold text-white', className)} {...props} />
)

export const CardDescription = ({ className, ...props }: React.HTMLAttributes<HTMLParagraphElement>) => (
  <p className={cn('text-sm text-gray-400 mt-1', className)} {...props} />
)

export const CardContent = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn('', className)} {...props} />
)

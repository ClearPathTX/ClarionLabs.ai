/**
 * DividerPreview - Preview component for visual separators
 */

interface DividerPreviewProps {
  content: any
  settings?: any
}

export const DividerPreview = ({ content, settings }: DividerPreviewProps) => {
  const variant = settings?.variant || 'line'
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  if (variant === 'wave') {
    return (
      <div className="overflow-hidden" style={bgStyle}>
        <svg viewBox="0 0 1200 120" preserveAspectRatio="none" className="w-full h-16 text-base-200 fill-current">
          <path d="M321.39,56.44c58-10.79,114.16-30.13,172-41.86,82.39-16.72,168.19-17.73,250.45-.39C823.78,31,906.67,72,985.66,92.83c70.05,18.48,146.53,26.09,214.34,3V0H0V27.35A600.21,600.21,0,0,0,321.39,56.44Z" />
        </svg>
      </div>
    )
  }

  if (variant === 'angle') {
    return (
      <div className="overflow-hidden" style={bgStyle}>
        <svg viewBox="0 0 1200 120" preserveAspectRatio="none" className="w-full h-16 text-base-200 fill-current">
          <polygon points="1200 0 1200 120 0 120" />
        </svg>
      </div>
    )
  }

  if (variant === 'gradient') {
    return (
      <div className="py-8 px-6" style={bgStyle}>
        <div className="h-1 bg-gradient-to-r from-transparent via-primary to-transparent rounded-full" />
      </div>
    )
  }

  if (variant === 'dots') {
    return (
      <div className="py-8 px-6 flex justify-center gap-2" style={bgStyle}>
        <div className="w-2 h-2 bg-primary rounded-full" />
        <div className="w-2 h-2 bg-primary/60 rounded-full" />
        <div className="w-2 h-2 bg-primary/30 rounded-full" />
      </div>
    )
  }

  // Default line variant
  return (
    <div className="py-8 px-6" style={bgStyle}>
      <div className="divider text-base-content/50">
        {content.text || ''}
      </div>
    </div>
  )
}

export default DividerPreview

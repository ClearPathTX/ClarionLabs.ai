/**
 * BannerPreview - Preview component for alert/announcement banner
 */
import { X, ExternalLink, Bell } from 'lucide-react'

interface BannerPreviewProps {
  content: any
  settings?: any
}

export const BannerPreview = ({ content, settings }: BannerPreviewProps) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}
  const hasCustomBg = !!settings?.backgroundColor
  const variant = content.variant || 'info'

  const variantClasses: Record<string, string> = {
    info: 'bg-info text-info-content',
    success: 'bg-success text-success-content',
    warning: 'bg-warning text-warning-content',
    error: 'bg-error text-error-content',
    primary: 'bg-primary text-primary-content',
  }

  return (
    <div
      className={`py-3 px-6 ${!hasCustomBg ? variantClasses[variant] || variantClasses.info : ''}`}
      style={bgStyle}
    >
      <div className="flex items-center justify-center gap-3">
        <Bell className="w-4 h-4 flex-shrink-0" />
        <span className="font-medium text-sm">
          {content.message || 'Important announcement: Check out our latest updates!'}
        </span>
        {content.linkText && (
          <a href={content.linkUrl || '#'} className="flex items-center gap-1 font-semibold text-sm underline">
            {content.linkText}
            <ExternalLink className="w-3 h-3" />
          </a>
        )}
        {content.dismissible && (
          <button className="ml-auto opacity-60 hover:opacity-100">
            <X className="w-4 h-4" />
          </button>
        )}
      </div>
    </div>
  )
}

export default BannerPreview

/**
 * NewsletterPreview - Preview component for email signup section
 */
import { Mail } from 'lucide-react'

interface NewsletterPreviewProps {
  content: any
  settings?: any
}

export const NewsletterPreview = ({ content, settings }: NewsletterPreviewProps) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}
  const hasCustomBg = !!settings?.backgroundColor

  return (
    <div
      className={`py-12 px-6 rounded-lg ${!hasCustomBg ? 'bg-primary text-primary-content' : ''}`}
      style={bgStyle}
    >
      <div className="max-w-2xl mx-auto text-center">
        <div className="w-12 h-12 bg-white/20 rounded-full mx-auto mb-4 flex items-center justify-center">
          <Mail className="w-6 h-6" />
        </div>
        <h2 className="text-2xl font-bold mb-2">{content.title || 'Subscribe to Our Newsletter'}</h2>
        <p className="opacity-80 mb-6">{content.description || 'Get the latest updates and news delivered to your inbox.'}</p>
        <div className="join w-full max-w-md mx-auto">
          <input
            type="email"
            placeholder={content.placeholder || 'Enter your email'}
            className="input input-bordered join-item flex-1 text-base-content"
          />
          <button className="btn btn-secondary join-item">
            {content.buttonText || 'Subscribe'}
          </button>
        </div>
        <p className="text-xs opacity-60 mt-3">{content.disclaimer || 'We respect your privacy. Unsubscribe at any time.'}</p>
      </div>
    </div>
  )
}

export default NewsletterPreview

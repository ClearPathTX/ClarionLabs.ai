/**
 * LogosPreview - Preview component for client/partner logo carousel
 */

interface LogosPreviewProps {
  content: any
  settings?: any
}

export const LogosPreview = ({ content, settings }: LogosPreviewProps) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const logoCount = content.logos?.length || 6

  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-200' : ''}`} style={bgStyle}>
      <div className="text-center mb-6">
        <h2 className="text-lg font-medium text-base-content/70">{content.title || 'Trusted by Leading Companies'}</h2>
      </div>
      <div className="flex items-center justify-around gap-8 opacity-60">
        {Array(logoCount).fill(0).map((_, i) => (
          <div key={i} className="w-24 h-10 bg-base-300 rounded flex items-center justify-center">
            <span className="text-xs text-base-content/50">Logo {i + 1}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export default LogosPreview

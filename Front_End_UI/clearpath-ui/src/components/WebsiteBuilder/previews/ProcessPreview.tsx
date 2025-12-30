/**
 * ProcessPreview - Preview component for step-by-step how it works
 */

interface ProcessPreviewProps {
  content: any
  settings?: any
}

export const ProcessPreview = ({ content, settings }: ProcessPreviewProps) => {
  const variant = settings?.variant || 'numbered'
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const steps = content.steps || [
    { title: 'Sign Up', description: 'Create your free account in seconds' },
    { title: 'Configure', description: 'Set up your preferences and settings' },
    { title: 'Launch', description: 'Go live and start seeing results' },
  ]

  if (variant === 'cards') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
        <div className="text-center mb-6">
          <h2 className="text-2xl font-bold text-base-content">{content.title || 'How It Works'}</h2>
          <p className="text-base-content/70 mt-2">{content.subtitle || 'Simple steps to get started'}</p>
        </div>
        <div className="grid grid-cols-3 gap-6">
          {steps.map((step: any, i: number) => (
            <div key={i} className="card bg-base-200 p-6 text-center relative">
              <div className="absolute -top-3 -left-3 w-8 h-8 bg-primary rounded-full flex items-center justify-center text-primary-content font-bold text-sm">
                {i + 1}
              </div>
              <h3 className="font-bold text-base-content mb-2">{step.title}</h3>
              <p className="text-sm text-base-content/60">{step.description}</p>
            </div>
          ))}
        </div>
      </div>
    )
  }

  if (variant === 'icons') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-200' : ''}`} style={bgStyle}>
        <div className="text-center mb-8">
          <h2 className="text-2xl font-bold text-base-content">{content.title || 'How It Works'}</h2>
          <p className="text-base-content/70 mt-2">{content.subtitle || 'Simple steps to get started'}</p>
        </div>
        <div className="flex items-start justify-around">
          {steps.map((step: any, i: number) => (
            <div key={i} className="text-center max-w-[200px] relative">
              {i < steps.length - 1 && (
                <div className="absolute top-6 left-[60%] w-full h-0.5 bg-primary/30" />
              )}
              <div className="w-12 h-12 bg-primary rounded-full mx-auto mb-3 flex items-center justify-center relative z-10">
                <span className="text-primary-content font-bold">{i + 1}</span>
              </div>
              <h3 className="font-bold text-base-content">{step.title}</h3>
              <p className="text-sm text-base-content/60 mt-1">{step.description}</p>
            </div>
          ))}
        </div>
      </div>
    )
  }

  // Default numbered variant
  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <div className="text-center mb-8">
        <h2 className="text-2xl font-bold text-base-content">{content.title || 'How It Works'}</h2>
        <p className="text-base-content/70 mt-2">{content.subtitle || 'Simple steps to get started'}</p>
      </div>
      <div className="max-w-2xl mx-auto space-y-6">
        {steps.map((step: any, i: number) => (
          <div key={i} className="flex gap-4 items-start">
            <div className="w-10 h-10 bg-primary rounded-full flex items-center justify-center flex-shrink-0">
              <span className="text-primary-content font-bold">{i + 1}</span>
            </div>
            <div className="flex-1 pt-1">
              <h3 className="font-bold text-base-content">{step.title}</h3>
              <p className="text-sm text-base-content/60 mt-1">{step.description}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default ProcessPreview

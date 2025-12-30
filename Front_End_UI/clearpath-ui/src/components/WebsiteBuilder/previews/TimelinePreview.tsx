/**
 * TimelinePreview - Preview component for timeline sections
 */

interface TimelinePreviewProps {
  content: any
  settings?: any
}

export const TimelinePreview = ({ content, settings }: TimelinePreviewProps) => {
  const variant = settings?.variant || 'vertical'
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const events = content.events || [
    { year: '2020', title: 'Company Founded', description: 'We started our journey' },
    { year: '2021', title: 'First Milestone', description: 'Reached 1000 customers' },
    { year: '2022', title: 'Expansion', description: 'Opened new offices' },
    { year: '2023', title: 'Innovation', description: 'Launched new product line' },
  ]

  if (variant === 'horizontal') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
        <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title || 'Our Journey'}</h2>
        <div className="flex items-start justify-between relative">
          <div className="absolute top-4 left-0 right-0 h-0.5 bg-primary/30" />
          {events.map((event: any, i: number) => (
            <div key={i} className="relative text-center flex-1">
              <div className="w-8 h-8 bg-primary rounded-full mx-auto mb-3 flex items-center justify-center">
                <span className="text-xs text-primary-content font-bold">{i + 1}</span>
              </div>
              <div className="font-bold text-primary text-sm">{event.year}</div>
              <div className="font-medium text-base-content mt-1 text-sm">{event.title}</div>
              <div className="text-xs text-base-content/60 mt-1">{event.description}</div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  if (variant === 'alternating') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
        <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title || 'Our Journey'}</h2>
        <div className="relative">
          <div className="absolute left-1/2 top-0 bottom-0 w-0.5 bg-primary/30 -translate-x-1/2" />
          {events.map((event: any, i: number) => (
            <div key={i} className={`flex items-center gap-4 mb-6 ${i % 2 === 0 ? 'flex-row' : 'flex-row-reverse'}`}>
              <div className={`flex-1 ${i % 2 === 0 ? 'text-right' : 'text-left'}`}>
                <div className="font-bold text-primary">{event.year}</div>
                <div className="font-medium text-base-content">{event.title}</div>
                <div className="text-sm text-base-content/60">{event.description}</div>
              </div>
              <div className="w-4 h-4 bg-primary rounded-full flex-shrink-0 z-10" />
              <div className="flex-1" />
            </div>
          ))}
        </div>
      </div>
    )
  }

  // Default vertical variant
  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <h2 className="text-2xl font-bold text-base-content text-center mb-8">{content.title || 'Our Journey'}</h2>
      <div className="relative pl-8">
        <div className="absolute left-3 top-0 bottom-0 w-0.5 bg-primary/30" />
        {events.map((event: any, i: number) => (
          <div key={i} className="relative mb-6">
            <div className="absolute -left-5 w-4 h-4 bg-primary rounded-full" />
            <div className="font-bold text-primary">{event.year}</div>
            <div className="font-medium text-base-content">{event.title}</div>
            <div className="text-sm text-base-content/60">{event.description}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default TimelinePreview

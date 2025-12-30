/**
 * StatsPreview - Preview component for statistics/counters
 */

interface StatsPreviewProps {
  content: any
  settings?: any
}

export const StatsPreview = ({ content, settings }: StatsPreviewProps) => {
  const variant = settings?.variant || 'grid'
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const stats = content.stats || [
    { value: '10K+', label: 'Happy Customers' },
    { value: '500+', label: 'Projects Completed' },
    { value: '99%', label: 'Satisfaction Rate' },
    { value: '24/7', label: 'Support Available' },
  ]

  if (variant === 'inline') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-primary text-primary-content' : ''}`} style={bgStyle}>
        <div className="flex justify-around items-center">
          {stats.map((stat: any, i: number) => (
            <div key={i} className="text-center">
              <div className="text-3xl font-bold">{stat.value}</div>
              <div className="text-sm opacity-80">{stat.label}</div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  if (variant === 'cards') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
        <h2 className="text-2xl font-bold text-base-content text-center mb-6">{content.title || 'Our Numbers'}</h2>
        <div className="grid grid-cols-4 gap-4">
          {stats.map((stat: any, i: number) => (
            <div key={i} className="card bg-base-200 p-4 text-center">
              <div className="text-3xl font-bold text-primary">{stat.value}</div>
              <div className="text-sm text-base-content/70 mt-1">{stat.label}</div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  // Default grid variant
  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-200' : ''}`} style={bgStyle}>
      <h2 className="text-2xl font-bold text-base-content text-center mb-6">{content.title || 'Our Numbers'}</h2>
      <div className="grid grid-cols-4 gap-6 text-center">
        {stats.map((stat: any, i: number) => (
          <div key={i}>
            <div className="text-4xl font-bold text-primary">{stat.value}</div>
            <div className="text-base-content/70 mt-2">{stat.label}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default StatsPreview

/**
 * PricingPreview - Preview component for pricing tables
 */
import { Check } from 'lucide-react'

interface PricingPreviewProps {
  content: any
  settings?: any
}

export const PricingPreview = ({ content, settings }: PricingPreviewProps) => {
  const variant = settings?.variant || 'simple'
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const plans = content.plans || [
    { name: 'Basic', price: '$9', period: '/mo', features: ['Feature 1', 'Feature 2'], featured: false },
    { name: 'Pro', price: '$29', period: '/mo', features: ['Feature 1', 'Feature 2', 'Feature 3'], featured: true },
    { name: 'Enterprise', price: '$99', period: '/mo', features: ['Feature 1', 'Feature 2', 'Feature 3', 'Feature 4'], featured: false },
  ]

  if (variant === 'toggle') {
    return (
      <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
        <div className="text-center mb-6">
          <h2 className="text-2xl font-bold text-base-content">{content.title || 'Pricing Plans'}</h2>
          <p className="text-base-content/70 mt-2">{content.subtitle || 'Choose the plan that fits your needs'}</p>
          <div className="flex items-center justify-center gap-3 mt-4">
            <span className="text-sm text-base-content/70">Monthly</span>
            <input type="checkbox" className="toggle toggle-primary" />
            <span className="text-sm text-base-content/70">Annual</span>
          </div>
        </div>
        <div className="grid grid-cols-3 gap-4">
          {plans.map((plan: any, i: number) => (
            <div key={i} className={`card ${plan.featured ? 'bg-primary text-primary-content' : 'bg-base-200'} p-4`}>
              <h3 className="font-bold text-lg">{plan.name}</h3>
              <div className="text-3xl font-bold my-3">{plan.price}<span className="text-sm font-normal opacity-70">{plan.period}</span></div>
              <ul className="space-y-2 text-sm">
                {(plan.features || []).map((f: string, j: number) => (
                  <li key={j} className="flex items-center gap-2">
                    <Check className="w-4 h-4" /> {f}
                  </li>
                ))}
              </ul>
              <button className={`btn btn-sm mt-4 ${plan.featured ? 'btn-secondary' : 'btn-primary'}`}>Get Started</button>
            </div>
          ))}
        </div>
      </div>
    )
  }

  // Default simple variant
  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <div className="text-center mb-6">
        <h2 className="text-2xl font-bold text-base-content">{content.title || 'Pricing Plans'}</h2>
        <p className="text-base-content/70 mt-2">{content.subtitle || 'Choose the plan that fits your needs'}</p>
      </div>
      <div className="grid grid-cols-3 gap-4">
        {plans.map((plan: any, i: number) => (
          <div key={i} className={`card ${plan.featured ? 'bg-primary text-primary-content ring-2 ring-primary ring-offset-2' : 'bg-base-200'} p-4`}>
            {plan.featured && <div className="badge badge-secondary badge-sm mb-2">Popular</div>}
            <h3 className="font-bold text-lg">{plan.name}</h3>
            <div className="text-3xl font-bold my-3">{plan.price}<span className="text-sm font-normal opacity-70">{plan.period}</span></div>
            <ul className="space-y-2 text-sm">
              {(plan.features || []).map((f: string, j: number) => (
                <li key={j} className="flex items-center gap-2">
                  <Check className="w-4 h-4" /> {f}
                </li>
              ))}
            </ul>
            <button className={`btn btn-sm mt-4 ${plan.featured ? 'btn-secondary' : 'btn-primary'}`}>Get Started</button>
          </div>
        ))}
      </div>
    </div>
  )
}

export default PricingPreview

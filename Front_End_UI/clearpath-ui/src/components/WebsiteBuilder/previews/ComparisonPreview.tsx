/**
 * ComparisonPreview - Preview component for feature comparison table
 */
import { Check, X } from 'lucide-react'

interface ComparisonPreviewProps {
  content: any
  settings?: any
}

export const ComparisonPreview = ({ content, settings }: ComparisonPreviewProps) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  const products = content.products || ['Basic', 'Pro', 'Enterprise']
  const features = content.features || [
    { name: 'Feature 1', values: [true, true, true] },
    { name: 'Feature 2', values: [false, true, true] },
    { name: 'Feature 3', values: [false, false, true] },
    { name: 'Feature 4', values: ['10', '100', 'Unlimited'] },
  ]

  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <div className="text-center mb-6">
        <h2 className="text-2xl font-bold text-base-content">{content.title || 'Compare Plans'}</h2>
        <p className="text-base-content/70 mt-2">{content.subtitle || 'Find the right plan for your needs'}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="table bg-base-200 rounded-lg">
          <thead>
            <tr>
              <th className="text-base-content">Features</th>
              {products.map((product: string, i: number) => (
                <th key={i} className="text-center text-base-content">{product}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {features.map((feature: any, i: number) => (
              <tr key={i}>
                <td className="text-base-content/70">{feature.name}</td>
                {(feature.values || []).map((value: any, j: number) => (
                  <td key={j} className="text-center">
                    {typeof value === 'boolean' ? (
                      value ? (
                        <Check className="w-5 h-5 text-success mx-auto" />
                      ) : (
                        <X className="w-5 h-5 text-base-content/30 mx-auto" />
                      )
                    ) : (
                      <span className="text-base-content font-medium">{value}</span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default ComparisonPreview

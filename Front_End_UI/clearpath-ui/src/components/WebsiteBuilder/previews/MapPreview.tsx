/**
 * MapPreview - Preview component for Google Maps embed
 */
import { MapPin, Phone, Mail, Clock } from 'lucide-react'

interface MapPreviewProps {
  content: any
  settings?: any
}

export const MapPreview = ({ content, settings }: MapPreviewProps) => {
  const bgStyle: React.CSSProperties = settings?.backgroundColor
    ? { backgroundColor: settings.backgroundColor }
    : {}

  return (
    <div className={`py-8 px-6 ${!settings?.backgroundColor ? 'bg-base-100' : ''}`} style={bgStyle}>
      <h2 className="text-2xl font-bold text-base-content text-center mb-6">{content.title || 'Find Us'}</h2>
      <div className="grid grid-cols-3 gap-6">
        <div className="col-span-2">
          <div className="h-64 bg-base-300 rounded-lg flex items-center justify-center">
            <div className="text-center text-base-content/50">
              <MapPin className="w-8 h-8 mx-auto mb-2" />
              <div className="text-sm">Google Maps Embed</div>
              <div className="text-xs mt-1 opacity-60">Add your location</div>
            </div>
          </div>
        </div>
        <div className="space-y-4">
          <div className="flex items-start gap-3">
            <MapPin className="w-5 h-5 text-primary flex-shrink-0 mt-0.5" />
            <div>
              <div className="font-medium text-base-content text-sm">Address</div>
              <div className="text-sm text-base-content/70">{content.address || '123 Business St, City, State 12345'}</div>
            </div>
          </div>
          <div className="flex items-start gap-3">
            <Phone className="w-5 h-5 text-primary flex-shrink-0 mt-0.5" />
            <div>
              <div className="font-medium text-base-content text-sm">Phone</div>
              <div className="text-sm text-base-content/70">{content.phone || '(555) 123-4567'}</div>
            </div>
          </div>
          <div className="flex items-start gap-3">
            <Mail className="w-5 h-5 text-primary flex-shrink-0 mt-0.5" />
            <div>
              <div className="font-medium text-base-content text-sm">Email</div>
              <div className="text-sm text-base-content/70">{content.email || 'hello@example.com'}</div>
            </div>
          </div>
          <div className="flex items-start gap-3">
            <Clock className="w-5 h-5 text-primary flex-shrink-0 mt-0.5" />
            <div>
              <div className="font-medium text-base-content text-sm">Hours</div>
              <div className="text-sm text-base-content/70">{content.hours || 'Mon-Fri: 9am - 5pm'}</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default MapPreview

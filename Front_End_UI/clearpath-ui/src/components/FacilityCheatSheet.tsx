import { useState } from 'react'
import {
  X,
  Phone,
  Globe,
  MapPin,
  Building2,
  Clock,
  Shield,
  Star,
  DollarSign,
  Users,
  Sparkles,
  Heart,
  CheckCircle
} from 'lucide-react'
import { findFacility, type FacilityInfo } from '../data/facilityData'

type TabType = 'overview' | 'rates' | 'team' | 'amenities' | 'therapies'

interface FacilityCheatSheetProps {
  facilityName: string
  onClose: () => void
}

export const FacilityCheatSheet = ({ facilityName, onClose }: FacilityCheatSheetProps) => {
  const [activeTab, setActiveTab] = useState<TabType>('overview')

  const facility = findFacility(facilityName)

  if (!facility) {
    return (
      <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
        <div className="bg-navy-800 border border-navy-600 rounded-xl shadow-2xl w-full max-w-2xl">
          <div className="p-6 text-center">
            <p className="text-gray-400">No information available for "{facilityName}"</p>
            <button
              onClick={onClose}
              className="mt-4 px-4 py-2 bg-navy-700 hover:bg-navy-600 rounded-lg text-white"
            >
              Close
            </button>
          </div>
        </div>
      </div>
    )
  }

  const tabs: { id: TabType; label: string; icon: React.ReactNode }[] = [
    { id: 'overview', label: 'Overview', icon: <Building2 className="w-4 h-4" /> },
    { id: 'rates', label: 'Rates', icon: <DollarSign className="w-4 h-4" /> },
    { id: 'team', label: 'Team', icon: <Users className="w-4 h-4" /> },
    { id: 'amenities', label: 'Amenities', icon: <Sparkles className="w-4 h-4" /> },
    { id: 'therapies', label: 'Therapies', icon: <Heart className="w-4 h-4" /> },
  ]

  return (
    <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-navy-800 border border-navy-600 rounded-xl shadow-2xl w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col">
        {/* Header */}
        <div className="p-5 border-b border-navy-600">
          <div className="flex items-start justify-between">
            <div>
              <h2 className="text-xl font-semibold text-white">{facility.name}</h2>
              <div className="flex items-center gap-3 mt-1 text-sm text-gray-400">
                <span className="flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5" />
                  {facility.location.city}, {facility.location.state}
                </span>
                <span className="flex items-center gap-1">
                  <Building2 className="w-3.5 h-3.5" />
                  {facility.beds} beds
                </span>
              </div>
            </div>
            <button
              onClick={onClose}
              className="p-1.5 hover:bg-navy-700 rounded-lg transition-colors text-gray-400 hover:text-white"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* Quick Contact & Services */}
          <div className="flex items-center gap-4 mt-4">
            <a
              href={`tel:${facility.phone.replace(/\D/g, '')}`}
              className="flex items-center gap-1.5 text-emerald-400 hover:text-emerald-300 font-medium"
            >
              <Phone className="w-4 h-4" />
              {facility.phone}
            </a>
            <a
              href={`https://${facility.website}`}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 text-cyan-400 hover:text-cyan-300"
            >
              <Globe className="w-4 h-4" />
              {facility.website}
            </a>
          </div>

          {/* Service Tags */}
          <div className="flex flex-wrap gap-2 mt-3">
            {facility.services.map((service) => (
              <span
                key={service}
                className="px-2.5 py-1 bg-cyan-500/20 text-cyan-400 text-xs font-medium rounded-full border border-cyan-500/30"
              >
                {service}
              </span>
            ))}
          </div>

          {/* Tabs */}
          <div className="flex gap-1 mt-4 border-b border-navy-600 -mb-5 -mx-5 px-5">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center gap-1.5 px-4 py-2.5 text-sm font-medium transition-colors border-b-2 -mb-px ${
                  activeTab === tab.id
                    ? 'text-cyan-400 border-cyan-400'
                    : 'text-gray-400 hover:text-gray-300 border-transparent'
                }`}
              >
                {tab.icon}
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {/* Content */}
        <div className="p-5 overflow-y-auto flex-1">
          {activeTab === 'overview' && <OverviewTab facility={facility} />}
          {activeTab === 'rates' && <RatesTab facility={facility} />}
          {activeTab === 'team' && <TeamTab facility={facility} />}
          {activeTab === 'amenities' && <AmenitiesTab facility={facility} />}
          {activeTab === 'therapies' && <TherapiesTab facility={facility} />}
        </div>
      </div>
    </div>
  )
}

// Overview Tab
const OverviewTab = ({ facility }: { facility: FacilityInfo }) => (
  <div className="space-y-4">
    {/* Location & Contact Row */}
    <div className="grid grid-cols-2 gap-4">
      <InfoCard title="LOCATION" icon={<MapPin className="w-4 h-4 text-gray-500" />}>
        <p className="text-white">{facility.location.address}</p>
        <p className="text-gray-400">{facility.location.city}, {facility.location.state} {facility.location.zip}</p>
      </InfoCard>
      <InfoCard title="CONTACT" icon={<Phone className="w-4 h-4 text-gray-500" />}>
        <a href={`tel:${facility.phone.replace(/\D/g, '')}`} className="text-emerald-400 hover:text-emerald-300 font-medium">
          {facility.phone}
        </a>
      </InfoCard>
    </div>

    {/* Insurance */}
    <InfoCard title="INSURANCE ACCEPTED" icon={<Shield className="w-4 h-4 text-gray-500" />}>
      <p className="text-white">{facility.insurance.join(', ')}</p>
    </InfoCard>

    {/* Length of Stay */}
    <InfoCard title="TYPICAL LENGTH OF STAY" icon={<Clock className="w-4 h-4 text-gray-500" />}>
      <p className="text-white">{facility.lengthOfStay}</p>
    </InfoCard>

    {/* Phone Policy */}
    <InfoCard title="PHONE POLICY" icon={<Phone className="w-4 h-4 text-gray-500" />}>
      <p className="text-white">{facility.phonePolicy}</p>
    </InfoCard>

    {/* Key Highlights */}
    {facility.keyHighlights && facility.keyHighlights.length > 0 && (
      <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-4">
        <h4 className="text-xs font-semibold text-amber-400 uppercase tracking-wider flex items-center gap-2 mb-3">
          <Star className="w-4 h-4" />
          KEY HIGHLIGHTS
        </h4>
        <ul className="space-y-2">
          {facility.keyHighlights.map((highlight, idx) => (
            <li key={idx} className="flex items-center gap-2 text-white">
              <CheckCircle className="w-4 h-4 text-emerald-400 flex-shrink-0" />
              {highlight}
            </li>
          ))}
        </ul>
      </div>
    )}
  </div>
)

// Rates Tab
const RatesTab = ({ facility }: { facility: FacilityInfo }) => (
  <div className="space-y-3">
    {facility.rates ? (
      <>
        {facility.rates.detox && (
          <RateRow label="Detox (DTX)" rate={facility.rates.detox} />
        )}
        {facility.rates.residential && (
          <RateRow label="Residential (RTC)" rate={facility.rates.residential} />
        )}
        {facility.rates.php && (
          <RateRow label="PHP" rate={facility.rates.php} />
        )}
        {facility.rates.iop && (
          <RateRow label="IOP" rate={facility.rates.iop} />
        )}
      </>
    ) : (
      <p className="text-gray-400 text-center py-8">Rate information not available. Contact admissions for pricing.</p>
    )}
    <p className="text-xs text-gray-500 mt-4">* Rates are estimates and may vary based on insurance and individual needs.</p>
  </div>
)

const RateRow = ({ label, rate }: { label: string; rate: string }) => (
  <div className="flex items-center justify-between p-4 bg-navy-700/50 rounded-lg border border-navy-600">
    <span className="text-gray-300 font-medium">{label}</span>
    <span className="text-emerald-400 font-semibold">{rate}</span>
  </div>
)

// Team Tab
const TeamTab = ({ facility }: { facility: FacilityInfo }) => (
  <div className="space-y-3">
    {facility.team && facility.team.length > 0 ? (
      facility.team.map((member, idx) => (
        <div key={idx} className="p-4 bg-navy-700/50 rounded-lg border border-navy-600">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-white font-medium">{member.name}</p>
              <p className="text-sm text-gray-400">{member.role}</p>
            </div>
            {member.phone && (
              <a
                href={`tel:${member.phone.replace(/\D/g, '')}`}
                className="flex items-center gap-1.5 text-sm text-emerald-400 hover:text-emerald-300"
              >
                <Phone className="w-3.5 h-3.5" />
                {member.phone}
              </a>
            )}
          </div>
        </div>
      ))
    ) : (
      <p className="text-gray-400 text-center py-8">Team information not available.</p>
    )}
  </div>
)

// Amenities Tab
const AmenitiesTab = ({ facility }: { facility: FacilityInfo }) => (
  <div>
    {facility.amenities && facility.amenities.length > 0 ? (
      <div className="grid grid-cols-2 gap-3">
        {facility.amenities.map((amenity, idx) => (
          <div key={idx} className="flex items-center gap-2 p-3 bg-navy-700/50 rounded-lg border border-navy-600">
            <CheckCircle className="w-4 h-4 text-emerald-400 flex-shrink-0" />
            <span className="text-white text-sm">{amenity}</span>
          </div>
        ))}
      </div>
    ) : (
      <p className="text-gray-400 text-center py-8">Amenities information not available.</p>
    )}
  </div>
)

// Therapies Tab
const TherapiesTab = ({ facility }: { facility: FacilityInfo }) => (
  <div>
    {facility.therapies && facility.therapies.length > 0 ? (
      <div className="grid grid-cols-2 gap-3">
        {facility.therapies.map((therapy, idx) => (
          <div key={idx} className="flex items-center gap-2 p-3 bg-navy-700/50 rounded-lg border border-navy-600">
            <Heart className="w-4 h-4 text-pink-400 flex-shrink-0" />
            <span className="text-white text-sm">{therapy}</span>
          </div>
        ))}
      </div>
    ) : (
      <p className="text-gray-400 text-center py-8">Therapy information not available.</p>
    )}
  </div>
)

// Info Card Component
const InfoCard = ({
  title,
  icon,
  children
}: {
  title: string
  icon?: React.ReactNode
  children: React.ReactNode
}) => (
  <div className="p-4 bg-navy-700/50 rounded-lg border border-navy-600">
    <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider flex items-center gap-2 mb-2">
      {icon}
      {title}
    </h4>
    {children}
  </div>
)

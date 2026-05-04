import { Layers, Loader2, MapPin, Plus, X, CheckCircle2, ChevronRight } from 'lucide-react'
import type { CreatedObject, GeoLocation } from '../../services/metaCampaignBuilderApi'

interface AdSetsStepProps {
  publishLoading: boolean
  adSetName: string
  adSetBudget: string
  ageMin: number
  ageMax: number
  geoQuery: string
  geoResults: GeoLocation[]
  selectedGeos: GeoLocation[]
  geoSearchType: string
  createdAdSets: CreatedObject[]
  genderMale: boolean
  genderFemale: boolean
  fbFeed: boolean
  fbStory: boolean
  fbVideoFeeds: boolean
  igStream: boolean
  igStory: boolean
  igReels: boolean
  igExplore: boolean
  adSetStartTime: string
  cityRadius: number
  onAdSetNameChange: (v: string) => void
  onBudgetChange: (v: string) => void
  onAgeMinChange: (v: number) => void
  onAgeMaxChange: (v: number) => void
  onGeoQueryChange: (v: string) => void
  onGeoSearch: () => void
  onAddGeo: (geo: GeoLocation) => void
  onRemoveGeo: (key: string) => void
  onGeoSearchTypeChange: (v: string) => void
  onGenderMaleChange: (v: boolean) => void
  onGenderFemaleChange: (v: boolean) => void
  onFbFeedChange: (v: boolean) => void
  onFbStoryChange: (v: boolean) => void
  onFbVideoFeedsChange: (v: boolean) => void
  onIgStreamChange: (v: boolean) => void
  onIgStoryChange: (v: boolean) => void
  onIgReelsChange: (v: boolean) => void
  onIgExploreChange: (v: boolean) => void
  onStartTimeChange: (v: string) => void
  onCityRadiusChange: (v: number) => void
  onCreateAdSet: () => void
  onNext: () => void
}

export function AdSetsStep({
  publishLoading,
  adSetName,
  adSetBudget,
  ageMin,
  ageMax,
  geoQuery,
  geoResults,
  selectedGeos,
  geoSearchType,
  createdAdSets,
  genderMale,
  genderFemale,
  fbFeed,
  fbStory,
  fbVideoFeeds,
  igStream,
  igStory,
  igReels,
  igExplore,
  adSetStartTime,
  cityRadius,
  onAdSetNameChange,
  onBudgetChange,
  onAgeMinChange,
  onAgeMaxChange,
  onGeoQueryChange,
  onGeoSearch,
  onAddGeo,
  onRemoveGeo,
  onGeoSearchTypeChange,
  onGenderMaleChange,
  onGenderFemaleChange,
  onFbFeedChange,
  onFbStoryChange,
  onFbVideoFeedsChange,
  onIgStreamChange,
  onIgStoryChange,
  onIgReelsChange,
  onIgExploreChange,
  onStartTimeChange,
  onCityRadiusChange,
  onCreateAdSet,
  onNext,
}: AdSetsStepProps) {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2"><Layers className="w-5 h-5 text-rose-400" /> Create Ad Set</h2>
        <p className="text-sm text-gray-400 mt-1">Configure targeting, budget, and placements. You can create multiple ad sets.</p>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Ad Set Name</label>
          <input value={adSetName} onChange={(e) => onAdSetNameChange(e.target.value)} placeholder="e.g., DMW_Inpatient_MW_25-65"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
        </div>
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Daily Budget ($)</label>
          <input type="number" value={adSetBudget} onChange={(e) => onBudgetChange(e.target.value)} placeholder="300"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
        </div>
      </div>

      {/* Geo Targeting */}
      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block flex items-center gap-2"><MapPin className="w-4 h-4 text-rose-400" /> Geo Targeting</label>
        <div className="flex gap-2 mb-3">
          <select value={geoSearchType} onChange={(e) => onGeoSearchTypeChange(e.target.value)}
            className="px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm">
            <option value="region">Region/State</option>
            <option value="city">City</option>
            <option value="country">Country</option>
          </select>
          <input value={geoQuery} onChange={(e) => onGeoQueryChange(e.target.value)} placeholder="Search locations..." onKeyDown={(e) => {
            if (e.key === 'Enter' && geoQuery.trim()) {
              onGeoSearch()
            }
          }}
            className="flex-1 px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
          <button onClick={onGeoSearch} className="px-3 py-2 bg-rose-500/20 border border-rose-500/30 rounded-lg text-rose-300 text-sm hover:bg-rose-500/30">Search</button>
        </div>

        {geoResults.length > 0 && (
          <div className="bg-navy-800/50 rounded-lg border border-navy-700/50 max-h-40 overflow-y-auto mb-3">
            {geoResults.map((geo) => (
              <button key={geo.key} onClick={() => onAddGeo(geo)}
                className="w-full text-left px-3 py-2 text-sm text-gray-300 hover:bg-navy-700/50 flex items-center justify-between">
                <span>{geo.name} {geo.region ? `(${geo.region})` : ''} — {geo.country_name || geo.country_code}</span>
                <Plus className="w-3.5 h-3.5 text-gray-500" />
              </button>
            ))}
          </div>
        )}

        {selectedGeos.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {selectedGeos.map((geo) => (
              <span key={geo.key} className="inline-flex items-center gap-1 px-3 py-1.5 bg-blue-500/20 border border-blue-500/30 rounded-full text-xs text-blue-300">
                <MapPin className="w-3 h-3" /> {geo.name}
                <button onClick={() => onRemoveGeo(geo.key)} className="ml-1 hover:text-red-400"><X className="w-3 h-3" /></button>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Age Range */}
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Age Min: {ageMin}</label>
          <input type="range" min="18" max="65" value={ageMin} onChange={(e) => onAgeMinChange(parseInt(e.target.value))}
            className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
        </div>
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Age Max: {ageMax}</label>
          <input type="range" min="18" max="65" value={ageMax} onChange={(e) => onAgeMaxChange(parseInt(e.target.value))}
            className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
        </div>
      </div>

      {/* Gender */}
      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Gender</label>
        <div className="flex gap-4">
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={genderMale} onChange={(e) => onGenderMaleChange(e.target.checked)}
              className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30" />
            <span className="text-sm text-gray-300">Male</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={genderFemale} onChange={(e) => onGenderFemaleChange(e.target.checked)}
              className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30" />
            <span className="text-sm text-gray-300">Female</span>
          </label>
        </div>
      </div>

      {/* City Radius */}
      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">City Targeting Radius: {cityRadius} miles</label>
        <input type="range" min="5" max="80" value={cityRadius} onChange={(e) => onCityRadiusChange(parseInt(e.target.value))}
          className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
        <p className="text-xs text-gray-500 mt-1">Applied to all city-type locations above</p>
      </div>

      {/* Platform / Placement */}
      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Platforms & Placements</label>
        <div className="grid grid-cols-2 gap-4">
          <div className="bg-navy-800/40 rounded-lg p-3 border border-navy-700/50">
            <p className="text-xs text-blue-400 font-semibold mb-2">Facebook</p>
            {([
              { label: 'Feed', val: fbFeed, set: onFbFeedChange },
              { label: 'Story', val: fbStory, set: onFbStoryChange },
              { label: 'Video Feeds', val: fbVideoFeeds, set: onFbVideoFeedsChange },
            ] as const).map(p => (
              <label key={p.label} className="flex items-center gap-2 mb-1 cursor-pointer">
                <input type="checkbox" checked={p.val} onChange={(e) => p.set(e.target.checked)}
                  className="w-3.5 h-3.5 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30" />
                <span className="text-xs text-gray-300">{p.label}</span>
              </label>
            ))}
          </div>
          <div className="bg-navy-800/40 rounded-lg p-3 border border-navy-700/50">
            <p className="text-xs text-pink-400 font-semibold mb-2">Instagram</p>
            {([
              { label: 'Stream/Feed', val: igStream, set: onIgStreamChange },
              { label: 'Story', val: igStory, set: onIgStoryChange },
              { label: 'Reels', val: igReels, set: onIgReelsChange },
              { label: 'Explore', val: igExplore, set: onIgExploreChange },
            ] as const).map(p => (
              <label key={p.label} className="flex items-center gap-2 mb-1 cursor-pointer">
                <input type="checkbox" checked={p.val} onChange={(e) => p.set(e.target.checked)}
                  className="w-3.5 h-3.5 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30" />
                <span className="text-xs text-gray-300">{p.label}</span>
              </label>
            ))}
          </div>
        </div>
      </div>

      {/* Start Time */}
      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Start Time (optional)</label>
        <input type="datetime-local" value={adSetStartTime} onChange={(e) => onStartTimeChange(e.target.value)}
          className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white focus:outline-none focus:border-rose-500/50" />
        <p className="text-xs text-gray-500 mt-1">Leave empty to start when manually activated</p>
      </div>

      <button
        onClick={onCreateAdSet}
        disabled={publishLoading || !adSetName.trim()}
        className="w-full py-3 bg-gradient-to-r from-rose-500 to-pink-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-rose-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
      >
        {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
        Create Ad Set (Paused)
      </button>

      {createdAdSets.length > 0 && (
        <div className="space-y-2">
          {createdAdSets.map((a, i) => (
            <div key={i} className="bg-emerald-900/20 border border-emerald-500/30 rounded-xl p-3 flex items-center justify-between">
              <div>
                <p className="text-sm text-emerald-400 font-medium">{a.name}</p>
                <p className="text-xs text-gray-400">ID: {a.id}</p>
              </div>
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            </div>
          ))}
          <button onClick={onNext} className="flex items-center gap-1 text-sm text-rose-400 hover:text-rose-300 font-medium mt-2">
            Next: Create Forms <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  )
}

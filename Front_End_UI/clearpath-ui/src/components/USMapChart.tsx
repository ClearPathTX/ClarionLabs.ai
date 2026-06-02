import { useState, useEffect, useMemo } from 'react'
import { geoAlbersUsa, geoPath } from 'd3-geo'
import { feature } from 'topojson-client'
import type { Topology, GeometryCollection } from 'topojson-specification'
import type { Feature, Geometry } from 'geojson'
import type { StatePerformance, CityPerformance } from '../services/metaAdsApi'

interface USMapChartProps {
  data: StatePerformance[]
  cityData?: CityPerformance[]
  metric?: 'leads' | 'cpl' | 'spend'
  selectedState?: string | null
  onStateClick?: (stateCode: string | null) => void
}

// FIPS code to state abbreviation mapping
const FIPS_TO_STATE: Record<string, string> = {
  '01': 'AL', '02': 'AK', '04': 'AZ', '05': 'AR', '06': 'CA',
  '08': 'CO', '09': 'CT', '10': 'DE', '11': 'DC', '12': 'FL',
  '13': 'GA', '15': 'HI', '16': 'ID', '17': 'IL', '18': 'IN',
  '19': 'IA', '20': 'KS', '21': 'KY', '22': 'LA', '23': 'ME',
  '24': 'MD', '25': 'MA', '26': 'MI', '27': 'MN', '28': 'MS',
  '29': 'MO', '30': 'MT', '31': 'NE', '32': 'NV', '33': 'NH',
  '34': 'NJ', '35': 'NM', '36': 'NY', '37': 'NC', '38': 'ND',
  '39': 'OH', '40': 'OK', '41': 'OR', '42': 'PA', '44': 'RI',
  '45': 'SC', '46': 'SD', '47': 'TN', '48': 'TX', '49': 'UT',
  '50': 'VT', '51': 'VA', '53': 'WA', '54': 'WV', '55': 'WI',
  '56': 'WY'
}

interface StateFeature extends Feature<Geometry> {
  id: string
  properties: { name: string }
}

type TooltipData =
  | { type: 'state'; x: number; y: number; data: StatePerformance }
  | { type: 'city'; x: number; y: number; data: CityPerformance }

export function USMapChart({ data, cityData = [], metric = 'leads', selectedState, onStateClick }: USMapChartProps) {
  const [hoveredState, setHoveredState] = useState<string | null>(null)
  const [hoveredCity, setHoveredCity] = useState<string | null>(null)
  const [tooltip, setTooltip] = useState<TooltipData | null>(null)
  const [geoData, setGeoData] = useState<StateFeature[] | null>(null)
  const [loading, setLoading] = useState(true)

  const [loadError, setLoadError] = useState<string | null>(null)

  // Load TopoJSON data
  useEffect(() => {
    fetch('/us-states.json')
      .then(res => {
        if (!res.ok) {
          throw new Error(`HTTP error! status: ${res.status}`)
        }
        return res.json()
      })
      .then((topology: Topology<{ states: GeometryCollection }>) => {
        if (!topology.objects?.states) {
          throw new Error('Invalid TopoJSON: missing states object')
        }
        const states = feature(topology, topology.objects.states) as unknown as { features: StateFeature[] }
        setGeoData(states.features)
        setLoading(false)
      })
      .catch(err => {
        console.error('Failed to load US map data:', err)
        setLoadError(err.message || 'Failed to load map')
        setLoading(false)
      })
  }, [])

  // Create a map of state code to data
  const stateDataMap = useMemo(() =>
    new Map(data.map(d => [d.state_code, d])),
    [data]
  )

  // D3 projection and path generator
  const projection = useMemo(() =>
    geoAlbersUsa().scale(1000).translate([450, 280]),
    []
  )

  const pathGenerator = useMemo(() => geoPath().projection(projection), [projection])

  // Filter cities by selected state
  const visibleCities = selectedState
    ? cityData.filter(c => c.state_code === selectedState)
    : cityData

  // Calculate color intensity based on metric
  const getColor = (stateCode: string): string => {
    const stateData = stateDataMap.get(stateCode)
    if (!stateData) return '#374151' // gray-700 for no data

    // Dim unselected states when a state is selected
    if (selectedState && selectedState !== stateCode) {
      return '#2d3748'
    }

    const values = data.map(d => metric === 'cpl' ? d.cpl : metric === 'spend' ? d.spend : d.leads)
    const maxValue = Math.max(...values)
    const minValue = Math.min(...values)
    const value = metric === 'cpl' ? stateData.cpl : metric === 'spend' ? stateData.spend : stateData.leads

    // Normalize to 0-1
    const normalized = maxValue === minValue ? 0.5 : (value - minValue) / (maxValue - minValue)

    // For CPL, invert (lower is better)
    const intensity = metric === 'cpl' ? 1 - normalized : normalized

    // Color scale from dark blue to cyan
    const r = Math.round(6 + (59 - 6) * intensity)
    const g = Math.round(78 + (130 - 78) * intensity)
    const b = Math.round(106 + (246 - 106) * intensity)

    return `rgb(${r}, ${g}, ${b})`
  }

  const handleStateClick = (stateCode: string) => {
    if (!onStateClick) return
    onStateClick(selectedState === stateCode ? null : stateCode)
  }

  // Always (re)resolve the hovered state's data from its own stateCode rather
  // than spreading the previous `tooltip`. Moving the cursor across a shared
  // border can fire the new path's onMouseMove before its onMouseEnter (and
  // the old path's onMouseLeave), which—when handleMouseMove blindly reused
  // the prior tooltip—left the tooltip pinned to the first state hovered.
  const showStateTooltip = (stateCode: string, e: React.MouseEvent) => {
    const stateData = stateDataMap.get(stateCode)
    if (stateData) {
      setHoveredState(stateCode)
      setTooltip({ type: 'state', x: e.clientX, y: e.clientY, data: stateData })
    } else {
      // Hovering a no-data state: clear any stale tooltip from a prior state.
      setHoveredState(null)
      setTooltip(null)
    }
  }

  const showCityTooltip = (city: CityPerformance, e: React.MouseEvent) => {
    const key = `${city.city_name}|${city.state}`
    setHoveredCity(key)
    setTooltip({ type: 'city', x: e.clientX, y: e.clientY, data: city })
  }

  const handleMouseLeave = () => {
    setHoveredState(null)
    setHoveredCity(null)
    setTooltip(null)
  }

  const formatValue = (value: number, type: string) => {
    if (type === 'cpl' || type === 'spend') return `$${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    return value.toLocaleString()
  }

  // Project city coordinates to SVG coordinates
  const projectCity = (lat: number, lng: number): [number, number] | null => {
    const projected = projection([lng, lat])
    return projected ? [projected[0], projected[1]] : null
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center w-full" style={{ minHeight: '300px' }}>
        <div className="text-gray-400">Loading map...</div>
      </div>
    )
  }

  if (!geoData) {
    return (
      <div className="flex items-center justify-center w-full" style={{ minHeight: '300px' }}>
        <div className="text-red-400">{loadError || 'Failed to load map'}</div>
      </div>
    )
  }

  return (
    <div className="relative w-full">
      {/* The SVG sizes to its own aspect ratio (900×560); no fixed max-height/
          overflow-hidden, which previously clipped the bottom of the map and
          the legend. aspectRatio keeps it from collapsing while letting it
          scale with the panel width. */}
      <svg
        viewBox="0 0 900 560"
        preserveAspectRatio="xMidYMid meet"
        className="w-full block"
        style={{ aspectRatio: '900 / 560', maxHeight: '460px' }}
      >
        {/* Render states */}
        {geoData.map((state) => {
          const fipsCode = state.id.padStart(2, '0')
          const stateCode = FIPS_TO_STATE[fipsCode]
          if (!stateCode) return null

          const path = pathGenerator(state)
          if (!path) return null

          const isSelected = selectedState === stateCode
          const isHoveredState = hoveredState === stateCode

          return (
            <path
              key={state.id}
              d={path}
              fill={getColor(stateCode)}
              stroke={isSelected ? '#f59e0b' : isHoveredState ? '#06b6d4' : '#1e293b'}
              strokeWidth={isSelected ? 2.5 : isHoveredState ? 2 : 0.5}
              className="cursor-pointer transition-all duration-150"
              onClick={() => handleStateClick(stateCode)}
              onMouseEnter={(e) => showStateTooltip(stateCode, e)}
              onMouseMove={(e) => showStateTooltip(stateCode, e)}
              onMouseLeave={handleMouseLeave}
            />
          )
        })}

        {/* Render city markers */}
        {visibleCities.map((city) => {
          const coords = projectCity(city.lat, city.lng)
          if (!coords) return null

          const [x, y] = coords
          const key = `${city.city_name}|${city.state}`
          const isHovered = hoveredCity === key

          // Size based on spend (min 6, max 20)
          const maxSpend = Math.max(...visibleCities.map(c => c.spend), 1)
          const size = 6 + (city.spend / maxSpend) * 14

          return (
            <g key={key}>
              {/* Radius circle if applicable */}
              {city.radius && (
                <circle
                  cx={x}
                  cy={y}
                  r={city.radius * 0.8} // Scale down for visualization
                  fill="rgba(251, 191, 36, 0.1)"
                  stroke="rgba(251, 191, 36, 0.3)"
                  strokeWidth={1}
                  strokeDasharray="4,2"
                />
              )}
              {/* City marker */}
              <circle
                cx={x}
                cy={y}
                r={isHovered ? size + 2 : size}
                fill={isHovered ? '#fbbf24' : '#f59e0b'}
                stroke="#fff"
                strokeWidth={isHovered ? 2 : 1}
                className="cursor-pointer transition-all duration-150"
                style={{ filter: 'drop-shadow(0 2px 4px rgba(0,0,0,0.3))' }}
                onMouseEnter={(e) => showCityTooltip(city, e)}
                onMouseMove={(e) => showCityTooltip(city, e)}
                onMouseLeave={handleMouseLeave}
              />
              {/* City label on hover */}
              {isHovered && (
                <text
                  x={x}
                  y={y - size - 6}
                  textAnchor="middle"
                  className="text-xs font-medium fill-white"
                  style={{ textShadow: '0 1px 2px rgba(0,0,0,0.8)' }}
                >
                  {city.city_name}
                </text>
              )}
            </g>
          )
        })}
      </svg>

      {/* Tooltip */}
      {tooltip && (
        <div
          className="fixed z-50 bg-slate-800 border border-cyan-500/30 rounded-lg shadow-xl p-3 pointer-events-none"
          style={{ left: tooltip.x + 10, top: tooltip.y - 10 }}
        >
          {tooltip.type === 'state' ? (
            <>
              <div className="font-semibold text-sm text-white">{tooltip.data.state_name}</div>
              <div className="text-xs text-gray-300 mt-1 space-y-0.5">
                <div>Leads: <span className="font-medium text-cyan-400">{tooltip.data.leads}</span></div>
                <div>Spend: <span className="font-medium text-yellow-400">{formatValue(tooltip.data.spend, 'spend')}</span></div>
                <div>CPL: <span className="font-medium text-green-400">{formatValue(tooltip.data.cpl, 'cpl')}</span></div>
                <div>Share: <span className="font-medium text-gray-200">{tooltip.data.percentage}%</span></div>
              </div>
            </>
          ) : (
            <>
              <div className="font-semibold text-sm text-white flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-amber-500"></span>
                {tooltip.data.city_name}, {tooltip.data.state_code}
              </div>
              {tooltip.data.radius && (
                <div className="text-xs text-amber-400 mt-0.5">+{tooltip.data.radius} mile radius</div>
              )}
              <div className="text-xs text-gray-300 mt-1 space-y-0.5">
                <div>Leads: <span className="font-medium text-cyan-400">{tooltip.data.leads}</span></div>
                <div>Spend: <span className="font-medium text-yellow-400">{formatValue(tooltip.data.spend, 'spend')}</span></div>
                <div>CPL: <span className="font-medium text-green-400">{formatValue(tooltip.data.cpl, 'cpl')}</span></div>
                <div>Impressions: <span className="font-medium text-gray-200">{tooltip.data.impressions.toLocaleString()}</span></div>
              </div>
            </>
          )}
        </div>
      )}

      {/* Legend */}
      <div className="flex items-center justify-center gap-4 mt-4 flex-wrap">
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(6, 78, 106)' }}></div>
          <span className="text-xs text-gray-400">Low</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 rounded" style={{ backgroundColor: 'rgb(59, 130, 246)' }}></div>
          <span className="text-xs text-gray-400">High</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-4 h-4 rounded bg-gray-700"></div>
          <span className="text-xs text-gray-400">No Data</span>
        </div>
        {cityData.length > 0 && (
          <div className="flex items-center gap-2">
            <div className="w-3 h-3 rounded-full bg-amber-500"></div>
            <span className="text-xs text-gray-400">City Target</span>
          </div>
        )}
        {selectedState && (
          <button
            onClick={() => onStateClick?.(null)}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-400 text-xs font-medium hover:bg-amber-500/25 transition-colors"
          >
            <span>{selectedState} selected</span>
            <span className="text-amber-300/70">&times;</span>
          </button>
        )}
      </div>
    </div>
  )
}

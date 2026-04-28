import { useState } from 'react'
import { HERO_COPY, type Weather } from './data/demoData'
import { McIcon } from './McIcon'
import { McTrajectoryChart } from './McTrajectoryChart'

export interface McHeroProps {
  weather: Weather
  /** First name to inject into the greeting (replaces 'Kevin' from the prototype). */
  userFirstName?: string
  /** Called when the user submits the AI asker (Enter or button click). */
  onAsk?: (query: string) => void
  /** Called when a CTA pill is clicked. Receives the pill label. */
  onPillClick?: (label: string) => void
}

export function McHero({ weather, userFirstName, onAsk, onPillClick }: McHeroProps) {
  const copy = HERO_COPY[weather]
  const [query, setQuery] = useState('')

  const submit = () => {
    if (query.trim().length > 0) {
      onAsk?.(query)
    }
  }

  return (
    <section className="mc-hero">
      <div className="mc-hero-greet">
        <div className="mc-eyebrow">{copy.eyebrow}</div>
        <h1 className="mc-greet">
          {copy.line1.split(', ')[0]}, <em>{userFirstName ?? 'Kevin'}</em>.
          <br />
          <span>
            {copy.line2}
            {copy.pulse && <span className="mc-greet-pulse" />}
          </span>
        </h1>
        <div className="mc-hero-cta-row">
          {copy.pills.map((p, i) => (
            <button
              key={i}
              className="mc-cta-pill"
              onClick={() => onPillClick?.(p.label)}
            >
              <McIcon name={p.icon} />
              {p.label}
            </button>
          ))}
        </div>
        <div className="mc-asker-wrap">
          <div className="mc-asker-label">
            <span className="mc-asker-label-dot" />
            <span>Talk to Clarion</span>
            <span className="mc-asker-label-meta">Your AI analyst across all sources</span>
          </div>
          <div className="mc-asker">
            <McIcon name="sparkles" className="mc-ask-ic" />
            <input
              placeholder="Ask Clarion anything across all 9 sources…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  submit()
                }
              }}
            />
            <span className="mc-asker-kbd">⏎</span>
            <button className="mc-asker-go" onClick={submit}>
              Ask Clarion <McIcon name="arrow-right" />
            </button>
          </div>
        </div>
      </div>
      <McTrajectoryChart trajectoryKey={copy.trajectoryKey} />
    </section>
  )
}

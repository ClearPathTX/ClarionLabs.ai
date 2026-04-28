import { HERO_COPY, INSIGHTS, type Weather } from './data/demoData'
import { McIcon } from './McIcon'
import { ClarionMark } from '../brand/ClarionMark'

/* ============================================================
 * McBriefing — Clarion's briefing strip
 * ------------------------------------------------------------
 * TypeScript port of the prototype's `Briefing` function.
 * Renders the three-card insight stack keyed by the current
 * weather state. Insight text is HTML and rendered via
 * dangerouslySetInnerHTML to preserve <b> emphasis.
 * ============================================================ */

const TITLE_BY_KEY: Record<Weather, string> = {
  single: "Clarion's briefing",
  calm: 'What Clarion is watching',
  multi: "Clarion's triage queue",
}

export interface McBriefingProps {
  weather: Weather
}

export function McBriefing({ weather }: McBriefingProps) {
  const copy = HERO_COPY[weather]
  const insights = INSIGHTS[copy.briefKey]
  const title = TITLE_BY_KEY[copy.briefKey]

  return (
    <section className="mc-brief" data-weather={weather}>
      <div className="mc-brief-head">
        <div className="mc-brief-head-l">
          <div className="mc-brief-head-mark">
            <ClarionMark size={24} ink="var(--ink)" accent="var(--accent-2)" />
          </div>
          <div>
            <span className="mc-brief-title">{title}</span>
            <span className="mc-brief-sub">{copy.briefSub}</span>
          </div>
        </div>
        <button className="mc-brief-cta" type="button">
          See all 12 <McIcon name="arrow-right" />
        </button>
      </div>
      <div className="mc-brief-grid">
        {insights.map((ins, i) => (
          <div key={i} className="mc-insight" data-tone={ins.tone}>
            <div className="mc-insight-row">
              <div className="mc-insight-tag">
                <McIcon name={ins.icon} />
                {ins.tag}
              </div>
              <div className="mc-insight-time">{ins.time}</div>
            </div>
            <div
              className="mc-insight-text"
              dangerouslySetInnerHTML={{ __html: ins.text }}
            />
            <div className="mc-insight-actions">
              {ins.actions.map((a, j) => (
                <button
                  key={j}
                  type="button"
                  className={`mc-insight-act ${a.primary ? 'primary' : ''}`}
                >
                  <McIcon name={a.icon} />
                  {a.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

export default McBriefing

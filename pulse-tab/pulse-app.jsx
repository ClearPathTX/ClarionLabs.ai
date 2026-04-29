/* global React, MC_DATA, PULSE_DATA, MC_Header, MC_StatusStrip, MC_Footer, MC_Icon, Mark_LensAperture */
const { useState, useEffect } = React;
const Icon = window.MC_Icon;

/* =====================================================================
 * Pulse — header strip (collapsed)
 * ===================================================================== */
function PulseHeaderStrip() {
  return (
    <div className="pulse-strip">
      <div className="pulse-section-eyebrow">Pulse · Clarion's read on the business</div>
      <h1 className="pulse-section-title">Insights &amp; recommended actions</h1>
    </div>
  );
}

/* =====================================================================
 * Insight / Action card
 * ===================================================================== */
function PulseCard({ item, kind }) {
  return (
    <div className="pulse-card" data-tone={item.tone}>
      <div className="pulse-card-row">
        <span className="pulse-pill" data-tone={item.tone}>{item.tagLabel}</span>
        {item.source && kind === 'insight' && (
          <span className="pulse-source-pill" data-source={item.source}>{item.source}</span>
        )}
        <span className="pulse-card-row-spacer" />
        {kind === 'action' && item.urgency && (
          <span className="pulse-pill-urgency">{item.urgency}</span>
        )}
      </div>
      <h4 className="pulse-card-title">{item.title}</h4>
      <p className="pulse-card-body">{item.body}</p>
      {kind === 'action' && item.impact && (
        <div className="pulse-card-impact"><b>Impact</b>{item.impact}</div>
      )}
    </div>
  );
}

/* =====================================================================
 * Empty state for an empty source tab
 * ===================================================================== */
function PulseEmpty({ source, horizon }) {
  const horizonLabel = horizon === '7d' ? '7 days' : '30 days';
  return (
    <div className="pulse-empty">
      <div className="pulse-empty-eyebrow">Nothing flagged</div>
      <h3 className="pulse-empty-title">No takeaways yet for this window.</h3>
      <p className="pulse-empty-explain">
        Synth runs weekly and writes new {source.label} insights when at least one metric crosses
        a trend or alert band over the last {horizonLabel}. Nothing crossed this week —
        next refresh Monday 6:00 AM CT.
      </p>
      <div className="pulse-empty-meta">
        Last clean read · 3 days ago · No active recommendations
      </div>
    </div>
  );
}

/* =====================================================================
 * Lead surface — Insights & Recommended actions
 * ===================================================================== */
function PulseLeadSurface({ activeSource, setActiveSource, horizon, setHorizon, demo }) {
  // Source counts for tab badges (using the 30d set as canonical)
  const counts = PULSE_DATA.sources.map(s => {
    const d = PULSE_DATA.makeInsights(s.key, '30d', demo === 'opps-empty' && s.key === 'opps');
    return { ...s, n: d.insights.length + d.actions.length };
  });

  const isOpps = activeSource.key === 'opps';
  const empty = (demo === 'opps-empty' && isOpps);
  const data = PULSE_DATA.makeInsights(activeSource.key, horizon, empty);

  return (
    <section className="pulse-hero">
      <div className="pulse-hero-head">
        <div className="pulse-hero-head-l">
          <div className="pulse-hero-meta-row">
            <div className="pulse-hero-mark">
              <Mark_LensAperture ink="var(--accent-2)" accent="var(--accent-2)" size={22} />
            </div>
            <span className="pulse-eyebrow">Clarion's weekly synth · all platforms</span>
          </div>
          <h2 className="pulse-hero-title">
            {empty
              ? `Salesforce Opps · no signal this window`
              : `${data.insights.length} insight${data.insights.length === 1 ? '' : 's'} · ${data.actions.length} recommended action${data.actions.length === 1 ? '' : 's'}`}
          </h2>
        </div>
        <div className="pulse-hero-head-r">
          {data.generatedAgo && (
            <span className="pulse-gen">
              Generated {data.generatedAgo} ago
              <button className="pulse-gen-link">
                Open SynthReport <Icon name="arrow-right" />
              </button>
            </span>
          )}
          {!data.generatedAgo && (
            <span className="pulse-gen">Awaiting next synth · Monday 6:00 AM CT</span>
          )}
        </div>
      </div>

      <div className="pulse-hero-controls">
        <div className="pulse-tabs">
          {counts.map(s => (
            <button
              key={s.key}
              className={`pulse-tab ${activeSource.key === s.key ? 'on' : ''}`}
              onClick={() => setActiveSource(s)}
            >
              {s.label}
              <span className="pulse-tab-count">{s.n}</span>
            </button>
          ))}
        </div>
        <div className="pulse-horizon" role="group" aria-label="Time horizon">
          <button className={`pulse-horizon-btn ${horizon === '30d' ? 'on' : ''}`}
                  onClick={() => setHorizon('30d')}>30 days</button>
          <button className={`pulse-horizon-btn ${horizon === '7d' ? 'on' : ''}`}
                  onClick={() => setHorizon('7d')}>7 days</button>
        </div>
      </div>

      {empty ? (
        <PulseEmpty source={activeSource} horizon={horizon} />
      ) : (
        <div className="pulse-split">
          <div className="pulse-col">
            <div className="pulse-col-head">
              <span className="pulse-col-eyebrow">Insights</span>
              <span className="pulse-col-count">{data.insights.length} · what the data says</span>
            </div>
            {data.insights.map((it, i) => (
              <PulseCard key={i} item={it} kind="insight" />
            ))}
          </div>
          <div className="pulse-col">
            <div className="pulse-col-head">
              <span className="pulse-col-eyebrow">Recommended actions</span>
              <span className="pulse-col-count">{data.actions.length} · what to do next</span>
            </div>
            {data.actions.map((it, i) => (
              <PulseCard key={i} item={it} kind="action" />
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

/* =====================================================================
 * Daily briefings — densified strip
 * ===================================================================== */
function PulseBrief({ b }) {
  if (b.state === 'empty') {
    return (
      <article className="pulse-brief" data-state="empty">
        <div className="pulse-brief-row">
          <span className="pulse-source-pill" data-source={b.source}>{b.source}</span>
        </div>
        <div className="pulse-brief-empty-eyebrow">No brief today</div>
        <h4 className="pulse-brief-empty-title">{b.emptyTitle}</h4>
        <p className="pulse-brief-empty-body">{b.emptyExplain}</p>
        <div className="pulse-brief-foot">
          <span className="pulse-brief-stamp">Next read · Tomorrow 6:00 AM CT</span>
        </div>
      </article>
    );
  }

  return (
    <article className="pulse-brief" data-state={b.state}>
      <div className="pulse-brief-row">
        <span className="pulse-source-pill" data-source={b.source}>{b.source}</span>
        {b.state === 'watch' && <span className="pulse-watch">Watch</span>}
      </div>
      <h4 className="pulse-brief-headline">{b.headline}</h4>
      <p className="pulse-brief-body">{b.body}</p>
      <div className="pulse-brief-foot">
        <button className="pulse-brief-link">
          Read the full brief <Icon name="arrow-right" />
        </button>
        <span className="pulse-brief-stamp">Posted 6:14 AM</span>
      </div>
    </article>
  );
}

function PulseBriefings({ demo }) {
  const variant = demo === 'opps-empty' ? 'gads-empty' : 'loaded';
  const briefs = PULSE_DATA.makeBriefings(variant);
  return (
    <section className="pulse-briefs">
      <div className="pulse-briefs-head">
        <div className="pulse-briefs-head-l">
          <span className="pulse-section-eyebrow" style={{marginBottom: 0}}>Daily briefings · Today's overnight read</span>
          <h2 className="pulse-briefs-title">Three reads from last night</h2>
        </div>
        <span className="pulse-briefs-meta">Generated 6:14 AM CT · Wednesday April 29</span>
      </div>
      <div className="pulse-briefs-grid">
        {briefs.map((b, i) => <PulseBrief key={i} b={b} />)}
      </div>
    </section>
  );
}

/* =====================================================================
 * Pulse App — composes shell + lead surface + briefings
 * ===================================================================== */
function PulseApp() {
  const [mode, setMode] = useState('dark');
  const [demo, setDemo] = useState('loaded'); // 'loaded' | 'opps-empty'
  const [activeSource, setActiveSource] = useState(PULSE_DATA.sources[0]); // Google Ads
  const [horizon, setHorizon] = useState('30d');

  // When user toggles to the empty variant, jump to Salesforce Opps so the empty state is visible.
  useEffect(() => {
    if (demo === 'opps-empty') {
      setActiveSource(PULSE_DATA.sources.find(s => s.key === 'opps'));
    } else {
      setActiveSource(PULSE_DATA.sources.find(s => s.key === 'gads'));
    }
  }, [demo]);

  useEffect(() => {
    document.body.classList.remove('mc-mode-dark', 'mc-mode-light');
    document.body.classList.add(`mc-mode-${mode}`);
    document.body.dataset.weather = 'calm';
  }, [mode]);

  const now = new Date('2026-04-29T13:18:00');

  return (
    <div className="mc-shell" data-layout="stack">
      <window.MC_Header mode={mode} setMode={setMode} active="synth" />
      <window.MC_StatusStrip now={now} weather="calm" />
      <main className="mc-page">
        <PulseHeaderStrip />
        <PulseLeadSurface
          activeSource={activeSource}
          setActiveSource={setActiveSource}
          horizon={horizon}
          setHorizon={setHorizon}
          demo={demo}
        />
        <PulseBriefings demo={demo} />
      </main>
      <window.MC_Footer />

      <div className="pulse-demo-toggle" role="group" aria-label="Demo state">
        <button className={`pulse-demo-btn ${demo === 'loaded' ? 'on' : ''}`}
                onClick={() => setDemo('loaded')}>Loaded</button>
        <button className={`pulse-demo-btn ${demo === 'opps-empty' ? 'on' : ''}`}
                onClick={() => setDemo('opps-empty')}>Opps empty · No GAds brief</button>
      </div>
    </div>
  );
}

window.PulseApp = PulseApp;

/* Override the Header tab labels at runtime: the Mission Control header
 * shows "SynthReport" — for the Pulse page we want it to read "Pulse" and
 * stay highlighted. We do this by patching the rendered DOM after mount. */
window.applyPulseTabLabel = function() {
  const tabs = document.querySelectorAll('.mc-tabs .mc-tab');
  tabs.forEach(t => {
    if (t.textContent.trim() === 'SynthReport') {
      t.textContent = 'Pulse';
      t.setAttribute('href', '#');
    }
  });
};

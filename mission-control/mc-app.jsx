/* global React, MC_DATA, Mark_LensAperture */
const { useState, useEffect, useRef } = React;

/* Stable Lucide icon wrapper.
 * lucide.createIcons() REPLACES <i data-lucide> nodes with <svg> in-place,
 * which mutates the DOM out from under React. On the next reconciliation
 * (e.g. state toggle), React tries to remove the original <i> and crashes.
 * This component owns a stable <span> wrapper React never reaches inside,
 * and we manually inject/refresh the SVG markup on every render. */
function Icon({ name, className, style }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!ref.current || !window.lucide) return;
    // Build a fresh <i> inside our wrapper; lucide will replace it with svg.
    ref.current.innerHTML = `<i data-lucide="${name}"></i>`;
    window.lucide.createIcons({ icons: window.lucide.icons || undefined, root: ref.current });
  }, [name]);
  return <span ref={ref} className={className} style={{display:'inline-flex', ...(style||{})}} />;
}

/* =====================================================================
 * Header
 * ===================================================================== */
function Header({ mode, setMode }) {
  return (
    <header className="mc-head">
      <div className="mc-brand">
        <div className="mc-brand-mark">
          <Mark_LensAperture ink="var(--ink)" accent="var(--accent-2)" size={28} />
        </div>
        <div className="mc-brand-name">Clarion<span>Labs</span></div>
      </div>

      <div className="mc-tabs">
        <button className="mc-tab on">Command</button>
        <button className="mc-tab">Reports</button>
        <button className="mc-tab">Modules</button>
        <button className="mc-tab">Team</button>
      </div>

      <div className="mc-actions">
        <div className="mc-search">
          <Icon name="search" />
          <span>Search modules, clients, anomalies…</span>
          <span className="mc-search-kbd">⌘K</span>
        </div>
        <div className="mc-theme" role="group" aria-label="Theme">
          <button className={`mc-theme-btn ${mode === 'dark' ? 'on' : ''}`}
                  onClick={() => setMode('dark')} aria-label="Dark mode">
            <Icon name="moon" />
          </button>
          <button className={`mc-theme-btn ${mode === 'light' ? 'on' : ''}`}
                  onClick={() => setMode('light')} aria-label="Light mode">
            <Icon name="sun" />
          </button>
        </div>
        <button className="mc-icon-btn" aria-label="Notifications">
          <Icon name="bell" />
          <span className="mc-icon-btn-dot"></span>
        </button>
        <div className="mc-avatar">
          <div className="mc-avatar-img">{MC_DATA.user.initials}</div>
          <div className="mc-avatar-name">Kevin Rodriguez</div>
        </div>
      </div>
    </header>
  );
}

/* =====================================================================
 * Status strip — time anchor (always visible)
 * ===================================================================== */
function StatusStrip({ now, weather }) {
  const ctx = MC_DATA.context;
  const dayLabel = now.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });
  const timeLabel = now.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' });
  const stateLabel = weather === 'calm' ? 'All clear'
                    : weather === 'multi' ? '3 active alerts'
                    : '1 active alert';
  const stateTone = weather === 'calm' ? 'good' : 'bad';
  return (
    <div className="mc-status">
      <div className="mc-status-l">
        <div className="mc-status-cell">
          <span className="mc-live-dot" />
          <span>Live · <b>{dayLabel}</b></span>
        </div>
        <div className="mc-status-cell"><span><b>{timeLabel}</b> CT</span></div>
        <div className="mc-status-cell"><span>Window · <b>{ctx.window}</b></span></div>
        <div className="mc-status-cell" data-tone={stateTone}><span><b>{stateLabel}</b></span></div>
      </div>
      <div className="mc-status-r">
        <div className="mc-status-cell"><span><b>{ctx.sourceCount}</b> sources</span></div>
        <div className="mc-status-cell"><span><b>{ctx.clientCount}</b> clients</span></div>
        <div className="mc-status-cell"><span>Last sync · <b>14s ago</b></span></div>
      </div>
    </div>
  );
}

/* =====================================================================
 * Trajectory chart — the signature visualization
 * ===================================================================== */
function TrajectoryChart({ trajectoryKey }) {
  const t = MC_DATA.trajectories[trajectoryKey];
  const W = 640, H = 220, padL = 36, padR = 24, padT = 12, padB = 28;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;
  const xAt = (i) => padL + (i / (t.actual.length - 1)) * innerW;
  const yAt = (v) => padT + (1 - (v - t.yMin) / (t.yMax - t.yMin)) * innerH;

  const linePath = (arr) =>
    arr.map((v, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`).join(' ');
  const areaPath = (arr) =>
    `${linePath(arr)} L ${xAt(arr.length - 1).toFixed(1)} ${(padT + innerH).toFixed(1)} L ${padL} ${(padT + innerH).toFixed(1)} Z`;

  const hasSpike = t.spikeIndex >= 0 && t.spike;
  const spikeX = hasSpike ? xAt(t.spikeIndex) : 0;
  const spikeY = hasSpike ? yAt(t.actual[t.spikeIndex]) : 0;
  const nowX = xAt(t.nowIndex);
  const nowY = yAt(t.actual[t.nowIndex]);

  const [tab, setTab] = useState(t.rangeOptions[0]);
  useEffect(() => { setTab(t.rangeOptions[0]); }, [trajectoryKey]);

  /* color: rose for anomaly trajectories, teal for forward-looking */
  const isPositive = !hasSpike;
  const actualStroke = isPositive ? 'var(--accent)' : 'var(--accent-2)';
  const actualGradId = isPositive ? 'mc-pos-grad' : 'mc-actual-grad';

  return (
    <div className="mc-trajectory" data-mode={isPositive ? 'positive' : 'anomaly'}>
      <div className="mc-traj-head">
        <div className="mc-traj-title">
          <h3>{t.title}</h3>
          <p>{t.sub}</p>
        </div>
        <div className="mc-traj-tabs">
          {t.rangeOptions.map(r => (
            <button key={r} className={`mc-traj-tab ${tab === r ? 'on' : ''}`} onClick={() => setTab(r)}>{r}</button>
          ))}
        </div>
      </div>

      <div className="mc-traj-stage">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
          <defs>
            <linearGradient id="mc-actual-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%"  stopColor="var(--accent-2)" stopOpacity="0.55" />
              <stop offset="100%" stopColor="var(--accent-2)" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="mc-pos-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%"  stopColor="var(--accent)" stopOpacity="0.55" />
              <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
            </linearGradient>
            <linearGradient id="mc-base-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%"  stopColor="var(--ink-soft)" stopOpacity="0.18" />
              <stop offset="100%" stopColor="var(--ink-soft)" stopOpacity="0" />
            </linearGradient>
          </defs>

          {/* Horizontal grid lines */}
          <g className="mc-traj-grid">
            {[0,1,2,3,4].map(i => {
              const y = padT + (i / 4) * innerH;
              return <line key={i} x1={padL} x2={W - padR} y1={y} y2={y} />;
            })}
          </g>
          {/* Y axis labels */}
          {t.yLabels.map((lbl, i) => {
            const y = padT + ((4 - i) / 4) * innerH;
            return <text key={i} className="mc-traj-axis" x={padL - 8} y={y + 3} textAnchor="end">{lbl}</text>;
          })}
          {/* X axis labels */}
          {[0,6,12,18,23].map(i => (
            <text key={i} className="mc-traj-axis" x={xAt(i)} y={H - 8} textAnchor="middle">
              {i === 23 ? 'NOW' : `${i.toString().padStart(2,'0')}:00`}
            </text>
          ))}

          {/* Baseline */}
          <path d={areaPath(t.baseline)} className="mc-traj-area" fill="url(#mc-base-grad)" />
          <path d={linePath(t.baseline)} className="mc-traj-line" stroke="var(--ink-soft)" strokeOpacity="0.55" strokeDasharray="4 4" />

          {/* Actual */}
          <path d={areaPath(t.actual)} className="mc-traj-area" fill={`url(#${actualGradId})`} />
          <path d={linePath(t.actual)} className={`mc-traj-line ${isPositive ? '' : 'mc-traj-line-anom'}`} stroke={actualStroke} />

          {/* Now marker */}
          <line className="mc-traj-now" x1={nowX} x2={nowX} y1={padT} y2={padT + innerH} />
          <circle className="mc-traj-anchor-ring" cx={nowX} cy={nowY} r="9" />
          <circle className="mc-traj-anchor" cx={nowX} cy={nowY} r="3.5" fill={actualStroke} />

          {/* Spike marker */}
          {hasSpike && (
            <>
              <circle className="mc-traj-spike-ring" cx={spikeX} cy={spikeY} r="5" />
              <circle className="mc-traj-spike" cx={spikeX} cy={spikeY} r="5" />
            </>
          )}
        </svg>

        {hasSpike && (
          <div className="mc-traj-callout" style={{
            left: `${((spikeX - 12) / W) * 100}%`,
            top:  `${((spikeY + 14) / H) * 100}%`,
            transform: 'translate(-100%, 0)',
          }}>
            <div className="mc-traj-callout-tag">{t.spike.tag}</div>
            <div className="mc-traj-callout-msg" dangerouslySetInnerHTML={{__html: t.spike.msg}} />
          </div>
        )}

        {!hasSpike && t.foretell && (
          <div className="mc-traj-foretell" style={{
            left: `${((nowX - 8) / W) * 100}%`,
            top:  `${((nowY - 10) / H) * 100}%`,
            transform: 'translate(-100%, -100%)',
          }}>
            <div className="mc-traj-foretell-tag">↗ Forecast</div>
            <div className="mc-traj-foretell-msg" dangerouslySetInnerHTML={{__html: t.foretell}} />
          </div>
        )}
      </div>

      <div className="mc-traj-foot">
        <div className="mc-traj-legend">
          <div className="mc-traj-legend-item">
            <span className="mc-traj-legend-swatch" style={{background:'var(--ink-soft)', opacity: 0.55}} />
            Baseline · 7d avg
          </div>
          <div className="mc-traj-legend-item">
            <span className="mc-traj-legend-swatch" style={{background: actualStroke}} />
            {isPositive ? 'Actual · 14d' : 'Last 24h'}
          </div>
        </div>
        <div className="mc-traj-foot-meta">
          {isPositive
            ? <>Trend · <b className="mc-traj-foot-good">{t.deltaPct}</b> · forecast holding</>
            : <>Variance · <b className="mc-traj-foot-bad">{t.deltaPct}</b>{t.overspend ? <> · projected overspend <b>{t.overspend}</b></> : null}</>}
        </div>
      </div>
    </div>
  );
}

/* =====================================================================
 * Hero — greeting + asker
 * ===================================================================== */
function Hero({ weather }) {
  const copy = MC_DATA.heroCopy[weather];
  return (
    <section className="mc-hero">
      <div className="mc-hero-greet">
        <div className="mc-eyebrow">{copy.eyebrow}</div>
        <h1 className="mc-greet">
          {copy.line1.split(', ')[0]}, <em>{MC_DATA.user.name}</em>.<br/>
          <span>{copy.line2}{copy.pulse && <span className="mc-greet-pulse" />}</span>
        </h1>
        <div className="mc-hero-cta-row">
          {copy.pills.map((p, i) => (
            <button key={i} className="mc-cta-pill"><Icon name={p.icon} />{p.label}</button>
          ))}
        </div>
        <div className="mc-asker">
          <Icon name="sparkles" className="mc-ask-ic" />
          <input placeholder="Ask Clarion anything across all 9 sources…" />
          <span className="mc-asker-kbd">⏎</span>
          <button className="mc-asker-go">
            Ask <Icon name="arrow-right" />
          </button>
        </div>
      </div>
      <TrajectoryChart trajectoryKey={copy.trajectoryKey} />
    </section>
  );
}

/* =====================================================================
 * Briefing strip
 * ===================================================================== */
function Briefing({ weather }) {
  const copy = MC_DATA.heroCopy[weather];
  const insights = MC_DATA.insights[copy.briefKey];
  const titleByKey = {
    single: "Clarion's briefing",
    calm:   "What Clarion is watching",
    multi:  "Clarion's triage queue",
  };
  return (
    <section className="mc-brief" data-weather={weather}>
      <div className="mc-brief-head">
        <div className="mc-brief-head-l">
          <div className="mc-brief-head-mark">
            <Mark_LensAperture ink="var(--ink)" accent="var(--accent-2)" size={24} />
          </div>
          <div>
            <span className="mc-brief-title">{titleByKey[copy.briefKey]}</span>
            <span className="mc-brief-sub">{copy.briefSub}</span>
          </div>
        </div>
        <button className="mc-brief-cta">
          See all 12 <Icon name="arrow-right" />
        </button>
      </div>
      <div className="mc-brief-grid">
        {insights.map((ins, i) => (
          <div key={i} className="mc-insight" data-tone={ins.tone}>
            <div className="mc-insight-row">
              <div className="mc-insight-tag"><Icon name={ins.icon} />{ins.tag}</div>
              <div className="mc-insight-time">{ins.time}</div>
            </div>
            <div className="mc-insight-text" dangerouslySetInnerHTML={{__html: ins.text}} />
            <div className="mc-insight-actions">
              {ins.actions.map((a, j) => (
                <button key={j} className={`mc-insight-act ${a.primary ? 'primary' : ''}`}>
                  <Icon name={a.icon} />{a.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

/* =====================================================================
 * Module sparkline
 * ===================================================================== */
function ModuleSpark({ data, alert }) {
  const W = 200, H = 50;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;
  const xAt = (i) => (i / (data.length - 1)) * W;
  const yAt = (v) => H - ((v - min) / range) * (H - 6) - 3;
  const linePath = data.map((v, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L ${xAt(data.length - 1)} ${H} L 0 ${H} Z`;
  const lastX = xAt(data.length - 1);
  const lastY = yAt(data[data.length - 1]);
  const baseY = yAt(data[0]);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
      <line className="mc-mod-spark-baseline" x1="0" x2={W} y1={baseY} y2={baseY} />
      <path d={areaPath} className="mc-mod-spark-area"
            fill={alert ? 'var(--accent-2)' : 'var(--accent)'} />
      <path d={linePath} className="mc-mod-spark-line" />
      <circle cx={lastX - 1} cy={lastY} r="2.5"
              fill={alert ? 'var(--accent-2)' : 'var(--accent)'} />
    </svg>
  );
}

/* =====================================================================
 * Modules grid
 * ===================================================================== */
function Modules({ modules }) {
  const alertCount = modules.filter(m => m.state === 'alert').length;
  const watchCount = modules.filter(m => m.state === 'warning').length;
  const meta = alertCount > 0
    ? `${alertCount} alert${alertCount > 1 ? 's' : ''}${watchCount ? ` · ${watchCount} watch` : ''} · ordered by urgency`
    : '9 sources · all healthy';
  return (
    <section>
      <div className="mc-section-head">
        <div className="mc-section-head-l">
          <h2>Modules</h2>
          <span className="mc-section-head-meta">{meta}</span>
        </div>
        <div className="mc-section-head-r">
          <span className="mc-sort-pill on"><Icon name="alert-octagon" />Urgency</span>
          <span className="mc-sort-pill"><Icon name="layout-grid" />Category</span>
          <span className="mc-sort-pill"><Icon name="trending-up" />Δ</span>
        </div>
      </div>
      <div className="mc-mods">
        {modules.map(m => (
          <ModuleCard key={m.id} mod={m} />
        ))}
      </div>
    </section>
  );
}

function ModuleCard({ mod }) {
  const stateLabel = mod.state === 'alert' ? 'Alert' : mod.state === 'warning' ? 'Watch' : 'Healthy';
  const isAlert = mod.state === 'alert';
  const featured = mod.featured;
  return (
    <div className="mc-mod" data-state={mod.state} data-deltadir={mod.deltaDir} data-featured={featured ? '1' : '0'}>
      <div className="mc-mod-head">
        <div className="mc-mod-head-l">
          <div className="mc-mod-ic"><Icon name={mod.icon} /></div>
          <div className="mc-mod-name">
            {mod.name}
            <span>{mod.cat}</span>
          </div>
        </div>
        <div className="mc-mod-state">
          <span className="mc-mod-state-dot" />{stateLabel}
        </div>
      </div>

      <div className="mc-mod-metric">
        <span className="mc-mod-metric-value">
          {mod.metricPrefix}{mod.metric}
        </span>
        <span className="mc-mod-metric-unit">{mod.unit}</span>
        <span className="mc-mod-delta" style={{ marginLeft: 'auto' }}>
          <Icon name={mod.deltaIcon} />{mod.delta}
        </span>
      </div>

      {/* Featured cards skip the sparkline + alert detail because the hero/briefing
          already owns the story. They become compact status cards. */}
      {!featured && mod.spark && (
        <div className="mc-mod-spark">
          <ModuleSpark data={mod.spark} alert={isAlert} />
        </div>
      )}

      {featured && (
        <div className="mc-mod-featured-note">
          <Icon name="arrow-up" />
          <span>Owned by <b>{mod.windowLabel}</b> — see the briefing above</span>
        </div>
      )}

      <div className="mc-mod-foot">
        <div className="mc-mod-foot-meta">
          <span className="dot" />{mod.windowLabel} · {mod.foot}
        </div>
        {isAlert ? (
          <button className="mc-mod-alert-cta">
            <Icon name="search" />{mod.action}
          </button>
        ) : (
          <button className="mc-mod-foot-act">
            {mod.action} <Icon name="arrow-right" />
          </button>
        )}
      </div>
    </div>
  );
}

/* =====================================================================
 * Footer marker
 * ===================================================================== */
function Footer() {
  return (
    <footer className="mc-footer">
      <div className="mc-footer-l">
        <span><b>{MC_DATA.context.sourceCount}</b> sources</span>
        <span><b>{MC_DATA.context.clientCount}</b> clients</span>
        <span>Live</span>
      </div>
      <div className="mc-footer-r">
        <span>v 4.2 · regional</span>
        <span>Press <b>?</b> for shortcuts</span>
      </div>
    </footer>
  );
}

/* =====================================================================
 * App — theme controller + clock + weather state
 * ===================================================================== */
function App() {
  const [mode, setMode] = useState((window.MC_DEFAULTS && window.MC_DEFAULTS.mode) || 'dark');
  const [weather, setWeather] = useState((window.MC_DEFAULTS && window.MC_DEFAULTS.weather) || 'single');
  const [now, setNow] = useState(() => new Date(MC_DATA.context.clockISO));

  useEffect(() => {
    const id = setInterval(() => {
      setNow(prev => new Date(prev.getTime() + 60_000));
    }, 30_000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    document.body.classList.remove('mc-mode-dark', 'mc-mode-light');
    document.body.classList.add(`mc-mode-${mode}`);
  }, [mode]);

  useEffect(() => {
    document.body.dataset.weather = weather;
  }, [weather]);

  const modules = MC_DATA.makeModules(weather);

  return (
    <div className="mc-shell">
      <Header mode={mode} setMode={setMode} />
      <StatusStrip now={now} weather={weather} />
      <main className="mc-page">
        <Hero weather={weather} />
        <Briefing weather={weather} />
        <Modules modules={modules} />
      </main>
      <Footer />
      <Tweaks mode={mode} setMode={setMode} weather={weather} setWeather={setWeather} />
    </div>
  );
}

/* =====================================================================
 * Tweaks — design-system control panel (toggle from toolbar)
 * ===================================================================== */
function Tweaks({ mode, setMode, weather, setWeather }) {
  /* Persist changes to disk via the host so a refresh keeps the chosen state. */
  const persist = (edits) => {
    try { window.parent.postMessage({ type: '__edit_mode_set_keys', edits }, '*'); } catch (e) {}
  };
  const onWeather = (v) => { setWeather(v); persist({ weather: v }); };
  const onMode    = (v) => { setMode(v);    persist({ mode: v }); };
  return (
    <TweaksPanel title="Tweaks">
      <TweakSection label="Demo state">
        <TweakRadio
          label="Weather"
          value={weather}
          onChange={onWeather}
          options={[
            { label: 'Calm', value: 'calm' },
            { label: '1 alert', value: 'single' },
            { label: '3 alerts', value: 'multi' },
          ]}
        />
      </TweakSection>
      <TweakSection label="Theme">
        <TweakRadio
          label="Mode"
          value={mode}
          onChange={onMode}
          options={[
            { label: 'Dark', value: 'dark' },
            { label: 'Light', value: 'light' },
          ]}
        />
      </TweakSection>
    </TweaksPanel>
  );
}

window.MC_App = App;

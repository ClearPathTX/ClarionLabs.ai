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
function Header({ mode, setMode, active }) {
  /* `active` is one of: 'command' | 'synth' | 'modules' | 'team'.
     Defaults to 'command' so the existing page works unchanged. */
  const cur = active || 'command';
  return (
    <header className="mc-head">
      <a className="mc-brand" href="Command Center.html" style={{textDecoration:'none'}}>
        <div className="mc-brand-mark">
          <Mark_LensAperture ink="var(--ink)" accent="var(--accent-2)" size={28} />
        </div>
        <div className="mc-brand-name">Clarion<span>Labs</span></div>
      </a>

      <div className="mc-tabs">
        <a className={`mc-tab ${cur==='command'?'on':''}`} href="Command Center.html">Command</a>
        <a className={`mc-tab ${cur==='synth'?'on':''}`} href="#">SynthReport</a>
        <a className={`mc-tab ${cur==='modules'?'on':''}`} href="Modules.html">Modules</a>
        <a className={`mc-tab ${cur==='team'?'on':''}`} href="#">Team</a>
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
  // Anomaly trajectories use brand rose (the spike accent); positive uses teal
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
 * Hero — greeting only (chart now lives in workspace below)
 * ===================================================================== */
function HeroGreeting({ weather }) {
  const copy = MC_DATA.heroCopy[weather];
  return (
    <section className="mc-hero-greet-only">
      <div className="mc-hero-greet">
        <div className="mc-eyebrow">{copy.eyebrow}</div>
        <h1 className="mc-greet">
          {copy.line1.split(', ')[0]}, <em>{MC_DATA.user.name}</em>.{' '}
          <span>{copy.line2}{copy.pulse && <span className="mc-greet-pulse" />}</span>
        </h1>
        <div className="mc-hero-cta-row">
          {copy.pills.map((p, i) => (
            <button key={i} className="mc-cta-pill"><Icon name={p.icon} />{p.label}</button>
          ))}
        </div>
      </div>
    </section>
  );
}

/* =====================================================================
 * Mini sparkline for the metric strip
 * ===================================================================== */
function MiniSpark({ data, tone }) {
  const W = 180, H = 32;
  const min = Math.min(...data), max = Math.max(...data);
  const range = max - min || 1;
  const xAt = (i) => (i / (data.length - 1)) * W;
  const yAt = (v) => H - ((v - min) / range) * (H - 4) - 2;
  const linePath = data.map((v, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L ${xAt(data.length - 1)} ${H} L 0 ${H} Z`;
  const stroke = tone === 'bad' ? 'var(--accent-2)' : tone === 'good' ? 'var(--accent)' : 'var(--ink-soft)';
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="mc-mini-spark">
      <path d={areaPath} fill={stroke} fillOpacity="0.10" />
      <path d={linePath} fill="none" stroke={stroke} strokeWidth="1.5" />
    </svg>
  );
}

/* =====================================================================
 * Multi-metric trajectory strip — chart switcher
 * ===================================================================== */
function MetricStrip({ items, activeKey, onSelect }) {
  const trendArrow = (t) => t === 'up' || t === 'up-bad' ? '↗' : t === 'down-good' || t === 'down-bad' ? '↘' : '→';
  const trendTone = (t) => t === 'up-bad' || t === 'flat-bad' || t === 'down-bad' ? 'bad'
                          : t === 'down-good' || t === 'up' ? 'good' : 'flat';
  return (
    <div className="mc-strip">
      {items.map((m) => {
        const active = m.key === activeKey;
        const tone = trendTone(m.trend);
        return (
          <button key={m.key} className={`mc-strip-cell ${active ? 'on' : ''}`} onClick={() => onSelect(m.key)} data-tone={tone}>
            <div className="mc-strip-row">
              <span className="mc-strip-label">{m.label}</span>
              {active && <span className="mc-strip-now">NOW</span>}
            </div>
            <div className="mc-strip-value">
              <b>{m.value}</b>
              <span className="mc-strip-unit">{m.unit}</span>
            </div>
            <MiniSpark data={m.spark} tone={tone} />
            <div className="mc-strip-trend" data-tone={tone}>
              <span>{trendArrow(m.trend)}</span>{m.deltaPct}
            </div>
          </button>
        );
      })}
    </div>
  );
}

/* =====================================================================
 * Expanded Clarion Surface
 * ===================================================================== */
function ClarionSurface({ weather }) {
  const c = MC_DATA.clarionSurface[weather];
  const [draft, setDraft] = useState('');
  return (
    <section className="mc-clarion">
      <div className="mc-clarion-head">
        <div className="mc-clarion-mark">
          <Mark_LensAperture ink="var(--accent-2)" accent="var(--accent-2)" size={18} />
        </div>
        <div className="mc-clarion-title">
          <span className="mc-clarion-name">CLARION · YOUR AI ANALYST</span>
          <span className="mc-clarion-status" data-tone={c.statusTone}>
            <span className="mc-clarion-status-dot" />{c.statusLabel}
          </span>
        </div>
      </div>

      <div className="mc-clarion-insight">
        <div className="mc-clarion-asked">
          <Icon name="quote" className="mc-clarion-quote-ic" />
          <span><b>Asked {c.askedAt}</b> · {c.askedBy} — "{c.question}"</span>
        </div>
        <p className="mc-clarion-answer" dangerouslySetInnerHTML={{__html: c.answer}} />
      </div>

      <div className="mc-clarion-chips">
        {c.chips.map((ch, i) => (
          <button key={i} className="mc-clarion-chip">
            <Icon name={ch.icon} />{ch.label}
          </button>
        ))}
      </div>

      <div className="mc-asker mc-clarion-asker">
        <Icon name="sparkles" className="mc-ask-ic" />
        <input
          placeholder="Ask a follow-up…"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <span className="mc-asker-kbd">⏎</span>
        <button className="mc-asker-go">Ask <Icon name="arrow-right" /></button>
      </div>
    </section>
  );
}

/* =====================================================================
 * Today's Movement feed
 * ===================================================================== */
function MovementFeed({ weather }) {
  const items = MC_DATA.movementFeed[weather];
  const catTone = (cat) => {
    if (cat === 'PIPELINE') return 'pipeline';
    if (cat === 'SPEND') return 'spend';
    if (cat === 'VOICE') return 'voice';
    if (cat === 'VERIFY') return 'verify';
    if (cat === 'RHYTHM') return 'rhythm';
    if (cat === 'SYNC') return 'sync';
    return 'flat';
  };
  return (
    <section className="mc-movement">
      <div className="mc-panel-head">
        <div className="mc-panel-head-l">
          <h3>Today's movement</h3>
          <span className="mc-panel-head-sub">{items.length} events · since 9:00 AM</span>
        </div>
        <button className="mc-panel-head-btn">Full log <Icon name="arrow-right" /></button>
      </div>
      <ol className="mc-movement-list">
        {items.map((it, i) => (
          <li key={i} className="mc-movement-row">
            <span className="mc-movement-time">{it.time}</span>
            <span className="mc-movement-cat" data-cat={catTone(it.cat)}>{it.cat}</span>
            <span className="mc-movement-text" dangerouslySetInnerHTML={{__html: it.text}} />
            {it.tag && <span className="mc-movement-tag">{it.tag}</span>}
          </li>
        ))}
      </ol>
    </section>
  );
}

/* =====================================================================
 * Recommended Actions
 * ===================================================================== */
function RecommendedActions({ weather }) {
  const items = MC_DATA.recommended[weather];
  return (
    <section className="mc-recs">
      <div className="mc-panel-head">
        <div className="mc-panel-head-l">
          <h3>Recommended</h3>
          <span className="mc-panel-head-sub">RANKED BY IMPACT</span>
        </div>
        <button className="mc-panel-head-btn">All recs <Icon name="arrow-right" /></button>
      </div>
      <ol className="mc-recs-list">
        {items.map((r) => (
          <li key={r.rank} className="mc-rec">
            <div className="mc-rec-head">
              <span className="mc-rec-rank">#{r.rank}</span>
              <h4 className="mc-rec-title">{r.title}</h4>
            </div>
            <p className="mc-rec-reason" dangerouslySetInnerHTML={{__html: r.reason}} />
            <div className="mc-rec-impact">
              <Icon name={r.impactIcon} />
              <span><b>Impact</b> · {r.impact}</span>
            </div>
            <div className="mc-rec-actions">
              <button className="mc-rec-btn primary">
                <Icon name={r.primary.icon} />{r.primary.label}
              </button>
              <button className="mc-rec-btn ghost">Snooze</button>
            </div>
          </li>
        ))}
      </ol>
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
  const stateLabel = mod.state === 'alert' ? 'Alert'
                   : mod.state === 'warning' ? 'Watch'
                   : mod.variant === 'connect' ? 'Not connected'
                   : 'Healthy';
  const isAlert = mod.state === 'alert';
  const featured = mod.featured;
  const variant = mod.variant; // 'secondary' | 'connect' | 'compact' | undefined

  /* Persistent module-identity color drives the icon tile via inline style.
     Status (border / badge) is independent and lives in CSS via [data-state]. */
  const iconStyle = mod.idColor
    ? { '--id-color': mod.idColor, color: mod.idColor }
    : undefined;

  // Header is shared across all variants — logo-forward.
  // Subtitle: prefer mod.cat (category/type, e.g. "Paid · Facebook + Instagram").
  const Head = (
    <div className="mc-mod-head">
      <div className="mc-mod-head-l">
        <div className="mc-mod-ic" style={iconStyle}><Icon name={mod.icon} /></div>
        <div className="mc-mod-name">
          <strong>{mod.name}</strong>
          <span>{mod.cat}</span>
        </div>
      </div>
      <div className="mc-mod-state">
        <span className="mc-mod-state-dot" />{stateLabel}
      </div>
    </div>
  );

  /* ── Variant: connect (onboarding / no-data) ────────────────────── */
  if (variant === 'connect') {
    return (
      <div className="mc-mod" data-mod={mod.id} data-state="healthy" data-variant="connect" style={iconStyle}>
        {Head}
        <div className="mc-mod-connect-body">
          <div className="mc-mod-connect-msg" dangerouslySetInnerHTML={{__html: mod.connectMsg}} />
        </div>
        <button className="mc-mod-connect-cta">
          <Icon name="plug" />{mod.connectCta}
        </button>
      </div>
    );
  }

  /* ── Variant: compact (half-height heartbeat) ──────────────────── */
  if (variant === 'compact') {
    return (
      <div className="mc-mod" data-mod={mod.id} data-state={mod.state} data-variant="compact" style={iconStyle}>
        {Head}
        <div className="mc-mod-signal" dangerouslySetInnerHTML={{__html: mod.compactStat}} />
        <div className="mc-mod-foot">
          <button className="mc-mod-foot-act">Open <Icon name="arrow-right" /></button>
        </div>
      </div>
    );
  }

  /* ── Variant: secondary-signal (no primary KPI; queue stats) ───── */
  if (variant === 'secondary') {
    return (
      <div className="mc-mod" data-mod={mod.id} data-state={mod.state} data-variant="secondary" style={iconStyle}>
        {Head}
        <div className="mc-mod-signal"><b>{mod.title}</b></div>
        <div className="mc-mod-secondary-stats">
          {mod.secondaryStats.map((s, i) => (
            <div key={i} className="mc-mod-stat">
              <span className="mc-mod-stat-label">{s.label}</span>
              <span className="mc-mod-stat-value">{s.value}</span>
            </div>
          ))}
        </div>
        <div className="mc-mod-foot">
          <button className="mc-mod-foot-act">Open <Icon name="arrow-right" /></button>
        </div>
      </div>
    );
  }

  /* ── Standard module card — logo-forward.
   *    One-line signal: "<b>$19.10 CPM</b> · -2.1% · 14 campaigns".
   *    Sparkline only when shape genuinely tells the story
   *    (we set spark on the data side for Meta / GAds / Sync only). */
  const sigDelta = mod.delta || mod.deltaText;
  const sigMetric = (mod.metricPrefix || '') + (mod.metric || '');
  const sigUnit = mod.unit;
  const sigExtra = mod.signalExtra || mod.foot;
  return (
    <div className="mc-mod" data-mod={mod.id} data-state={mod.state} data-deltadir={mod.deltaDir} data-featured={featured ? '1' : '0'} style={iconStyle}>
      {Head}

      <div className="mc-mod-signal">
        {sigMetric && <b>{sigMetric}{sigUnit ? ` ${sigUnit}` : ''}</b>}
        {sigDelta && (<>
          <span className="mc-mod-signal-sep">·</span>
          <span className="mc-mod-signal-delta">{sigDelta}</span>
        </>)}
        {sigExtra && (<>
          <span className="mc-mod-signal-sep">·</span>
          <span>{sigExtra}</span>
        </>)}
      </div>

      {!featured && mod.spark && (
        <div className="mc-mod-spark">
          <ModuleSpark data={mod.spark} alert={isAlert} />
        </div>
      )}

      <div className="mc-mod-foot">
        <button className="mc-mod-foot-act">
          Open <Icon name="arrow-right" />
        </button>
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
  const [layout, setLayout] = useState((window.MC_DEFAULTS && window.MC_DEFAULTS.layout) || 'stack');
  const [now, setNow] = useState(() => new Date(MC_DATA.context.clockISO));

  /* Active trajectory key — defaults to the weather's hero trajectory but
     the metric strip can swap it. Reset whenever weather changes. */
  const defaultTrajKey = MC_DATA.heroCopy[weather].trajectoryKey;
  const [trajKey, setTrajKey] = useState(defaultTrajKey);
  useEffect(() => { setTrajKey(MC_DATA.heroCopy[weather].trajectoryKey); }, [weather]);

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

  useEffect(() => {
    document.body.dataset.layout = layout;
  }, [layout]);

  const modules = MC_DATA.makeModules(weather);
  const stripItems = MC_DATA.metricStrip[weather];

  /* Build the strip ordering: active trajectory first, then the rest. */
  const orderedStrip = (() => {
    const found = stripItems.find(s => s.key === trajKey);
    const rest  = stripItems.filter(s => s.key !== trajKey);
    return found ? [found, ...rest] : stripItems;
  })();

  return (
    <div className="mc-shell" data-layout={layout}>
      <Header mode={mode} setMode={setMode} active="command" />
      <StatusStrip now={now} weather={weather} />
      <main className="mc-page" data-layout={layout}>
        <HeroGreeting weather={weather} />

        {layout === 'grid' ? (
          /* ── TWEAK B · WORKSPACE GRID ───────────────────────────── */
          <div className="mc-grid">
            <div className="mc-grid-row mc-grid-row-1">
              <div className="mc-grid-cell span-8"><TrajectoryChart trajectoryKey={trajKey} /></div>
              <div className="mc-grid-cell span-4"><RecommendedActions weather={weather} /></div>
            </div>
            <div className="mc-grid-row">
              <div className="mc-grid-cell span-12"><MetricStrip items={orderedStrip} activeKey={trajKey} onSelect={setTrajKey} /></div>
            </div>
            <div className="mc-grid-row mc-grid-row-2">
              <div className="mc-grid-cell span-8"><ClarionSurface weather={weather} /></div>
              <div className="mc-grid-cell span-4"><MovementFeed weather={weather} /></div>
            </div>
            <div className="mc-grid-row">
              <div className="mc-grid-cell span-12"><Briefing weather={weather} /></div>
            </div>
          </div>
        ) : (
          /* ── TWEAK A · VERTICAL STACK ───────────────────────────── */
          <div className="mc-stack">
            <div className="mc-stack-row mc-stack-2col">
              <div className="mc-stack-cell-main"><TrajectoryChart trajectoryKey={trajKey} /></div>
              <div className="mc-stack-cell-side"><ClarionSurface weather={weather} /></div>
            </div>
            <div className="mc-stack-row">
              <MetricStrip items={orderedStrip} activeKey={trajKey} onSelect={setTrajKey} />
            </div>
            <div className="mc-stack-row">
              <Briefing weather={weather} />
            </div>
            <div className="mc-stack-row mc-stack-2col">
              <div className="mc-stack-cell-main"><MovementFeed weather={weather} /></div>
              <div className="mc-stack-cell-side"><RecommendedActions weather={weather} /></div>
            </div>
          </div>
        )}

        <Modules modules={modules} />
      </main>
      <Footer />
      <Tweaks mode={mode} setMode={setMode} weather={weather} setWeather={setWeather} layout={layout} setLayout={setLayout} />
    </div>
  );
}

/* =====================================================================
 * Tweaks — design-system control panel (toggle from toolbar)
 * ===================================================================== */
function Tweaks({ mode, setMode, weather, setWeather, layout, setLayout }) {
  /* Persist changes to disk via the host so a refresh keeps the chosen state. */
  const persist = (edits) => {
    try { window.parent.postMessage({ type: '__edit_mode_set_keys', edits }, '*'); } catch (e) {}
  };
  const onWeather = (v) => { setWeather(v); persist({ weather: v }); };
  const onMode    = (v) => { setMode(v);    persist({ mode: v }); };
  const onLayout  = (v) => { setLayout(v);  persist({ layout: v }); };
  return (
    <TweaksPanel title="Tweaks">
      <TweakSection label="Layout">
        <TweakRadio
          label="Arrangement"
          value={layout}
          onChange={onLayout}
          options={[
            { label: 'Stack',     value: 'stack' },
            { label: 'Workspace', value: 'grid' },
          ]}
        />
      </TweakSection>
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
window.MC_Header = Header;
window.MC_Footer = Footer;
window.MC_Icon   = Icon;
window.MC_Tweaks = Tweaks;
window.MC_StatusStrip = StatusStrip;
window.MC_TrajectoryChart = TrajectoryChart;
window.MC_HeroGreeting = HeroGreeting;

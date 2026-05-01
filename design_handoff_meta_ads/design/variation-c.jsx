// Meta Ads — Variation C · Motion Data
// Live-feel layout: animated counters, hover-reveal sparklines, live activity stream,
// radial performance wheel, creative grid with hover-play, and scrolling ticker.

const { useState: useMAC, useEffect: useMACE, useRef: useMACR } = React;

function AnimatedCount({ to, format = v => v, duration = 900, className, style }) {
  const [v, setV] = useMAC(0);
  useMACE(() => {
    let raf, start;
    const tick = (t) => {
      if (!start) start = t;
      const p = Math.min((t - start) / duration, 1);
      const eased = 1 - Math.pow(1 - p, 3);
      setV(to * eased);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <span className={className} style={style}>{format(v)}</span>;
}

function LiveKPI({ label, value, suffix = '', decimals = 0, delta, dir, icon, accent = '#0080ff', spark }) {
  const [hover, setHover] = useMAC(false);
  return (
    <div className="ma-kpi" style={{ '--accent': accent }} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div className="ma-kpi-label">{label}</div>
        {icon && <div className="ma-kpi-icon" style={{ color: accent, borderColor: accent + '55', background: accent + '1A' }}><MAIcon name={icon} size={14} /></div>}
      </div>
      <div className="ma-kpi-value ma-mono">
        {suffix === '$' && '$'}
        <AnimatedCount to={value} format={v => v.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })} />
        {suffix !== '$' && suffix}
      </div>
      {delta && (
        <div className={`ma-kpi-delta ${dir === 'up' ? 'ma-up' : dir === 'down' ? 'ma-down' : 'ma-warn'}`}>
          <MAIcon name={dir === 'up' ? 'trending-up' : 'trending-down'} size={12} />{delta}
        </div>
      )}
      {spark && (
        <div style={{ position: 'absolute', right: 12, bottom: 10, opacity: hover ? 1 : 0.35, transition: 'opacity .25s' }}>
          <MASpark data={spark} color={accent} width={110} height={32} />
        </div>
      )}
    </div>
  );
}

function VariationC() {
  const [tab, setTab] = useMAC('pulse');
  const tabs = [
    { id: 'pulse', label: 'Pulse', icon: 'activity' },
    { id: 'campaigns', label: 'Campaigns', icon: 'megaphone' },
    { id: 'creative', label: 'Creative', icon: 'image' },
    { id: 'audiences', label: 'Audiences', icon: 'users' },
    { id: 'ai', label: 'Clarion AI', icon: 'sparkles' },
  ];

  return (
    <div className="ma ma-C">
      <MATopbar
        title="Meta Ads · Pulse"
        subtitle="LIVE PERFORMANCE · AUTO-REFRESH 30s"
        tabs={tabs}
        activeTab={tab}
        onTab={setTab}
        right={<span className="ma-pill ma-pill-ok" style={{ padding: '5px 10px' }}><span className="ma-live" />LIVE</span>}
      />

      {/* Ticker */}
      <Ticker />

      <div className="ma-page ma-motion">
        {/* Live KPIs */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <div className="ma-sec-head" style={{ margin: 0 }}>
            <h2>Today</h2>
            <p style={{ color: '#00e6e6' }}>● streaming · Oct 22, 2024</p>
          </div>
          <div style={{ fontSize: 11, color: '#8b95a5', fontFamily: 'JetBrains Mono' }}>Last event 14s ago</div>
        </div>

        <div className="ma-kpi-row" style={{ gridTemplateColumns: 'repeat(5, 1fr)', marginBottom: 22 }}>
          <LiveKPI label="Spend today" value={1842} suffix="$" decimals={0} delta="+$412 vs yesterday" dir="up" icon="dollar-sign" accent="#0080ff" spark={[220,280,340,420,510,640,780,920,1080,1240,1420,1620,1842]} />
          <LiveKPI label="Impressions" value={94820} delta="+8.2%" dir="up" icon="eye" accent="#00e6e6" spark={[12,18,22,28,34,42,48,56,62,71,78,86,94]} />
          <LiveKPI label="Clicks / hr" value={184} delta="+12 this hour" dir="up" icon="mouse-pointer-click" accent="#a855f7" spark={[140,152,168,172,158,164,178,182,184,192,188,196,184]} />
          <LiveKPI label="Leads today" value={28} delta="+4 vs yday" dir="up" icon="user-plus" accent="#6B9D3E" spark={[2,3,5,7,10,12,14,17,19,21,24,26,28]} />
          <LiveKPI label="CPL today" value={65.79} suffix="$" decimals={2} delta="-$8.41" dir="down" icon="target" accent="#00e6e6" spark={[98,94,89,86,82,78,76,72,70,68,66,65,65]} />
        </div>

        {/* Radial + live stream */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, marginBottom: 22 }}>
          <PerformanceRadial />
          <LiveActivityStream />
        </div>

        {/* Creative grid */}
        <div className="ma-sec-head">
          <h2>Creative · Today</h2>
          <div className="ma-sec-rule" />
          <p>Hover to preview · sorted by momentum</p>
        </div>
        <CreativeGrid />

        {/* Hourly wave */}
        <div style={{ marginTop: 22 }}>
          <HourlyWave />
        </div>
      </div>
    </div>
  );
}

function Ticker() {
  const items = [
    { label: 'Reels · Testimonial 30s', stat: 'CTR 4.82% ↑', color: '#9ccc65' },
    { label: 'Lookalike 1%', stat: 'Freq 4.8 ⚠', color: '#f5c85d' },
    { label: 'Detox Conv', stat: '12 leads/hr', color: '#00e6e6' },
    { label: 'Family · Reels', stat: 'Under-pacing -52%', color: '#ff8a8a' },
    { label: 'Women 35-44', stat: 'CPL $64 ↓', color: '#9ccc65' },
    { label: 'iOS 18 attribution', stat: 'Gap 22%', color: '#f5c85d' },
    { label: 'Stories placement', stat: 'CPM -14%', color: '#7fc0ff' },
  ];
  // Duplicate for seamless loop
  const loop = [...items, ...items];
  return (
    <div style={{ overflow: 'hidden', borderBottom: '1px solid rgba(0,230,230,0.18)', background: 'rgba(10,14,20,0.85)', backdropFilter: 'blur(8px)' }}>
      <div style={{ display: 'flex', gap: 32, padding: '10px 0', whiteSpace: 'nowrap', animation: 'ma-ticker 50s linear infinite', width: 'max-content' }}>
        {loop.map((i, idx) => (
          <span key={idx} style={{ display: 'inline-flex', gap: 8, alignItems: 'center', fontSize: 12 }}>
            <span style={{ width: 6, height: 6, borderRadius: '50%', background: i.color, boxShadow: `0 0 6px ${i.color}` }} />
            <span style={{ color: '#b8c1cc' }}>{i.label}</span>
            <span className="ma-mono" style={{ color: i.color }}>{i.stat}</span>
            <span style={{ color: 'rgba(139,149,165,0.35)', marginLeft: 16 }}>◆</span>
          </span>
        ))}
      </div>
      <style>{`@keyframes ma-ticker { from { transform: translateX(0); } to { transform: translateX(-50%); } }`}</style>
    </div>
  );
}

function PerformanceRadial() {
  // Concentric rings — one per metric
  const rings = [
    { label: 'Spend pacing', value: 71, color: '#0080ff', display: '71%' },
    { label: 'CTR target', value: 121, color: '#00e6e6', display: '1.94%' },
    { label: 'Lead goal', value: 87, color: '#6B9D3E', display: '412/475' },
    { label: 'ROAS target', value: 114, color: '#a855f7', display: '3.41×' },
  ];
  const center = 160, size = 320;
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Performance wheel</h3><p>Progress toward monthly targets</p></div>
        <span className="ma-pill ma-pill-info">Day 22/31</span>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 24, alignItems: 'center' }}>
        <svg viewBox={`0 0 ${size} ${size}`} width="100%" style={{ maxWidth: 280 }}>
          {rings.map((r, i) => {
            const radius = 140 - i * 24;
            const c = 2 * Math.PI * radius;
            const pct = Math.min(r.value / 100, 1.25);
            return (
              <g key={r.label}>
                <circle cx={center} cy={center} r={radius} fill="none" stroke="rgba(30,58,95,0.35)" strokeWidth="10" />
                <circle
                  cx={center} cy={center} r={radius}
                  fill="none" stroke={r.color} strokeWidth="10" strokeLinecap="round"
                  strokeDasharray={`${c * pct} ${c}`}
                  transform={`rotate(-90 ${center} ${center})`}
                  style={{ filter: `drop-shadow(0 0 6px ${r.color}66)` }}
                />
              </g>
            );
          })}
          <text x={center} y={center - 4} fill="#fff" fontSize="28" fontWeight="700" textAnchor="middle" fontFamily="JetBrains Mono">78</text>
          <text x={center} y={center + 16} fill="#8b95a5" fontSize="10" letterSpacing="2" textAnchor="middle">HEALTH</text>
        </svg>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {rings.map(r => (
            <div key={r.label} style={{ display: 'grid', gridTemplateColumns: '12px 1fr auto', gap: 10, alignItems: 'center' }}>
              <span style={{ width: 10, height: 10, borderRadius: 3, background: r.color, boxShadow: `0 0 6px ${r.color}` }} />
              <span style={{ fontSize: 12, color: '#e6edf3' }}>{r.label}</span>
              <span className="ma-mono" style={{ fontSize: 13, color: '#fff' }}>{r.display}</span>
            </div>
          ))}
          <div style={{ marginTop: 6, padding: 10, background: 'rgba(107,157,62,0.1)', border: '1px solid rgba(107,157,62,0.3)', borderRadius: 8, fontSize: 11, color: '#b8c1cc' }}>
            3 of 4 targets on track. Lead goal slightly behind pace — scaling Reels should close gap.
          </div>
        </div>
      </div>
    </div>
  );
}

function LiveActivityStream() {
  const initial = [
    { t: 'Now', type: 'lead', msg: 'New lead · Detox · Conv', campaign: 'Serenity Springs', color: '#6B9D3E', icon: 'user-plus' },
    { t: '32s', type: 'lead', msg: 'New lead · Family Program', campaign: 'Retargeting · Video', color: '#6B9D3E', icon: 'user-plus' },
    { t: '1m', type: 'click', msg: 'Click spike · +42% in 5m', campaign: 'Brand · IG', color: '#00e6e6', icon: 'trending-up' },
    { t: '3m', type: 'win', msg: 'Testimonial beat CPL target', campaign: 'Reels · 30s', color: '#9ccc65', icon: 'sparkles' },
    { t: '5m', type: 'lead', msg: 'New lead · Outpatient', campaign: 'Lookalike 1%', color: '#6B9D3E', icon: 'user-plus' },
    { t: '8m', type: 'alert', msg: 'Frequency crossed 4.5', campaign: 'Lookalike 1%', color: '#f5c85d', icon: 'alert-triangle' },
    { t: '11m', type: 'click', msg: 'CTR rose 0.2pp on Reels', campaign: 'Family · UGC', color: '#00e6e6', icon: 'mouse-pointer-click' },
    { t: '14m', type: 'lead', msg: 'New lead · Qualified', campaign: 'Detox · Conv', color: '#6B9D3E', icon: 'user-plus' },
    { t: '18m', type: 'action', msg: 'AI paused 2 ads · CPL >$200', campaign: 'Healing variants', color: '#a855f7', icon: 'wand-2' },
  ];
  return (
    <div className="ma-panel" style={{ padding: 0, display: 'flex', flexDirection: 'column' }}>
      <div className="ma-panel-head" style={{ padding: '22px 22px 14px', marginBottom: 0, borderBottom: '1px solid rgba(30,58,95,0.3)' }}>
        <div><h3>Live activity</h3><p>Streaming events from Meta + CRM</p></div>
        <span className="ma-pill ma-pill-ok" style={{ padding: '4px 10px' }}><span className="ma-live" />LIVE</span>
      </div>
      <div style={{ padding: '8px 22px 16px', maxHeight: 340, overflow: 'hidden', position: 'relative' }}>
        {initial.map((e, i) => (
          <div key={i} style={{ display: 'grid', gridTemplateColumns: '32px 1fr auto', gap: 12, padding: '10px 0', borderBottom: i < initial.length - 1 ? '1px solid rgba(30,58,95,0.2)' : 'none', alignItems: 'center', opacity: i === 0 ? 1 : Math.max(0.4, 1 - i * 0.08), animation: i === 0 ? 'ma-fade-in 600ms ease' : 'none' }}>
            <div style={{ width: 28, height: 28, borderRadius: 8, background: e.color + '1A', border: `1px solid ${e.color}55`, color: e.color, display: 'grid', placeItems: 'center' }}>
              <MAIcon name={e.icon} size={13} />
            </div>
            <div>
              <div style={{ fontSize: 12.5, color: '#fff', fontWeight: 500 }}>{e.msg}</div>
              <div style={{ fontSize: 10.5, color: '#8b95a5' }}>{e.campaign}</div>
            </div>
            <span className="ma-mono" style={{ fontSize: 10.5, color: '#8b95a5', textAlign: 'right' }}>{e.t}</span>
          </div>
        ))}
        <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none', background: 'linear-gradient(180deg, transparent 60%, rgba(15,20,25,0.95) 100%)' }} />
      </div>
      <style>{`@keyframes ma-fade-in { from { opacity: 0; transform: translateX(-6px); } to { opacity: 1; transform: none; } }`}</style>
    </div>
  );
}

function CreativeGrid() {
  const creatives = [
    { title: '"You\'re not alone"', format: 'Reels · 30s', cpl: '$54.12', ctr: '4.82%', leads: 118, trend: 'hot', delta: '+18%', seed: 2, isVideo: true },
    { title: '"Healing starts here"', format: 'Carousel', cpl: '$71.40', ctr: '3.18%', leads: 82, trend: 'steady', delta: '+4%', seed: 4 },
    { title: '"One call away"', format: 'Static 1:1', cpl: '$82.91', ctr: '2.41%', leads: 64, trend: 'steady', delta: '-1%', seed: 1 },
    { title: 'Family · UGC', format: 'Stories 9:16', cpl: '$94.08', ctr: '2.08%', leads: 48, trend: 'hot', delta: '+22%', seed: 5, isVideo: true },
    { title: 'Detox · Motion', format: 'Feed · Video', cpl: '$108.21', ctr: '1.74%', leads: 32, trend: 'cool', delta: '-14%', seed: 3, isVideo: true },
    { title: 'Outpatient · Flow', format: 'Feed · Static', cpl: '$121.40', ctr: '1.52%', leads: 24, trend: 'cool', delta: '-8%', seed: 6 },
  ];
  const trendColor = { hot: '#ff6b6b', steady: '#00e6e6', cool: '#8b95a5' };
  const trendLabel = { hot: 'HOT', steady: 'STEADY', cool: 'COOLING' };
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 14 }}>
      {creatives.map((c, i) => (
        <div key={i} className="ma-panel" style={{ padding: 14, transition: 'all .25s', cursor: 'pointer' }}
             onMouseEnter={e => { e.currentTarget.style.borderColor = 'rgba(0,230,230,0.5)'; e.currentTarget.style.transform = 'translateY(-2px)'; }}
             onMouseLeave={e => { e.currentTarget.style.borderColor = 'rgba(30,58,95,0.3)'; e.currentTarget.style.transform = 'none'; }}>
          <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
            <MACreative seed={c.seed} isVideo={c.isVideo} size={58} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 13, color: '#fff', fontWeight: 500, marginBottom: 2 }}>{c.title}</div>
              <div style={{ fontSize: 10.5, color: '#8b95a5' }}>{c.format}</div>
            </div>
            <span style={{ fontSize: 9.5, padding: '3px 7px', borderRadius: 4, background: trendColor[c.trend] + '22', color: trendColor[c.trend], border: `1px solid ${trendColor[c.trend]}55`, letterSpacing: '0.12em', fontWeight: 600 }}>{trendLabel[c.trend]}</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginTop: 14, paddingTop: 12, borderTop: '1px solid rgba(30,58,95,0.3)' }}>
            <div>
              <div style={{ fontSize: 9, color: '#8b95a5', letterSpacing: '0.12em', textTransform: 'uppercase' }}>CPL</div>
              <div className="ma-mono" style={{ fontSize: 14, color: '#00e6e6', fontWeight: 600 }}>{c.cpl}</div>
            </div>
            <div>
              <div style={{ fontSize: 9, color: '#8b95a5', letterSpacing: '0.12em', textTransform: 'uppercase' }}>CTR</div>
              <div className="ma-mono" style={{ fontSize: 14, color: '#fff', fontWeight: 600 }}>{c.ctr}</div>
            </div>
            <div>
              <div style={{ fontSize: 9, color: '#8b95a5', letterSpacing: '0.12em', textTransform: 'uppercase' }}>Leads</div>
              <div className="ma-mono" style={{ fontSize: 14, color: '#fff', fontWeight: 600 }}>{c.leads} <span style={{ fontSize: 10, color: c.delta.startsWith('+') ? '#9ccc65' : '#ff8a8a' }}>{c.delta}</span></div>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function HourlyWave() {
  // 24 hours of spend
  const hours = Array.from({ length: 24 }, (_, i) => {
    const base = 40 + 60 * Math.sin((i - 8) / 24 * Math.PI * 2) + Math.random() * 20;
    return Math.max(15, Math.round(base));
  });
  const leads = hours.map(h => Math.round(h * (0.15 + Math.random() * 0.15)));
  const W = 960, H = 200, pad = 24;
  const max = Math.max(...hours);
  const maxL = Math.max(...leads);
  const bw = (W - pad * 2) / 24 - 4;
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Hourly momentum · Today</h3><p>Spend bars · lead overlay · midnight to now</p></div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: '#b8c1cc' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 6, background: '#0080ff' }} />Spend</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 2, background: '#00e6e6' }} />Leads</span>
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H}>
        <defs>
          <linearGradient id="gCbar" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#0080ff" /><stop offset="100%" stopColor="#0080ff" stopOpacity="0.2" /></linearGradient>
        </defs>
        {[0.25, 0.5, 0.75, 1].map(t => <line key={t} x1={pad} x2={W - pad} y1={pad + (H - pad * 2) * t} y2={pad + (H - pad * 2) * t} stroke="rgba(255,255,255,0.04)" />)}
        {hours.map((v, i) => {
          const x = pad + i * (bw + 4);
          const h = (v / max) * (H - pad * 2);
          const live = i === 14; // current hour
          return (
            <g key={i}>
              <rect x={x} y={H - pad - h} width={bw} height={h} fill="url(#gCbar)" rx="2" opacity={live ? 1 : 0.85} />
              {live && <rect x={x - 1} y={H - pad - h - 1} width={bw + 2} height={h + 2} fill="none" stroke="#00e6e6" strokeWidth="1.5" rx="2" />}
            </g>
          );
        })}
        {/* Lead line */}
        <path
          d={leads.map((v, i) => {
            const x = pad + i * (bw + 4) + bw / 2;
            const y = H - pad - (v / maxL) * (H - pad * 2);
            return `${i === 0 ? 'M' : 'L'}${x},${y}`;
          }).join(' ')}
          fill="none" stroke="#00e6e6" strokeWidth="2" strokeDasharray="4 3"
        />
        {/* Hour labels */}
        {[0, 6, 12, 18, 23].map(i => {
          const x = pad + i * (bw + 4) + bw / 2;
          return <text key={i} x={x} y={H - 6} textAnchor="middle" fontSize="10" fill="#8b95a5" fontFamily="JetBrains Mono">{i === 0 ? '00:00' : i === 23 ? 'NOW' : `${i}:00`}</text>;
        })}
      </svg>
    </div>
  );
}

Object.assign(window, { VariationC });

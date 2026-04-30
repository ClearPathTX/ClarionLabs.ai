// Meta primitives — tiny reusable UI bits shared by all 3 variations.
// Load AFTER design-canvas.jsx. Depends on window.React + lucide.
const { useState: useMAState, useEffect: useMAEffect, useMemo: useMAMemo } = React;
const MAIcon = ({ name, size = 14, color, style }) => {
  const ref = React.useRef(null);
  React.useEffect(() => { if (window.lucide && ref.current) window.lucide.createIcons({ nameAttr: 'data-lucide', attrs: {}, icons: window.lucide.icons, name, target: ref.current }); }, [name]);
  return <i ref={ref} data-lucide={name} style={{ width: size, height: size, color, display: 'inline-flex', ...style }} />;
};

// Sparkline — smoothed SVG, optional fill
function MASpark({ data, color = '#00e6e6', height = 22, width = 80, fill = true, dashed = false }) {
  const max = Math.max(...data), min = Math.min(...data);
  const W = width, H = height, pad = 2;
  const xs = (i) => pad + (i * (W - pad * 2)) / (data.length - 1);
  const ys = (v) => H - pad - ((v - min) * (H - pad * 2)) / Math.max(max - min, 0.0001);
  const d = data.map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`).join(' ');
  const area = `${d} L${xs(data.length-1)},${H-pad} L${pad},${H-pad} Z`;
  const gid = 'mas-' + Math.random().toString(36).slice(2, 9);
  return (
    <svg width={W} height={H} className="ma-spark" viewBox={`0 0 ${W} ${H}`}>
      {fill && <defs><linearGradient id={gid} x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor={color} stopOpacity="0.35" /><stop offset="100%" stopColor={color} stopOpacity="0" /></linearGradient></defs>}
      {fill && <path d={area} fill={`url(#${gid})`} />}
      <path d={d} fill="none" stroke={color} strokeWidth="1.5" strokeDasharray={dashed ? '3 2' : ''} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

// Bars for budget pacing
function MABars({ data, color = '#0080ff', width = 80, height = 22 }) {
  const max = Math.max(...data);
  const bw = (width - (data.length - 1) * 2) / data.length;
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {data.map((v, i) => {
        const h = (v / max) * (height - 2);
        return <rect key={i} x={i * (bw + 2)} y={height - h} width={bw} height={h} fill={color} opacity={0.4 + 0.6 * (v / max)} rx="1" />;
      })}
    </svg>
  );
}

// Donut
function MADonut({ value, max = 100, size = 72, color = '#00e6e6', label, sub }) {
  const r = size / 2 - 6;
  const c = 2 * Math.PI * r;
  const pct = Math.min(value / max, 1);
  return (
    <div style={{ position: 'relative', width: size, height: size, display: 'grid', placeItems: 'center' }}>
      <svg width={size} height={size} style={{ transform: 'rotate(-90deg)' }}>
        <circle cx={size/2} cy={size/2} r={r} fill="none" stroke="rgba(30,58,95,0.4)" strokeWidth="5" />
        <circle cx={size/2} cy={size/2} r={r} fill="none" stroke={color} strokeWidth="5" strokeLinecap="round" strokeDasharray={`${c * pct} ${c}`} style={{ transition: 'stroke-dasharray .6s ease' }} />
      </svg>
      <div style={{ position: 'absolute', textAlign: 'center', lineHeight: 1.1 }}>
        <div style={{ fontSize: 15, fontWeight: 700, color: '#fff', fontFamily: 'JetBrains Mono' }}>{label}</div>
        {sub && <div style={{ fontSize: 9, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>{sub}</div>}
      </div>
    </div>
  );
}

// Creative thumbnails — fake "image" using SVG gradient + shapes
function MACreative({ seed = 1, isVideo = false, size = 52 }) {
  const palettes = [
    ['#1e3a5f','#0080ff','#00e6e6'],
    ['#2d1b4e','#a855f7','#ec4899'],
    ['#1e4e3a','#6B9D3E','#00e6e6'],
    ['#4e2d1b','#f5c85d','#ec4899'],
    ['#1e2a4e','#0080ff','#a855f7'],
    ['#4e1b2d','#ff6b6b','#f5c85d'],
    ['#1b3e4e','#00e6e6','#6B9D3E'],
  ];
  const p = palettes[seed % palettes.length];
  const gid = 'cg-' + seed;
  return (
    <div className="ma-thumb" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox="0 0 52 52">
        <defs><linearGradient id={gid} x1="0" x2="1" y1="0" y2="1"><stop offset="0%" stopColor={p[0]} /><stop offset="50%" stopColor={p[1]} /><stop offset="100%" stopColor={p[2]} /></linearGradient></defs>
        <rect width="52" height="52" fill={`url(#${gid})`} />
        <circle cx={10 + (seed % 3) * 12} cy={15 + (seed % 2) * 10} r="8" fill="#fff" opacity="0.2" />
        <rect x={20} y={28} width="24" height="3" fill="#fff" opacity="0.55" rx="1.5" />
        <rect x={20} y={34} width="16" height="2" fill="#fff" opacity="0.35" rx="1" />
      </svg>
      {isVideo && <div className="ma-thumb-play"><MAIcon name="play" size={10} /></div>}
    </div>
  );
}

// Topbar shared
function MATopbar({ title = 'Meta Ads', subtitle = 'Facebook + Instagram', tabs, activeTab, onTab, right }) {
  return (
    <div className="ma-top">
      <div className="ma-top-row">
        <div className="ma-top-brand">
          <div className="ma-top-mark"><img src="../../assets/logo-icon.png" alt="" /></div>
          <div>
            <h1 className="ma-top-title">{title}</h1>
            <p className="ma-top-sub">{subtitle}</p>
          </div>
        </div>
        <div className="ma-top-right">
          {right}
          <button className="ma-top-profile">
            <div className="ma-top-av">SS</div>
            <div className="ma-top-meta"><b>Serenity Springs</b><span>Meta Business · 4 ad accounts</span></div>
          </button>
        </div>
      </div>
      {tabs && (
        <div className="ma-tabs">
          {tabs.map(t => (
            <button key={t.id} className={`ma-tab ${activeTab === t.id ? 'ma-tab-active' : ''}`} onClick={() => onTab && onTab(t.id)}>
              <MAIcon name={t.icon} size={14} />{t.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// Filter bar
function MAFilters({ children }) {
  return <div className="ma-filters">{children}</div>;
}
function MASelect({ value, onChange, options, label }) {
  return (
    <select className="ma-pill-select" value={value} onChange={e => onChange && onChange(e.target.value)}>
      {label && <option disabled>{label}</option>}
      {options.map(o => <option key={o.value || o} value={o.value || o}>{o.label || o}</option>)}
    </select>
  );
}

// KPI
function MAKPI({ label, value, delta, dir = 'up', icon, accent = '#0080ff', spark, sparkColor }) {
  return (
    <div className="ma-kpi" style={{ '--accent': accent }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div className="ma-kpi-label">{label}</div>
        {icon && <div className="ma-kpi-icon" style={{ color: accent, borderColor: accent + '55', background: accent + '1A' }}><MAIcon name={icon} size={14} /></div>}
      </div>
      <div className="ma-kpi-value ma-mono">{value}</div>
      {delta && (
        <div className={`ma-kpi-delta ${dir === 'up' ? 'ma-up' : dir === 'down' ? 'ma-down' : 'ma-warn'}`}>
          <MAIcon name={dir === 'up' ? 'trending-up' : dir === 'down' ? 'trending-down' : 'minus'} size={12} />{delta}
        </div>
      )}
      {spark && <div className="ma-kpi-spark"><MASpark data={spark} color={sparkColor || accent} width={92} height={26} /></div>}
    </div>
  );
}

// Export to window
Object.assign(window, { MAIcon, MASpark, MABars, MADonut, MACreative, MATopbar, MAFilters, MASelect, MAKPI });

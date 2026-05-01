// Audiences tab — segment deep dive, demographics, geo, overlap
function AudiencesTab() {
  const segments = [
    { name: 'Women · 35-44 · Recovery Interest', size: '4.2M', spend: 42, leads: 148, cpl: 64, ctr: 2.8, perf: 'hero', trend: [20,22,28,32,38,42,48,52,58,64] },
    { name: 'Women · 45-54 · Lookalike 1%', size: '2.1M', spend: 28, leads: 98, cpl: 71, ctr: 2.4, perf: 'good', trend: [18,21,24,28,32,36,40,44,48,52] },
    { name: 'Men · 35-44 · Retargeting', size: '148K', spend: 14, leads: 52, cpl: 88, ctr: 2.0, perf: 'ok', trend: [12,14,16,18,22,24,28,30,32,34] },
    { name: 'Families · Teen support', size: '960K', spend: 9, leads: 18, cpl: 124, ctr: 1.4, perf: 'watch', trend: [14,12,13,12,11,10,10,9,8,8] },
    { name: 'Professionals · Executive recovery', size: '380K', spend: 5, leads: 22, cpl: 94, ctr: 1.8, perf: 'ok', trend: [8,10,12,14,16,18,20,22,22,24] },
    { name: 'Veterans · Prospecting', size: '1.4M', spend: 2, leads: 4, cpl: 168, ctr: 1.1, perf: 'watch', trend: [6,6,5,5,4,4,3,3,3,2] },
  ];
  const perfColor = { hero: '#9ccc65', good: '#00e6e6', ok: '#f5c85d', watch: '#ff8a8a' };
  const perfLabel = { hero: 'Hero', good: 'Strong', ok: 'On target', watch: 'Underperforming' };

  return (
    <div className="ma-page">
      {/* Top stats */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 22 }}>
        {[
          { label: 'Active segments', value: '24', sub: '6 hero · 14 good · 4 watch' },
          { label: 'Total reach', value: '684K', sub: 'Uniques · 30d', color: '#00e6e6' },
          { label: 'Avg CPL spread', value: '$64 – $168', sub: '2.6× variance', color: '#f5c85d' },
          { label: 'Audience overlap', value: '13%', sub: 'Healthy (<20%)', color: '#9ccc65' },
        ].map(s => (
          <div key={s.label} className="ma-panel" style={{ padding: 16 }}>
            <div className="ma-kpi-label">{s.label}</div>
            <div className="ma-mono" style={{ fontSize: 22, color: s.color || '#fff', fontWeight: 600, marginTop: 6 }}>{s.value}</div>
            <div style={{ fontSize: 10.5, color: '#8b95a5', marginTop: 2 }}>{s.sub}</div>
          </div>
        ))}
      </div>

      {/* Demographic pyramid + Geo */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, marginBottom: 24 }}>
        <AgeGenderPyramid />
        <GeoDistribution />
      </div>

      {/* Segment cards */}
      <div className="ma-sec-head">
        <h2>Segment library</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by CPL · {segments.length} of 24</p>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 14 }}>
        {segments.map(s => (
          <div key={s.name} className="ma-aud-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 10 }}>
              <div>
                <h4>{s.name}</h4>
                <p>Audience size <span className="ma-mono" style={{ color: '#e6edf3' }}>{s.size}</span></p>
              </div>
              <span className="ma-pill" style={{ background: perfColor[s.perf] + '22', color: perfColor[s.perf], borderColor: perfColor[s.perf] + '55' }}>
                <span className="ma-chip-dot" />{perfLabel[s.perf]}
              </span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8, marginBottom: 10 }}>
              <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Spend</div><div className="ma-mono" style={{ color: '#fff', fontSize: 14 }}>{s.spend}%</div></div>
              <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Leads</div><div className="ma-mono" style={{ color: '#fff', fontSize: 14, fontWeight: 600 }}>{s.leads}</div></div>
              <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>CPL</div><div className="ma-mono" style={{ color: perfColor[s.perf], fontSize: 14, fontWeight: 600 }}>${s.cpl}</div></div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 0 0', borderTop: '1px solid rgba(30,58,95,0.3)' }}>
              <MASpark data={s.trend} color={perfColor[s.perf]} width={120} height={26} />
              <span style={{ fontSize: 10.5, color: '#8b95a5', marginLeft: 'auto' }}>Leads · 10d</span>
            </div>
          </div>
        ))}
      </div>

      {/* Overlap matrix */}
      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Audience overlap</h2>
        <div className="ma-sec-rule" />
        <p>% of audience shared between segments</p>
      </div>
      <OverlapMatrix />
    </div>
  );
}

function AgeGenderPyramid() {
  const ages = ['18-24', '25-34', '35-44', '45-54', '55-64', '65+'];
  const women = [2, 8, 36, 28, 18, 8];
  const men = [1, 4, 14, 9, 6, 3];
  const maxV = Math.max(...women, ...men);
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Age × gender</h3><p>% of total leads · 30d</p></div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: '#b8c1cc' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 10, height: 10, background: '#a855f7', borderRadius: 2 }} />Women</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 10, height: 10, background: '#0080ff', borderRadius: 2 }} />Men</span>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {ages.map((a, i) => (
          <div key={a} style={{ display: 'grid', gridTemplateColumns: '1fr 54px 1fr', alignItems: 'center', gap: 8, fontSize: 11 }}>
            <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 8 }}>
              <span className="ma-mono" style={{ color: '#7fc0ff', minWidth: 30, textAlign: 'right' }}>{men[i]}%</span>
              <div style={{ height: 18, width: `${(men[i] / maxV) * 100}%`, background: 'linear-gradient(90deg, #0080ff, #3b9cff)', borderRadius: '3px 0 0 3px' }} />
            </div>
            <div style={{ textAlign: 'center', color: '#e6edf3', fontSize: 12, fontFamily: 'JetBrains Mono' }}>{a}</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <div style={{ height: 18, width: `${(women[i] / maxV) * 100}%`, background: 'linear-gradient(90deg, #c89cff, #a855f7)', borderRadius: '0 3px 3px 0' }} />
              <span className="ma-mono" style={{ color: '#c89cff' }}>{women[i]}%</span>
            </div>
          </div>
        ))}
      </div>
      <div className="ma-ai-note">
        <MAIcon name="sparkles" size={13} color="#00e6e6" />
        <div><b style={{ color: '#fff' }}>64% of leads are women 35-54</b> — concentrated tightly. Consider launching a dedicated campaign for this cohort.</div>
      </div>
    </div>
  );
}

function GeoDistribution() {
  const regions = [
    { name: 'Los Angeles · CA', spend: 28, leads: 112, cpl: 78 },
    { name: 'Orange County · CA', spend: 18, leads: 84, cpl: 72 },
    { name: 'San Diego · CA', spend: 14, leads: 58, cpl: 91 },
    { name: 'Phoenix · AZ', spend: 12, leads: 48, cpl: 94 },
    { name: 'Las Vegas · NV', spend: 10, leads: 38, cpl: 104 },
    { name: 'Sacramento · CA', spend: 8, leads: 34, cpl: 88 },
    { name: 'Portland · OR', spend: 6, leads: 22, cpl: 112 },
    { name: 'Seattle · WA', spend: 4, leads: 16, cpl: 124 },
  ];
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Top geographies</h3><p>West Coast focus · spend share</p></div>
        <span className="ma-pill ma-pill-info"><MAIcon name="map-pin" size={10} />8 of 22</span>
      </div>
      <div>
        {regions.map(r => (
          <div key={r.name} className="ma-geobar">
            <span style={{ fontSize: 12, color: '#e6edf3' }}>{r.name}</span>
            <div className="ma-geobar-fill"><div style={{ width: `${r.spend * 3.2}%` }} /></div>
            <span className="ma-mono" style={{ fontSize: 11.5, color: '#fff', textAlign: 'right' }}>${r.cpl}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function OverlapMatrix() {
  const segs = ['LA 1%', 'LA 2%', 'Retgt 90d', 'Int · Rec', 'Broad US', 'Geo · SoCal'];
  const data = [
    [100, 38, 12,  8, 22, 18],
    [ 38,100, 10,  6, 28, 16],
    [ 12, 10,100, 22,  9, 14],
    [  8,  6, 22,100,  6, 11],
    [ 22, 28,  9,  6,100, 42],
    [ 18, 16, 14, 11, 42,100],
  ];
  const cell = v => {
    if (v === 100) return { bg: 'rgba(30,58,95,0.4)', fg: '#b8c1cc' };
    if (v > 30) return { bg: 'rgba(255,107,107,0.22)', fg: '#ff8a8a' };
    if (v > 15) return { bg: 'rgba(245,200,93,0.22)', fg: '#f5c85d' };
    return { bg: 'rgba(107,157,62,0.18)', fg: '#9ccc65' };
  };
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Overlap matrix</h3><p>Red = high overlap, Green = healthy segmentation</p></div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: `140px repeat(${segs.length}, 1fr)`, gap: 4 }}>
        <div />
        {segs.map(s => <div key={s} style={{ fontSize: 10.5, color: '#8b95a5', textAlign: 'center', fontFamily: 'JetBrains Mono' }}>{s}</div>)}
        {segs.map((row, ri) => (
          <React.Fragment key={row}>
            <div style={{ fontSize: 12, color: '#e6edf3', textAlign: 'right', paddingRight: 8, alignSelf: 'center' }}>{row}</div>
            {data[ri].map((v, ci) => {
              const c = cell(v);
              return <div key={ci} className="ma-heat-cell" style={{ background: c.bg, color: c.fg, fontSize: 11 }}>{v}%</div>;
            })}
          </React.Fragment>
        ))}
      </div>
    </div>
  );
}

Object.assign(window, { AudiencesTab });

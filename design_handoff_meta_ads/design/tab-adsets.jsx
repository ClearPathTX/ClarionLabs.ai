// Ad Sets tab — audience targeting, frequency watchlist, learning states
function AdSetsTab() {
  const adsets = [
    { name: 'Women 35-54 · Interest · Recovery', campaign: 'Detox Conv', status: 'active', learn: 'done', size: '4.2M', freq: 2.4, reach: '412K', spend: '$4,120', ctr: '2.14%', leads: 54, cpl: '$76.30' },
    { name: 'Lookalike 1% · LTV-based', campaign: 'Detox Conv', status: 'active', learn: 'done', size: '2.1M', freq: 4.8, reach: '198K', spend: '$3,840', ctr: '1.68%', leads: 41, cpl: '$93.66' },
    { name: 'Retargeting · 180d site', campaign: 'Retargeting', status: 'active', learn: 'done', size: '148K', freq: 4.2, reach: '128K', spend: '$2,980', ctr: '3.48%', leads: 62, cpl: '$48.06' },
    { name: 'Lookalike 2% · Engaged', campaign: 'Detox Conv', status: 'learning', learn: 'active', size: '4.6M', freq: 1.8, reach: '82K', spend: '$1,240', ctr: '1.92%', leads: 14, cpl: '$88.57' },
    { name: 'Broad · US 35-54', campaign: 'Brand · IG', status: 'active', learn: 'done', size: '64M', freq: 1.4, reach: '248K', spend: '$2,140', ctr: '1.42%', leads: 28, cpl: '$76.42' },
    { name: 'Geo · SoCal · English', campaign: 'Family Prog', status: 'active', learn: 'limited', size: '8.4M', freq: 2.1, reach: '94K', spend: '$1,820', ctr: '1.38%', leads: 18, cpl: '$101.11' },
    { name: 'Interest · Mental Health', campaign: 'Professionals', status: 'active', learn: 'done', size: '18M', freq: 2.8, reach: '168K', spend: '$2,480', ctr: '2.04%', leads: 32, cpl: '$77.50' },
  ];

  return (
    <div className="ma-page">
      {/* Learning funnel + KPIs */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr 1fr', gap: 12, marginBottom: 22 }}>
        <div className="ma-panel" style={{ padding: 16 }}>
          <div className="ma-kpi-label">Learning pipeline</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 10 }}>
            {[
              { label: 'Done', count: 5, color: '#6B9D3E' },
              { label: 'Active', count: 1, color: '#00e6e6' },
              { label: 'Limited', count: 1, color: '#f5c85d' },
            ].map((s, i, a) => (
              <React.Fragment key={s.label}>
                <div style={{ flex: s.count, padding: '8px 12px', background: `linear-gradient(90deg, ${s.color}33, ${s.color}11)`, border: `1px solid ${s.color}55`, borderRadius: 8, display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ fontSize: 11, color: '#fff' }}>{s.label}</span>
                  <span className="ma-mono" style={{ fontSize: 11, color: s.color, fontWeight: 600 }}>{s.count}</span>
                </div>
                {i < a.length - 1 && <MAIcon name="chevron-right" size={12} color="#8b95a5" />}
              </React.Fragment>
            ))}
          </div>
        </div>
        {[
          { label: 'Ad sets', value: '47', sub: '7 above · 40 below' },
          { label: 'Avg frequency', value: '2.6', sub: 'Target < 3.0', color: '#9ccc65' },
          { label: 'Est. audience reach', value: '1.8M', sub: '13% overlap', color: '#00e6e6' },
        ].map(s => (
          <div key={s.label} className="ma-panel" style={{ padding: 16 }}>
            <div className="ma-kpi-label">{s.label}</div>
            <div className="ma-mono" style={{ fontSize: 22, color: s.color || '#fff', fontWeight: 600, marginTop: 6 }}>{s.value}</div>
            <div style={{ fontSize: 10.5, color: '#8b95a5', marginTop: 2 }}>{s.sub}</div>
          </div>
        ))}
      </div>

      {/* Fatigue watchlist (from B) */}
      <div className="ma-sec-head">
        <h2>Fatigue & saturation watchlist</h2>
        <div className="ma-sec-rule" />
        <p>Rising frequency · falling CTR</p>
      </div>
      <FatigueWatch />

      {/* Heatmap */}
      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Frequency heatmap</h2>
        <div className="ma-sec-rule" />
        <p>10 days × audience · target &lt; 3.0</p>
      </div>
      <FrequencyGrid />

      {/* Ad set table */}
      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>All ad sets</h2>
        <div className="ma-sec-rule" />
        <p>{adsets.length} of 47</p>
      </div>
      <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
        <table className="ma-table">
          <thead>
            <tr>
              <th>Ad set</th><th>Campaign</th><th>Learning</th>
              <th className="r">Audience</th><th className="r">Freq</th>
              <th className="r">Reach</th><th className="r">Spend</th>
              <th className="r">CTR</th><th className="r">Leads</th><th className="r">CPL</th>
            </tr>
          </thead>
          <tbody>
            {adsets.map(a => (
              <tr key={a.name}>
                <td style={{ color: '#fff', fontWeight: 500 }}>{a.name}</td>
                <td style={{ color: '#b8c1cc', fontSize: 12 }}>{a.campaign}</td>
                <td>
                  <span className={`ma-pill ${a.learn === 'done' ? 'ma-pill-ok' : a.learn === 'active' ? 'ma-pill-info' : 'ma-pill-warn'}`}>
                    <span className="ma-chip-dot" />{a.learn === 'done' ? 'Active' : a.learn === 'active' ? 'Learning' : 'Limited'}
                  </span>
                </td>
                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>{a.size}</td>
                <td className="r ma-mono" style={{ color: a.freq > 4 ? '#ff8a8a' : a.freq > 3 ? '#f5c85d' : '#9ccc65', fontWeight: 600 }}>{a.freq}</td>
                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>{a.reach}</td>
                <td className="r ma-mono" style={{ color: '#fff' }}>{a.spend}</td>
                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>{a.ctr}</td>
                <td className="r ma-mono" style={{ color: '#fff', fontWeight: 600 }}>{a.leads}</td>
                <td className="r ma-mono" style={{ color: '#00e6e6' }}>{a.cpl}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FatigueWatch() {
  const rows = [
    { name: 'Lookalike 1% · Feed', freq: 4.8, delta: -18, cpl: 112, days: 21, risk: 'high', spark: [48,46,44,42,40,38,36,34,32,30] },
    { name: 'Retargeting · 180d', freq: 4.2, delta: -9, cpl: 98, days: 14, risk: 'med', spark: [42,41,40,40,38,37,36,35,34,34] },
    { name: 'Interest · Recovery', freq: 3.4, delta: -5, cpl: 88, days: 9, risk: 'med', spark: [35,34,34,33,33,32,32,31,31,30] },
    { name: 'Broad · US 35-54', freq: 2.8, delta: -2, cpl: 81, days: 6, risk: 'low', spark: [32,32,31,31,31,30,30,30,30,30] },
  ];
  const riskColor = { high: '#ff6b6b', med: '#f5c85d', low: '#6B9D3E' };
  return (
    <div className="ma-panel">
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {rows.map(r => (
          <div key={r.name} style={{ display: 'grid', gridTemplateColumns: '1.8fr 80px 1fr 80px auto', alignItems: 'center', gap: 14, padding: 12, background: 'rgba(30,38,49,0.35)', borderRadius: 10, border: '1px solid rgba(30,58,95,0.3)' }}>
            <div>
              <div style={{ fontSize: 13, color: '#fff', fontWeight: 500 }}>{r.name}</div>
              <div style={{ fontSize: 10.5, color: '#8b95a5' }}>Running {r.days} days</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div className="ma-mono" style={{ color: r.freq > 4 ? '#ff8a8a' : r.freq > 3 ? '#f5c85d' : '#9ccc65', fontSize: 16, fontWeight: 600 }}>{r.freq}</div>
              <div style={{ fontSize: 9, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Frequency</div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <MASpark data={r.spark} color="#ff6b6b" fill={false} width={80} height={22} />
              <span className="ma-mono" style={{ fontSize: 11.5, color: '#ff8a8a' }}>{r.delta}% ctr</span>
            </div>
            <div className="ma-mono" style={{ textAlign: 'right', fontSize: 13, color: '#fff' }}>${r.cpl}</div>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <span className="ma-pill" style={{ background: riskColor[r.risk] + '22', color: riskColor[r.risk], borderColor: riskColor[r.risk] + '66' }}>{r.risk.toUpperCase()}</span>
              <button className="ma-btn ma-btn-ghost" style={{ padding: '6px 10px', fontSize: 11 }}><MAIcon name="wand-2" size={10} />Refresh</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function FrequencyGrid() {
  const audiences = ['LA 1% · LTV', 'LA 2% · Engaged', 'Retgt 90d', 'Retgt 180d', 'Int · Recovery', 'Broad US 35-54', 'Geo · SoCal'];
  const data = [
    [1.4,1.8,2.1,2.4,2.8,3.2,3.6,4.1,4.5,4.8],
    [1.2,1.4,1.6,1.8,2.0,2.2,2.4,2.6,2.8,3.0],
    [2.1,2.4,2.8,3.2,3.4,3.6,3.8,3.9,4.0,4.2],
    [2.8,3.1,3.4,3.6,3.8,3.9,4.0,4.1,4.2,4.2],
    [1.8,2.1,2.4,2.6,2.8,3.0,3.2,3.3,3.4,3.4],
    [1.2,1.4,1.6,1.8,2.0,2.2,2.3,2.5,2.6,2.8],
    [1.6,1.8,2.0,2.2,2.4,2.6,2.8,3.0,3.2,3.4],
  ];
  const heat = v => {
    if (v < 2) return { bg: 'rgba(107,157,62,0.2)', fg: '#9ccc65', br: 'rgba(107,157,62,0.35)' };
    if (v < 3) return { bg: 'rgba(0,230,230,0.15)', fg: '#7fe8e8', br: 'rgba(0,230,230,0.3)' };
    if (v < 3.8) return { bg: 'rgba(245,200,93,0.18)', fg: '#f5c85d', br: 'rgba(245,200,93,0.4)' };
    return { bg: 'rgba(255,107,107,0.2)', fg: '#ff8a8a', br: 'rgba(255,107,107,0.4)' };
  };
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Frequency by audience × day</h3><p>Darker red = saturating faster</p></div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', fontSize: 10.5, color: '#8b95a5' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><span style={{ width: 12, height: 12, background: 'rgba(107,157,62,0.4)', borderRadius: 3 }} />&lt;2</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><span style={{ width: 12, height: 12, background: 'rgba(0,230,230,0.3)', borderRadius: 3 }} />2-3</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><span style={{ width: 12, height: 12, background: 'rgba(245,200,93,0.35)', borderRadius: 3 }} />3-3.8</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}><span style={{ width: 12, height: 12, background: 'rgba(255,107,107,0.4)', borderRadius: 3 }} />3.8+</span>
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '130px repeat(10, 1fr)', gap: 4 }}>
        <div />
        {Array.from({ length: 10 }).map((_, i) => <div key={i} style={{ textAlign: 'center', color: '#8b95a5', fontFamily: 'JetBrains Mono', fontSize: 10 }}>D{i+1}</div>)}
        {audiences.map((a, ai) => (
          <React.Fragment key={a}>
            <div style={{ color: '#e6edf3', fontSize: 12, paddingRight: 6, textAlign: 'right', alignSelf: 'center' }}>{a}</div>
            {data[ai].map((v, i) => {
              const h = heat(v);
              return <div key={i} className="ma-heat-cell" style={{ background: h.bg, color: h.fg, border: `1px solid ${h.br}` }}>{v.toFixed(1)}</div>;
            })}
          </React.Fragment>
        ))}
      </div>
    </div>
  );
}

Object.assign(window, { AdSetsTab });

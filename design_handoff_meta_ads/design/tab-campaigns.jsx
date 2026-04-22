// Campaigns tab — full table + filters + bulk actions + drill-in detail
const { useState: useCP } = React;

function CampaignsTab() {
  const [selected, setSelected] = useCP([]);
  const [sort, setSort] = useCP('spend');
  const [status, setStatus] = useCP('all');

  const campaigns = [
    { id: 1, name: 'Serenity · Detox · Conversion', obj: 'Leads', status: 'active', statusText: 'Active', budget: '$320/day', spend: 9240, pacing: 94, impr: '612K', clicks: '11.8K', ctr: '1.93%', cpc: '$0.78', leads: 118, cpl: 78.31, roas: 4.82, toggle: true, placements: ['Feed', 'Reels', 'Stories'] },
    { id: 2, name: 'Serenity · Brand Awareness · IG', obj: 'Awareness', status: 'active', statusText: 'Active', budget: '$220/day', spend: 6140, pacing: 102, impr: '842K', clicks: '14.2K', ctr: '1.69%', cpc: '$0.43', leads: 82, cpl: 74.87, roas: 3.91, toggle: true, placements: ['Feed', 'Stories'] },
    { id: 3, name: 'Inpatient · Retargeting · Video', obj: 'Conversions', status: 'active', statusText: 'Active', budget: '$200/day', spend: 5820, pacing: 88, impr: '218K', clicks: '8.4K', ctr: '3.85%', cpc: '$0.69', leads: 94, cpl: 61.91, roas: 6.12, toggle: true, placements: ['Reels', 'Feed'] },
    { id: 4, name: 'Outpatient · Lookalike 1% · Feed', obj: 'Leads', status: 'learning', statusText: 'Learning', budget: '$180/day', spend: 4080, pacing: 67, impr: '184K', clicks: '3.1K', ctr: '1.68%', cpc: '$1.31', leads: 41, cpl: 99.51, roas: 2.14, toggle: true, placements: ['Feed'] },
    { id: 5, name: 'Family Program · Reels', obj: 'Leads', status: 'warn', statusText: 'Under-delivery', budget: '$85/day', spend: 2140, pacing: 48, impr: '94K', clicks: '1.2K', ctr: '1.28%', cpc: '$1.78', leads: 12, cpl: 178.33, roas: 1.08, toggle: true, placements: ['Reels'] },
    { id: 6, name: 'Veterans · Prospecting · Video', obj: 'Leads', status: 'active', statusText: 'Active', budget: '$150/day', spend: 3840, pacing: 92, impr: '142K', clicks: '4.1K', ctr: '2.89%', cpc: '$0.94', leads: 38, cpl: 101.05, roas: 2.78, toggle: true, placements: ['Reels', 'Feed'] },
    { id: 7, name: 'Professionals · Interest · Carousel', obj: 'Leads', status: 'active', statusText: 'Active', budget: '$120/day', spend: 2980, pacing: 96, impr: '198K', clicks: '5.2K', ctr: '2.63%', cpc: '$0.57', leads: 34, cpl: 87.65, roas: 3.12, toggle: true, placements: ['Feed'] },
    { id: 8, name: 'Executive Recovery · Premium', obj: 'Leads', status: 'paused', statusText: 'Paused', budget: '$400/day', spend: 0, pacing: 0, impr: '—', clicks: '—', ctr: '—', cpc: '—', leads: 0, cpl: 0, roas: 0, toggle: false, placements: ['Feed'] },
    { id: 9, name: 'Teen & Adolescent · Families', obj: 'Leads', status: 'active', statusText: 'Active', budget: '$95/day', spend: 2380, pacing: 98, impr: '108K', clicks: '2.8K', ctr: '2.59%', cpc: '$0.85', leads: 28, cpl: 85.00, roas: 2.94, toggle: true, placements: ['Feed', 'Stories'] },
  ];

  const filtered = status === 'all' ? campaigns : campaigns.filter(c => c.status === status);
  const allSel = selected.length === filtered.length && filtered.length > 0;
  const toggleAll = () => setSelected(allSel ? [] : filtered.map(c => c.id));
  const toggle = id => setSelected(selected.includes(id) ? selected.filter(x => x !== id) : [...selected, id]);

  const summary = campaigns.reduce((a, c) => ({ spend: a.spend + c.spend, leads: a.leads + c.leads }), { spend: 0, leads: 0 });
  const active = campaigns.filter(c => c.status === 'active').length;

  return (
    <div className="ma-page">
      {/* Summary strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: 12, marginBottom: 22 }}>
        <CampaignStat label="Active" value={active} total={campaigns.length} icon="megaphone" />
        <CampaignStat label="Total spend · 30d" value={`$${summary.spend.toLocaleString()}`} delta="+9.2%" icon="dollar-sign" />
        <CampaignStat label="Total leads · 30d" value={summary.leads} delta="+18.7%" icon="user-plus" />
        <CampaignStat label="Avg CPL" value={`$${(summary.spend / summary.leads).toFixed(2)}`} delta="-7.8%" dir="down" icon="target" />
        <CampaignStat label="Blended ROAS" value="3.91×" delta="+0.22×" icon="trending-up" />
      </div>

      {/* Toolbar */}
      <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
        <div className="ma-toolbar">
          <div className="ma-search">
            <MAIcon name="search" size={12} />
            <input placeholder="Search campaigns, objectives, placements…" />
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            {[['all','All',campaigns.length],['active','Active',campaigns.filter(c=>c.status==='active').length],['learning','Learning',campaigns.filter(c=>c.status==='learning').length],['warn','Issues',campaigns.filter(c=>c.status==='warn').length],['paused','Paused',campaigns.filter(c=>c.status==='paused').length]].map(([v,l,n]) => (
              <button key={v} className={`ma-chipbtn ${status === v ? 'on' : ''}`} onClick={() => setStatus(v)}>{l} <span style={{ opacity: .6, fontFamily: 'JetBrains Mono' }}>{n}</span></button>
            ))}
          </div>
          <div style={{ flex: 1 }} />
          {selected.length > 0 && (
            <div style={{ display: 'flex', gap: 6, padding: '4px 10px', background: 'rgba(0,230,230,0.08)', border: '1px solid rgba(0,230,230,0.3)', borderRadius: 10 }}>
              <span style={{ color: '#00e6e6', fontSize: 11.5, fontWeight: 500, alignSelf: 'center' }}>{selected.length} selected</span>
              <button className="ma-chipbtn"><MAIcon name="pause" size={11} />Pause</button>
              <button className="ma-chipbtn"><MAIcon name="copy" size={11} />Duplicate</button>
              <button className="ma-chipbtn"><MAIcon name="wallet" size={11} />Adjust budget</button>
            </div>
          )}
          <button className="ma-chipbtn"><MAIcon name="sliders-horizontal" size={11} />Columns</button>
          <button className="ma-chipbtn"><MAIcon name="download" size={11} />Export</button>
          <button className="ma-btn ma-btn-primary" style={{ padding: '7px 12px' }}><MAIcon name="plus" size={12} />Create</button>
        </div>

        <table className="ma-table">
          <thead>
            <tr>
              <th style={{ width: 36, paddingRight: 0 }}>
                <div className={`ma-checkbox ${allSel ? 'on' : ''}`} onClick={toggleAll}>
                  {allSel && <MAIcon name="check" size={10} />}
                </div>
              </th>
              <th style={{ width: 50 }}>On</th>
              <th>Campaign</th>
              <th className="r">Budget</th>
              <th className="r">Spend · Pacing</th>
              <th className="r">Delivery</th>
              <th className="r">CTR</th>
              <th className="r">Leads</th>
              <th className="r">CPL</th>
              <th className="r">ROAS</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {filtered.map(c => (
              <tr key={c.id}>
                <td>
                  <div className={`ma-checkbox ${selected.includes(c.id) ? 'on' : ''}`} onClick={() => toggle(c.id)}>
                    {selected.includes(c.id) && <MAIcon name="check" size={10} />}
                  </div>
                </td>
                <td><div className={`ma-toggle ${c.toggle ? 'on' : ''}`} onClick={() => {}} /></td>
                <td>
                  <div className="ma-table-row-primary">
                    <span style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span className={`ma-pill ${c.status === 'active' ? 'ma-pill-ok' : c.status === 'learning' ? 'ma-pill-info' : c.status === 'warn' ? 'ma-pill-err' : 'ma-pill-mute'}`} style={{ padding: '2px 7px' }}>
                        <span className="ma-chip-dot" />{c.statusText}
                      </span>
                      <span>{c.name}</span>
                    </span>
                    <span className="ma-table-row-secondary">{c.obj.toUpperCase()} · {c.placements.join(' · ')}</span>
                  </div>
                </td>
                <td className="r ma-mono" style={{ color: '#b8c1cc', fontSize: 12 }}>{c.budget}</td>
                <td className="r">
                  <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 3 }}>
                    <span className="ma-mono" style={{ color: '#fff', fontWeight: 600 }}>${c.spend.toLocaleString()}</span>
                    <PacingBarC v={c.pacing} />
                  </div>
                </td>
                <td className="r ma-mono" style={{ color: '#b8c1cc', fontSize: 12 }}>{c.impr}<br/><span style={{ fontSize: 10, opacity: .7 }}>{c.clicks} clicks</span></td>
                <td className="r ma-mono" style={{ color: '#b8c1cc' }}>{c.ctr}</td>
                <td className="r ma-mono" style={{ color: '#fff', fontWeight: 600 }}>{c.leads || '—'}</td>
                <td className="r ma-mono" style={{ color: c.cpl === 0 ? '#8b95a5' : c.cpl > 120 ? '#ff8a8a' : '#00e6e6' }}>{c.cpl ? `$${c.cpl.toFixed(2)}` : '—'}</td>
                <td className="r ma-mono" style={{ color: c.roas >= 3 ? '#9ccc65' : c.roas >= 2 ? '#f5c85d' : c.roas === 0 ? '#8b95a5' : '#ff8a8a' }}>{c.roas ? `${c.roas.toFixed(2)}×` : '—'}</td>
                <td className="r">
                  <div className="ma-row-actions">
                    <button className="ma-iconbtn"><MAIcon name="bar-chart-3" size={12} /></button>
                    <button className="ma-iconbtn"><MAIcon name="copy" size={12} /></button>
                    <button className="ma-iconbtn"><MAIcon name="more-horizontal" size={12} /></button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Deep-dive charts */}
      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Campaign deep-dive</h2>
        <div className="ma-sec-rule" />
        <p>Serenity · Detox · Conversion</p>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20, marginBottom: 28 }}>
        <CampaignTimeline />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="ma-panel">
            <div className="ma-panel-head"><div><h3>Placement split</h3><p>Spend & CPL by surface</p></div></div>
            {[
              { name: 'Reels', spend: 42, cpl: 61, color: '#00e6e6' },
              { name: 'Feed', spend: 38, cpl: 82, color: '#0080ff' },
              { name: 'Stories', spend: 14, cpl: 108, color: '#a855f7' },
              { name: 'Audience Network', spend: 6, cpl: 146, color: '#f5c85d' },
            ].map(p => (
              <div key={p.name} style={{ marginBottom: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
                  <span style={{ color: '#fff' }}>{p.name}</span>
                  <span className="ma-mono" style={{ color: '#8b95a5' }}>${p.cpl} cpl</span>
                </div>
                <div style={{ height: 8, background: 'rgba(30,58,95,0.3)', borderRadius: 4, overflow: 'hidden' }}>
                  <div style={{ width: `${p.spend * 2.2}%`, height: '100%', background: `linear-gradient(90deg, ${p.color}66, ${p.color})` }} />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function CampaignStat({ label, value, total, delta, dir = 'up', icon }) {
  return (
    <div className="ma-panel" style={{ padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
        <div className="ma-kpi-label">{label}</div>
        <MAIcon name={icon} size={14} color="#8b95a5" />
      </div>
      <div className="ma-mono" style={{ fontSize: 22, color: '#fff', fontWeight: 600, letterSpacing: '-0.02em' }}>
        {value}
        {total !== undefined && <span style={{ color: '#8b95a5', fontSize: 14, fontWeight: 400 }}> / {total}</span>}
      </div>
      {delta && (
        <div className={`ma-kpi-delta ${dir === 'up' ? 'ma-up' : 'ma-down'}`} style={{ marginTop: 4 }}>
          <MAIcon name={dir === 'up' ? 'trending-up' : 'trending-down'} size={11} />{delta}
        </div>
      )}
    </div>
  );
}

function PacingBarC({ v }) {
  const color = v < 70 ? '#ff6b6b' : v > 110 ? '#f5c85d' : '#6B9D3E';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <div style={{ width: 52, height: 4, background: 'rgba(30,58,95,0.5)', borderRadius: 2, overflow: 'hidden' }}>
        <div style={{ width: `${Math.min(v, 120)}%`, height: '100%', background: color }} />
      </div>
      <span className="ma-mono" style={{ fontSize: 10.5, color, minWidth: 32 }}>{v}%</span>
    </div>
  );
}

function CampaignTimeline() {
  const days = 30;
  const W = 820, H = 260, pad = 34;
  const spend = Array.from({ length: days }, (_, i) => 180 + Math.sin(i/3) * 40 + i * 4);
  const cpl = Array.from({ length: days }, (_, i) => 95 - Math.sin(i/4) * 12 - i * 0.4);
  const maxS = Math.max(...spend), minC = Math.min(...cpl), maxC = Math.max(...cpl);
  const xs = i => pad + (i * (W - pad * 2)) / (days - 1);
  const ysS = v => H - pad - (v * (H - pad * 2)) / maxS;
  const ysC = v => H - pad - ((v - minC) * (H - pad * 2)) / (maxC - minC);
  const bars = spend.map((v, i) => {
    const h = (v / maxS) * (H - pad * 2);
    const w = (W - pad * 2) / days * 0.6;
    return <rect key={i} x={xs(i) - w/2} y={H - pad - h} width={w} height={h} fill="url(#gCT1)" rx="2" />;
  });
  const cplPath = cpl.map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i)},${ysC(v)}`).join(' ');

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Daily spend & CPL</h3><p>Oct 1 – Oct 30 · Detox Conversion</p></div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: '#b8c1cc' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 10, background: 'linear-gradient(180deg,#0080ff,#00e6e6)', borderRadius: 2 }} />Spend</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 2, background: '#f5c85d', borderRadius: 1 }} />CPL</span>
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H}>
        <defs>
          <linearGradient id="gCT1" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#00e6e6" stopOpacity="0.9" /><stop offset="100%" stopColor="#0080ff" stopOpacity="0.4" /></linearGradient>
        </defs>
        {[0.25, 0.5, 0.75, 1].map(t => <line key={t} x1={pad} x2={W-pad} y1={pad + (H - pad * 2) * t} y2={pad + (H - pad * 2) * t} stroke="rgba(255,255,255,0.04)" />)}
        {bars}
        <path d={cplPath} fill="none" stroke="#f5c85d" strokeWidth="2" strokeDasharray="4 3" />
        {[0, 9, 19, 29].map(i => <text key={i} x={xs(i)} y={H - 10} fill="#8b95a5" fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">{`Oct ${i+1}`}</text>)}
      </svg>
    </div>
  );
}

Object.assign(window, { CampaignsTab });

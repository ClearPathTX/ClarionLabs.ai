// Meta Ads — Variation A · Editorial Premium
// Executive report aesthetic: generous spacing, refined typography, calm charts.
// Full flow: Top KPIs → Performance over time → Campaigns table → Audience + Creative leaderboard → Leads pipeline

const { useState: useMAA } = React;

function VariationA() {
  const [tab, setTab] = useMAA('overview');
  const [range, setRange] = useMAA('30');
  const tabs = [
    { id: 'overview', label: 'Overview', icon: 'layout-dashboard' },
    { id: 'campaigns', label: 'Campaigns', icon: 'megaphone' },
    { id: 'adsets', label: 'Ad sets', icon: 'layers' },
    { id: 'ads', label: 'Ads', icon: 'image' },
    { id: 'audiences', label: 'Audiences', icon: 'users' },
    { id: 'leads', label: 'Leads', icon: 'phone-call' },
  ];

  const kpis = [
    { label: 'Spend', value: '$38,412', delta: '9.2%', dir: 'up', icon: 'dollar-sign', accent: '#0080ff', spark: [22,28,24,32,36,34,42,38,45,52,48,54,58] },
    { label: 'Impressions', value: '2.14M', delta: '12.4%', dir: 'up', icon: 'eye', accent: '#00e6e6', spark: [18,22,25,29,32,30,35,38,42,46,44,49,52] },
    { label: 'Reach', value: '684K', delta: '6.1%', dir: 'up', icon: 'radio', accent: '#a855f7', spark: [44,42,48,46,52,50,54,58,62,60,65,68,66] },
    { label: 'CTR', value: '1.94%', delta: '0.3pp', dir: 'up', icon: 'mouse-pointer-click', accent: '#00e6e6', spark: [32,28,34,30,36,38,34,40,38,42,44,42,46] },
    { label: 'Leads', value: '412', delta: '18.7%', dir: 'up', icon: 'user-plus', accent: '#6B9D3E', spark: [8,10,12,11,14,16,15,18,20,22,24,26,28] },
    { label: 'Cost / lead', value: '$93.24', delta: '7.8%', dir: 'down', icon: 'target', accent: '#0080ff', spark: [108,104,99,102,98,95,94,91,89,92,88,91,93] },
  ];

  const campaigns = [
    { name: 'Serenity · Detox · Conversion', obj: 'Leads', status: 'ok', statusText: 'Active', spend: '$9,240', pacing: 94, impr: '612K', clicks: '11.8K', ctr: '1.93%', leads: 118, cpl: '$78.31', roas: '4.82×', delivery: 'Active' },
    { name: 'Serenity · Brand Awareness · IG', obj: 'Awareness', status: 'ok', statusText: 'Active', spend: '$6,140', pacing: 102, impr: '842K', clicks: '14.2K', ctr: '1.69%', leads: 82, cpl: '$74.87', roas: '3.91×', delivery: 'Active' },
    { name: 'Inpatient · Retargeting · Video', obj: 'Conversions', status: 'ok', statusText: 'Active', spend: '$5,820', pacing: 88, impr: '218K', clicks: '8.4K', ctr: '3.85%', leads: 94, cpl: '$61.91', roas: '6.12×', delivery: 'Active' },
    { name: 'Outpatient · Lookalike 1% · Feed', obj: 'Leads', status: 'warn', statusText: 'Learning', spend: '$4,080', pacing: 67, impr: '184K', clicks: '3.1K', ctr: '1.68%', leads: 41, cpl: '$99.51', roas: '2.14×', delivery: 'Limited' },
    { name: 'Family Program · Reels', obj: 'Leads', status: 'err', statusText: 'Under-delivery', spend: '$2,140', pacing: 48, impr: '94K', clicks: '1.2K', ctr: '1.28%', leads: 12, cpl: '$178.33', roas: '1.08×', delivery: 'Low' },
  ];

  return (
    <div className="ma ma-A">
      <MATopbar
        title="Meta Ads"
        subtitle="FACEBOOK · INSTAGRAM · MESSENGER · AUDIENCE NETWORK"
        tabs={tabs}
        activeTab={tab}
        onTab={setTab}
        right={<>
          <button className="ma-top-profile" style={{ padding: '8px 12px' }}>
            <MAIcon name="sparkles" size={14} style={{ color: '#00e6e6' }} />
            <span style={{ color: '#fff', fontSize: 12, fontWeight: 600 }}>Ask Clarion AI</span>
          </button>
        </>}
      />

      <MAFilters>
        <MASelect value="all" onChange={() => {}} options={[{value:'all',label:'All Ad Accounts'},{value:'1',label:'Serenity Springs · Main'},{value:'2',label:'Serenity Springs · IG'}]} />
        <MASelect value="all" onChange={() => {}} options={[{value:'all',label:'All campaigns'},{value:'leads',label:'Leads'},{value:'awareness',label:'Awareness'}]} />
        <MASelect value={range} onChange={setRange} options={[{value:'7',label:'Last 7 days'},{value:'30',label:'Last 30 days'},{value:'90',label:'Last 90 days'}]} />
        <MASelect value="all" onChange={() => {}} options={[{value:'all',label:'All placements'},{value:'feed',label:'Feed'},{value:'reels',label:'Reels'},{value:'stories',label:'Stories'}]} />
        <div style={{ flex: 1 }} />
        <button className="ma-top-profile" style={{ padding: '8px 12px', gap: 6 }}>
          <MAIcon name="download" size={13} /><span style={{ fontSize: 12 }}>Export</span>
        </button>
        <button className="ma-top-profile" style={{ padding: '8px 12px', gap: 6, background: 'linear-gradient(135deg, rgba(0,128,255,0.3), rgba(0,230,230,0.2))', borderColor: 'rgba(0,230,230,0.5)' }}>
          <MAIcon name="refresh-cw" size={13} style={{ color: '#00e6e6' }} /><span style={{ fontSize: 12, color: '#fff' }}>Refresh</span>
        </button>
      </MAFilters>

      <div className="ma-page">
        {/* Section: Executive */}
        <div className="ma-sec-head">
          <h2>Executive snapshot</h2>
          <div className="ma-sec-rule" />
          <p>30 days · vs. previous period</p>
        </div>
        <div className="ma-kpi-row" style={{ gridTemplateColumns: 'repeat(6, 1fr)', marginBottom: 28 }}>
          {kpis.map(k => <MAKPI key={k.label} {...k} />)}
        </div>

        {/* Performance over time + pacing */}
        <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20, marginBottom: 28 }}>
          <PerformanceChart />
          <BudgetPacingPanel />
        </div>

        {/* Campaigns table */}
        <div className="ma-sec-head">
          <h2>Campaigns</h2>
          <div className="ma-sec-rule" />
          <p>Ranked by spend · Top 5 of 24</p>
        </div>
        <div className="ma-panel" style={{ padding: 0, marginBottom: 28, overflow: 'hidden' }}>
          <table className="ma-table">
            <thead>
              <tr>
                <th>Campaign</th><th>Objective</th><th className="r">Spend</th><th className="r">Pacing</th>
                <th className="r">Impressions</th><th className="r">CTR</th><th className="r">Leads</th><th className="r">Cost / lead</th><th className="r">ROAS</th>
              </tr>
            </thead>
            <tbody>
              {campaigns.map(c => (
                <tr key={c.name}>
                  <td>
                    <div className="ma-table-row-primary">
                      <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className={`ma-pill ${c.status === 'ok' ? 'ma-pill-ok' : c.status === 'warn' ? 'ma-pill-warn' : 'ma-pill-err'}`} style={{ padding: '2px 7px' }}>
                          <span style={{ width: 5, height: 5, borderRadius: '50%', background: 'currentColor', display: 'inline-block' }} />{c.statusText}
                        </span>
                        {c.name}
                      </span>
                      <span className="ma-table-row-secondary">{c.delivery.toUpperCase()} · DELIVERING</span>
                    </div>
                  </td>
                  <td style={{ color: '#b8c1cc', fontSize: 12 }}>{c.obj}</td>
                  <td className="r ma-mono" style={{ color: '#fff' }}>{c.spend}</td>
                  <td className="r"><div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 8 }}>
                    <div style={{ width: 60, height: 6, background: 'rgba(30,58,95,0.5)', borderRadius: 3, overflow: 'hidden' }}>
                      <div style={{ width: `${Math.min(c.pacing, 100)}%`, height: '100%', background: c.pacing < 70 ? '#ff6b6b' : c.pacing > 110 ? '#f5c85d' : '#6B9D3E' }} />
                    </div>
                    <span className="ma-mono" style={{ fontSize: 12, color: c.pacing < 70 ? '#ff6b6b' : c.pacing > 110 ? '#f5c85d' : '#9ccc65', minWidth: 36 }}>{c.pacing}%</span>
                  </div></td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>{c.impr}</td>
                  <td className="r ma-mono" style={{ color: '#b8c1cc' }}>{c.ctr}</td>
                  <td className="r ma-mono" style={{ color: '#fff', fontWeight: 600 }}>{c.leads}</td>
                  <td className="r ma-mono" style={{ color: '#00e6e6' }}>{c.cpl}</td>
                  <td className="r ma-mono" style={{ color: parseFloat(c.roas) >= 3 ? '#9ccc65' : parseFloat(c.roas) >= 2 ? '#f5c85d' : '#ff8a8a' }}>{c.roas}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Audience + Creative leaderboard */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, marginBottom: 28 }}>
          <AudienceBreakdown />
          <CreativeLeaderboard />
        </div>

        {/* Leads pipeline */}
        <div className="ma-sec-head">
          <h2>Lead pipeline</h2>
          <div className="ma-sec-rule" />
          <p>Meta → CRM · last 30 days</p>
        </div>
        <LeadsFunnel />
      </div>
    </div>
  );
}

// Performance chart — dual line with shaded area
function PerformanceChart() {
  const days = 30;
  const spend = [42,48,51,45,58,62,68,71,67,74,78,82,79,85,90,88,94,98,95,102,108,112,109,118,124,121,130,136,132,141];
  const leads = [6,8,9,7,11,13,14,15,12,14,16,17,15,18,20,19,22,24,21,25,28,29,27,30,32,31,35,38,36,41];
  const W = 820, H = 240, pad = 30;
  const maxS = Math.max(...spend), maxL = Math.max(...leads);
  const xs = i => pad + (i * (W - pad * 2)) / (days - 1);
  const ysS = v => H - pad - ((v) * (H - pad * 2)) / maxS;
  const ysL = v => H - pad - ((v) * (H - pad * 2)) / maxL;
  const dS = spend.map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i)},${ysS(v)}`).join(' ');
  const dL = leads.map((v, i) => `${i === 0 ? 'M' : 'L'}${xs(i)},${ysL(v)}`).join(' ');
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Performance over time</h3><p>Spend vs. Leads · daily · 30 days</p></div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: '#b8c1cc' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 8, height: 8, background: '#0080ff', borderRadius: 2 }} />Spend</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 8, height: 8, background: '#00e6e6', borderRadius: 2 }} />Leads</span>
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H}>
        <defs>
          <linearGradient id="gA1" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#0080ff" stopOpacity="0.35" /><stop offset="100%" stopColor="#0080ff" stopOpacity="0" /></linearGradient>
        </defs>
        {[0.25, 0.5, 0.75, 1].map(t => <line key={t} x1={pad} x2={W-pad} y1={pad + (H - pad * 2) * t} y2={pad + (H - pad * 2) * t} stroke="rgba(255,255,255,0.05)" />)}
        <path d={`${dS} L${xs(days-1)},${H-pad} L${xs(0)},${H-pad} Z`} fill="url(#gA1)" />
        <path d={dS} fill="none" stroke="#0080ff" strokeWidth="2" />
        <path d={dL} fill="none" stroke="#00e6e6" strokeWidth="2" strokeDasharray="5 3" />
        {/* X axis ticks */}
        {[0, 7, 14, 21, 29].map(i => <text key={i} x={xs(i)} y={H - 8} fill="#8b95a5" fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">{`Oct ${i + 1}`}</text>)}
      </svg>
    </div>
  );
}

function BudgetPacingPanel() {
  const budgets = [
    { label: 'Detox · Conv', used: 74, total: 100, color: '#0080ff' },
    { label: 'Brand · IG', used: 92, total: 100, color: '#00e6e6' },
    { label: 'Retargeting', used: 81, total: 100, color: '#a855f7' },
    { label: 'Lookalike 1%', used: 58, total: 100, color: '#f5c85d' },
  ];
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Budget pacing</h3><p>Monthly flighting · October</p></div>
        <span className="ma-pill ma-pill-info"><MAIcon name="clock" size={10} />Day 22/31</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 22, marginBottom: 18, justifyContent: 'center' }}>
        <MADonut value={71} size={92} color="#00e6e6" label="71%" sub="of $55k" />
        <div style={{ fontSize: 12, color: '#b8c1cc', lineHeight: 1.5 }}>
          <div style={{ color: '#fff', fontWeight: 600, fontSize: 14 }}>$39,104 spent</div>
          <div style={{ color: '#8b95a5' }}>of $55,000 monthly</div>
          <div style={{ marginTop: 6, color: '#9ccc65', fontSize: 11 }}>$15,896 remaining · 9 days left</div>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {budgets.map(b => (
          <div key={b.label}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, marginBottom: 4 }}>
              <span style={{ color: '#e6edf3' }}>{b.label}</span>
              <span className="ma-mono" style={{ color: '#8b95a5' }}>{b.used}%</span>
            </div>
            <div style={{ width: '100%', height: 5, background: 'rgba(30,58,95,0.4)', borderRadius: 3, overflow: 'hidden' }}>
              <div style={{ width: `${b.used}%`, height: '100%', background: `linear-gradient(90deg, ${b.color}, ${b.color}99)` }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function AudienceBreakdown() {
  const rows = [
    { label: 'Women 35-44', spend: 42, perf: 'good', conv: 148 },
    { label: 'Women 45-54', spend: 28, perf: 'good', conv: 98 },
    { label: 'Men 35-44', spend: 14, perf: 'ok', conv: 52 },
    { label: 'Men 45-54', spend: 9, perf: 'low', conv: 18 },
    { label: 'Women 25-34', spend: 5, perf: 'ok', conv: 22 },
    { label: 'Other', spend: 2, perf: 'low', conv: 4 },
  ];
  const perfColor = { good: '#6B9D3E', ok: '#f5c85d', low: '#ff6b6b' };
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Audience performance</h3><p>By age & gender · Leads delivered</p></div>
        <span className="ma-pill ma-pill-ok"><MAIcon name="check" size={10} />Healthy</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {rows.map(r => (
          <div key={r.label} style={{ display: 'grid', gridTemplateColumns: '120px 1fr auto', alignItems: 'center', gap: 12 }}>
            <span style={{ fontSize: 12, color: '#e6edf3' }}>{r.label}</span>
            <div style={{ height: 18, background: 'rgba(30,58,95,0.3)', borderRadius: 4, position: 'relative', overflow: 'hidden' }}>
              <div style={{ width: `${r.spend * 2}%`, height: '100%', background: `linear-gradient(90deg, ${perfColor[r.perf]}66, ${perfColor[r.perf]})`, borderRadius: 4 }} />
              <span className="ma-mono" style={{ position: 'absolute', right: 8, top: 1, fontSize: 10.5, color: '#fff' }}>{r.spend}%</span>
            </div>
            <span className="ma-mono" style={{ fontSize: 12, color: '#fff', minWidth: 44, textAlign: 'right' }}>{r.conv} <span style={{ color: '#8b95a5', fontSize: 10 }}>leads</span></span>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 16, padding: 12, background: 'rgba(0,230,230,0.06)', border: '1px solid rgba(0,230,230,0.2)', borderRadius: 10, display: 'flex', gap: 10, alignItems: 'flex-start' }}>
        <MAIcon name="sparkles" size={14} color="#00e6e6" />
        <div style={{ fontSize: 11.5, color: '#b8c1cc', lineHeight: 1.5 }}>
          <b style={{ color: '#fff' }}>Women 35-44</b> drives 36% of leads at <b style={{ color: '#9ccc65' }}>$64 CPL</b> — 31% cheaper than account average. Consider allocating more budget.
        </div>
      </div>
    </div>
  );
}

function CreativeLeaderboard() {
  const creatives = [
    { rank: 1, title: '"You\'re not alone" · Testimonial 30s', format: 'Video · 9:16', placement: 'Reels', cpl: '$54.12', ctr: '4.82%', isVideo: true },
    { rank: 2, title: '"Healing starts here" · Carousel', format: 'Carousel · 6', placement: 'Feed', cpl: '$71.40', ctr: '3.18%' },
    { rank: 3, title: '"One call away" · Static + CTA', format: 'Image · 1:1', placement: 'Feed', cpl: '$82.91', ctr: '2.41%' },
    { rank: 4, title: 'Family Program · UGC', format: 'Video · 4:5', placement: 'Stories', cpl: '$94.08', ctr: '2.08%', isVideo: true },
    { rank: 5, title: 'Detox intro · Motion graphic', format: 'Video · 1:1', placement: 'Feed', cpl: '$108.21', ctr: '1.74%', isVideo: true },
  ];
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Top creative</h3><p>By cost per lead · 30 days</p></div>
        <button style={{ fontSize: 11, color: '#00e6e6', background: 'none', border: 'none', cursor: 'pointer', display: 'inline-flex', gap: 4, alignItems: 'center' }}>View all 47<MAIcon name="arrow-right" size={11} /></button>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {creatives.map(c => (
          <div key={c.rank} className="ma-ad-card">
            <div className={`ma-rank ma-rank-${c.rank <= 3 ? c.rank : ''}`}>{c.rank}</div>
            <MACreative seed={c.rank * 2} isVideo={c.isVideo} />
            <div className="ma-ad-card-body">
              <div className="ma-ad-card-title">{c.title}</div>
              <div className="ma-ad-card-meta"><span>{c.format}</span><span>·</span><span>{c.placement}</span></div>
            </div>
            <div className="ma-ad-card-value">
              <div className="ma-ad-card-big ma-ad-card-big-cpl">{c.cpl}</div>
              <div className="ma-ad-card-sub">CTR {c.ctr}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function LeadsFunnel() {
  const steps = [
    { icon: 'eye', label: 'Impressions', value: '2,141,208', sub: '100%' },
    { icon: 'mouse-pointer-click', label: 'Link clicks', value: '41,580', sub: '1.94% CTR' },
    { icon: 'user-plus', label: 'Lead form submits', value: '512', sub: '1.23% form CR' },
    { icon: 'phone-call', label: 'CRM-qualified', value: '184', sub: '35.9% qualified' },
  ];
  const drops = ['-98.06%', '-98.77%', '-64.06%'];
  return (
    <div className="ma-panel">
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 28, alignItems: 'center' }}>
        <div className="ma-funnel">
          {steps.map((s, i) => (
            <React.Fragment key={s.label}>
              <div className={`ma-funnel-step ma-funnel-s${i+1}`}>
                <MAIcon name={s.icon} size={15} />
                <div>
                  <div className="ma-funnel-label">{s.label}</div>
                  <div className="ma-funnel-sub">{s.sub}</div>
                </div>
                <div className="ma-funnel-num">{s.value}</div>
              </div>
              {i < steps.length - 1 && <div className="ma-funnel-drop"><MAIcon name="chevron-down" size={12} />{drops[i]}</div>}
            </React.Fragment>
          ))}
        </div>
        <div>
          <div style={{ fontSize: 11.5, color: '#8b95a5', letterSpacing: '0.12em', textTransform: 'uppercase', marginBottom: 10 }}>Qualification mix</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {[
              { label: 'Admitted', value: 42, color: '#6B9D3E', pct: 22.8 },
              { label: 'Scheduled', value: 61, color: '#00e6e6', pct: 33.2 },
              { label: 'In follow-up', value: 54, color: '#0080ff', pct: 29.3 },
              { label: 'Disqualified', value: 27, color: '#ff6b6b', pct: 14.7 },
            ].map(r => (
              <div key={r.label} style={{ display: 'grid', gridTemplateColumns: '110px 1fr 50px', alignItems: 'center', gap: 10 }}>
                <span style={{ fontSize: 12, color: '#e6edf3' }}>{r.label}</span>
                <div style={{ height: 10, background: 'rgba(30,58,95,0.3)', borderRadius: 2 }}>
                  <div style={{ width: `${r.pct}%`, height: '100%', background: r.color, borderRadius: 2 }} />
                </div>
                <span className="ma-mono" style={{ fontSize: 12, color: '#fff', textAlign: 'right' }}>{r.value}</span>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 16, padding: 12, background: 'rgba(107,157,62,0.1)', border: '1px solid rgba(107,157,62,0.3)', borderRadius: 10, fontSize: 11.5, color: '#b8c1cc', lineHeight: 1.5 }}>
            <span style={{ color: '#9ccc65', fontWeight: 600 }}>↑ 18.7% lead volume</span> vs. previous 30d — Reels placements drove 68% of the lift.
          </div>
        </div>
      </div>
    </div>
  );
}

Object.assign(window, { VariationA });

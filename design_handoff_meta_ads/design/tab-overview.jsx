// Meta Ads — Tab Overview
// Executive-premium layout + B's Account Health + Needs Attention block up top.
// Tabs: Overview (this), Campaigns, Ad sets, Ads, Audiences, Leads.

const { useState: useOV, useEffect: useOVE, useRef: useOVR } = React;

function OverviewTab({ tweaks }) {
  const kpis = [
    { label: 'Spend', value: '$38,412', delta: '9.2%', dir: 'up', icon: 'dollar-sign', accent: '#0080ff', spark: [22,28,24,32,36,34,42,38,45,52,48,54,58,56,62,60,66,72,69,76] },
    { label: 'Impressions', value: '2.14M', delta: '12.4%', dir: 'up', icon: 'eye', accent: '#00e6e6', spark: [18,22,25,29,32,30,35,38,42,46,44,49,52,50,55,58,62,60,65,68] },
    { label: 'Reach', value: '684K', delta: '6.1%', dir: 'up', icon: 'radio', accent: '#a855f7', spark: [44,42,48,46,52,50,54,58,62,60,65,68,66,70,68,72,75,73,78,82] },
    { label: 'CTR', value: '1.94%', delta: '0.3pp', dir: 'up', icon: 'mouse-pointer-click', accent: '#00e6e6', spark: [32,28,34,30,36,38,34,40,38,42,44,42,46,44,48,46,50,48,52,54] },
    { label: 'Leads', value: '412', delta: '18.7%', dir: 'up', icon: 'user-plus', accent: '#6B9D3E', spark: [8,10,12,11,14,16,15,18,20,22,24,26,28,30,29,33,35,38,41,44] },
    { label: 'Cost / lead', value: '$93.24', delta: '7.8%', dir: 'down', icon: 'target', accent: '#0080ff', spark: [108,104,99,102,98,95,94,91,89,92,88,91,93,90,87,89,92,90,88,93] },
  ];

  return (
    <div className="ma-page">
      <AccountHealthBanner />
      <InsightsRail />

      <div className="ma-sec-head" style={{ marginTop: 36 }}>
        <h2>Executive snapshot</h2>
        <div className="ma-sec-rule" />
        <p>30 days · vs. previous period</p>
      </div>
      <div className="ma-kpi-row" style={{ gridTemplateColumns: 'repeat(6, 1fr)', marginBottom: 28 }}>
        {kpis.map(k => <MAKPI key={k.label} {...k} />)}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20, marginBottom: 28 }}>
        <PerformanceChart chartStyle={tweaks.chartStyle} />
        <BudgetPacingPanel />
      </div>

      <div className="ma-sec-head">
        <h2>Top campaigns</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by spend · 5 of 24</p>
      </div>
      <CampaignsSummaryTable />

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, margin: '28px 0' }}>
        <AudienceBreakdownPanel />
        <CreativeLeaderboardPanel />
      </div>

      <div className="ma-sec-head">
        <h2>Lead pipeline</h2>
        <div className="ma-sec-rule" />
        <p>Meta → CRM · last 30 days</p>
      </div>
      <LeadsFunnelPanel />
    </div>
  );
}

/* === Account Health hero === */
function AccountHealthBanner() {
  return (
    <div className="ma-hero">
      <div className="ma-hero-bg" />
      <div className="ma-hero-left">
        <div className="ma-hero-icon"><MAIcon name="activity" size={28} /></div>
        <div>
          <div className="ma-hero-eyebrow">Account Health · <b style={{ color: '#fff' }}>78/100</b></div>
          <div className="ma-hero-title">
            <span>3 issues costing an est.</span> <span className="ma-grad-text">$2,180/week</span>
            <span className="ma-hero-subchips">
              <span className="ma-pill ma-pill-err"><span className="ma-chip-dot" />1 critical</span>
              <span className="ma-pill ma-pill-warn"><span className="ma-chip-dot" />2 warnings</span>
            </span>
          </div>
          <div className="ma-hero-sub">
            Top driver: <b>Family Program · Reels</b> is under-delivering 52% below pacing. Fix now to recover ~$1,420/week.
          </div>
        </div>
      </div>
      <div className="ma-hero-actions">
        <button className="ma-btn ma-btn-ghost"><MAIcon name="external-link" size={12} />View report</button>
        <button className="ma-btn ma-btn-primary"><MAIcon name="wand-2" size={12} />Auto-fix all</button>
      </div>
    </div>
  );
}

/* === Needs attention insights === */
function InsightsRail() {
  const insights = [
    { kind: 'alert', icon: 'alert-triangle', title: 'Family Program · Reels under-delivering 52% below pacing', desc: 'Est. $1,420/wk leaving the table. CPL up 91%. Likely creative fatigue + audience saturation.', meta: ['2h ago', 'Campaign · Reels', '$1,420/wk impact'], cta: 'Review' },
    { kind: 'warn', icon: 'repeat', title: 'Lookalike 1% ad set saturating · frequency 4.8', desc: 'Frequency crossed threshold yesterday. CTR fell 18% week-over-week. Recommend audience refresh or expansion to 2%.', meta: ['18h ago', 'Ad set', 'Medium risk'], cta: 'Refresh' },
    { kind: 'win', icon: 'sparkles', title: 'Reels · testimonial creative beating all other formats', desc: 'CPL 41% lower than account avg. Consider scaling budget from $85/day to $250/day for the variant.', meta: ['1d ago', 'Creative', '+$840 est. lift'], cta: 'Scale' },
    { kind: 'info', icon: 'flag-triangle-right', title: 'New iOS 18 attribution gap detected', desc: 'Meta-reported conversions trailing CRM by 22% last week — up from 9%. Review CAPI events & UTM coverage.', meta: ['2d ago', 'Attribution', 'Tracking'], cta: 'Investigate' },
  ];
  return (
    <>
      <div className="ma-sec-head" style={{ marginTop: 24 }}>
        <h2>Needs attention</h2>
        <div className="ma-sec-rule" />
        <p>Ranked by impact · $ at risk</p>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 12 }}>
        {insights.map((i, idx) => (
          <div key={idx} className={`ma-insight ma-insight-${i.kind}`}>
            <div className="ma-insight-icon"><MAIcon name={i.icon} size={16} /></div>
            <div className="ma-insight-body">
              <div className="ma-insight-title">{i.title}</div>
              <p className="ma-insight-desc">{i.desc}</p>
              <div className="ma-insight-meta">{i.meta.map((m, j) => <span key={j}>{m}{j < i.meta.length - 1 && <span style={{ marginLeft: 10, opacity: 0.4 }}>·</span>}</span>)}</div>
            </div>
            <button className="ma-insight-cta">{i.cta}<MAIcon name="arrow-right" size={11} /></button>
          </div>
        ))}
      </div>
    </>
  );
}

/* === Performance chart (improved) === */
function PerformanceChart({ chartStyle = 'filled' }) {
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
  const [hover, setHover] = useOV(null);
  const svgRef = useOVR(null);

  const onMove = (e) => {
    const r = svgRef.current.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(days - 1, Math.round(((x - pad) / (W - pad * 2)) * (days - 1))));
    setHover(i);
  };

  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Performance over time</h3><p>Spend vs. Leads · daily · 30 days</p></div>
        <div style={{ display: 'flex', gap: 14, fontSize: 11, color: '#b8c1cc', alignItems: 'center' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 2, background: '#0080ff', borderRadius: 1 }} />Spend</span>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 10, height: 2, background: '#00e6e6', borderRadius: 1, borderBottom: '1px dashed #00e6e6' }} />Leads</span>
        </div>
      </div>
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} width="100%" height={H} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id="gA1" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#0080ff" stopOpacity="0.45" /><stop offset="100%" stopColor="#0080ff" stopOpacity="0" /></linearGradient>
          <linearGradient id="gA2" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#00e6e6" stopOpacity="0.22" /><stop offset="100%" stopColor="#00e6e6" stopOpacity="0" /></linearGradient>
        </defs>
        {[0.25, 0.5, 0.75, 1].map(t => <line key={t} x1={pad} x2={W-pad} y1={pad + (H - pad * 2) * t} y2={pad + (H - pad * 2) * t} stroke="rgba(255,255,255,0.04)" />)}
        {chartStyle === 'filled' && (<>
          <path d={`${dS} L${xs(days-1)},${H-pad} L${xs(0)},${H-pad} Z`} fill="url(#gA1)" />
          <path d={`${dL} L${xs(days-1)},${H-pad} L${xs(0)},${H-pad} Z`} fill="url(#gA2)" />
        </>)}
        <path d={dS} fill="none" stroke="#0080ff" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        <path d={dL} fill="none" stroke="#00e6e6" strokeWidth="2" strokeDasharray="5 3" strokeLinejoin="round" strokeLinecap="round" />
        {/* Peak annotation */}
        <circle cx={xs(spend.indexOf(Math.max(...spend)))} cy={ysS(Math.max(...spend))} r="4" fill="#0080ff" stroke="#0a0e14" strokeWidth="2" />
        <text x={xs(spend.indexOf(Math.max(...spend)))} y={ysS(Math.max(...spend)) - 10} fill="#7fc0ff" fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">Peak · $1,410</text>
        {/* Hover line + tooltip */}
        {hover !== null && (<>
          <line x1={xs(hover)} x2={xs(hover)} y1={pad} y2={H-pad} stroke="rgba(0,230,230,0.3)" strokeDasharray="2 2" />
          <circle cx={xs(hover)} cy={ysS(spend[hover])} r="4" fill="#0080ff" stroke="#fff" strokeWidth="1.5" />
          <circle cx={xs(hover)} cy={ysL(leads[hover])} r="4" fill="#00e6e6" stroke="#fff" strokeWidth="1.5" />
          <g transform={`translate(${Math.min(xs(hover) + 10, W - 140)}, ${pad + 8})`}>
            <rect width="130" height="56" fill="rgba(10,14,20,0.95)" stroke="rgba(0,230,230,0.4)" rx="6" />
            <text x="10" y="16" fill="#8b95a5" fontSize="9.5" fontFamily="JetBrains Mono" letterSpacing="0.04em">DAY {hover+1}</text>
            <text x="10" y="32" fill="#0080ff" fontSize="11" fontFamily="JetBrains Mono">Spend ${spend[hover]*10}</text>
            <text x="10" y="48" fill="#00e6e6" fontSize="11" fontFamily="JetBrains Mono">Leads {leads[hover]}</text>
          </g>
        </>)}
        {[0, 9, 19, 29].map(i => <text key={i} x={xs(i)} y={H - 8} fill="#8b95a5" fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">{`Oct ${i + 1}`}</text>)}
      </svg>
    </div>
  );
}

/* === Budget pacing === */
function BudgetPacingPanel() {
  const budgets = [
    { label: 'Detox · Conv', used: 74, color: '#0080ff' },
    { label: 'Brand · IG', used: 92, color: '#00e6e6' },
    { label: 'Retargeting', used: 81, color: '#a855f7' },
    { label: 'Lookalike 1%', used: 58, color: '#f5c85d' },
  ];
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Budget pacing</h3><p>Monthly flighting · October</p></div>
        <span className="ma-pill ma-pill-info"><MAIcon name="clock" size={10} />Day 22 / 31</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 20, marginBottom: 20 }}>
        <MADonut value={71} size={96} color="#00e6e6" label="71%" sub="of $55K" />
        <div style={{ fontSize: 12, color: '#b8c1cc', lineHeight: 1.55 }}>
          <div style={{ color: '#fff', fontWeight: 600, fontSize: 15, letterSpacing: '-0.01em' }}>$39,104 spent</div>
          <div style={{ color: '#8b95a5', fontSize: 11.5 }}>of $55,000 monthly</div>
          <div style={{ marginTop: 8, color: '#9ccc65', fontSize: 11, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <MAIcon name="check-circle-2" size={11} />On pace · $15,896 remaining
          </div>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
        {budgets.map(b => (
          <div key={b.label}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, marginBottom: 5 }}>
              <span style={{ color: '#e6edf3' }}>{b.label}</span>
              <span className="ma-mono" style={{ color: b.used > 95 ? '#f5c85d' : '#8b95a5' }}>{b.used}%</span>
            </div>
            <div className="ma-pacing-track">
              <div className="ma-pacing-fill" style={{ width: `${b.used}%`, background: `linear-gradient(90deg, ${b.color}, ${b.color}99)` }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* === Campaigns summary (overview version) === */
function CampaignsSummaryTable() {
  const campaigns = [
    { name: 'Serenity · Detox · Conversion', obj: 'Leads', status: 'ok', statusText: 'Active', spend: '$9,240', pacing: 94, impr: '612K', clicks: '11.8K', ctr: '1.93%', leads: 118, cpl: '$78.31', roas: '4.82×' },
    { name: 'Serenity · Brand Awareness · IG', obj: 'Awareness', status: 'ok', statusText: 'Active', spend: '$6,140', pacing: 102, impr: '842K', clicks: '14.2K', ctr: '1.69%', leads: 82, cpl: '$74.87', roas: '3.91×' },
    { name: 'Inpatient · Retargeting · Video', obj: 'Conversions', status: 'ok', statusText: 'Active', spend: '$5,820', pacing: 88, impr: '218K', clicks: '8.4K', ctr: '3.85%', leads: 94, cpl: '$61.91', roas: '6.12×' },
    { name: 'Outpatient · Lookalike 1% · Feed', obj: 'Leads', status: 'warn', statusText: 'Learning', spend: '$4,080', pacing: 67, impr: '184K', clicks: '3.1K', ctr: '1.68%', leads: 41, cpl: '$99.51', roas: '2.14×' },
    { name: 'Family Program · Reels', obj: 'Leads', status: 'err', statusText: 'Under-delivery', spend: '$2,140', pacing: 48, impr: '94K', clicks: '1.2K', ctr: '1.28%', leads: 12, cpl: '$178.33', roas: '1.08×' },
  ];
  return (
    <div className="ma-panel" style={{ padding: 0, overflow: 'hidden' }}>
      <table className="ma-table">
        <thead>
          <tr>
            <th>Campaign</th><th>Objective</th>
            <th className="r">Spend</th><th className="r">Pacing</th>
            <th className="r">Impressions</th><th className="r">CTR</th>
            <th className="r">Leads</th><th className="r">Cost / lead</th><th className="r">ROAS</th>
          </tr>
        </thead>
        <tbody>
          {campaigns.map(c => (
            <tr key={c.name}>
              <td>
                <div className="ma-table-row-primary">
                  <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <span className={`ma-pill ${c.status === 'ok' ? 'ma-pill-ok' : c.status === 'warn' ? 'ma-pill-warn' : 'ma-pill-err'}`} style={{ padding: '2px 7px' }}>
                      <span className="ma-chip-dot" />{c.statusText}
                    </span>
                    {c.name}
                  </span>
                  <span className="ma-table-row-secondary">Delivering · 24h latency</span>
                </div>
              </td>
              <td style={{ color: '#b8c1cc', fontSize: 12 }}>{c.obj}</td>
              <td className="r ma-mono" style={{ color: '#fff' }}>{c.spend}</td>
              <td className="r"><PacingBar v={c.pacing} /></td>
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
  );
}

function PacingBar({ v }) {
  const color = v < 70 ? '#ff6b6b' : v > 110 ? '#f5c85d' : '#6B9D3E';
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 8 }}>
      <div style={{ width: 60, height: 5, background: 'rgba(30,58,95,0.5)', borderRadius: 3, overflow: 'hidden', position: 'relative' }}>
        <div style={{ position: 'absolute', left: '100%', top: -1, width: 1, height: 7, background: 'rgba(255,255,255,0.25)' }} />
        <div style={{ width: `${Math.min(v, 120)}%`, height: '100%', background: color, transition: 'width .5s' }} />
      </div>
      <span className="ma-mono" style={{ fontSize: 11.5, color, minWidth: 36 }}>{v}%</span>
    </div>
  );
}

/* === Audience breakdown (overview) === */
function AudienceBreakdownPanel() {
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
            <span className="ma-mono" style={{ fontSize: 12, color: '#fff', minWidth: 52, textAlign: 'right' }}>{r.conv} <span style={{ color: '#8b95a5', fontSize: 10 }}>leads</span></span>
          </div>
        ))}
      </div>
      <div className="ma-ai-note">
        <MAIcon name="sparkles" size={13} color="#00e6e6" />
        <div><b style={{ color: '#fff' }}>Women 35-44</b> drives 36% of leads at <b style={{ color: '#9ccc65' }}>$64 CPL</b> — 31% below account avg. Consider reallocating budget.</div>
      </div>
    </div>
  );
}

/* === Creative leaderboard (overview) === */
function CreativeLeaderboardPanel() {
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
        <button className="ma-linkbtn">View all 47<MAIcon name="arrow-right" size={11} /></button>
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

/* === Leads funnel === */
function LeadsFunnelPanel() {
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
          <div className="ma-win-note">
            <span style={{ color: '#9ccc65', fontWeight: 600 }}>↑ 18.7% lead volume</span> vs. prior 30d — Reels placements drove 68% of the lift.
          </div>
        </div>
      </div>
    </div>
  );
}

Object.assign(window, { OverviewTab });

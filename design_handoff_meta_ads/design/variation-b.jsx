// Meta Ads — Variation B · Diagnostic Command
// Anomaly-surfacing, action-oriented. Insight rail up top, KPI grid with health
// indicators, frequency/saturation heatmap, fatigue watchlist, placement diff.

const { useState: useMAB } = React;

function VariationB() {
  const [tab, setTab] = useMAB('diagnose');
  const tabs = [
    { id: 'diagnose', label: 'Diagnose', icon: 'activity' },
    { id: 'campaigns', label: 'Campaigns', icon: 'megaphone' },
    { id: 'creative', label: 'Creative', icon: 'image' },
    { id: 'audiences', label: 'Audiences', icon: 'users' },
    { id: 'spend', label: 'Spend', icon: 'dollar-sign' },
    { id: 'attribution', label: 'Attribution', icon: 'git-branch' },
  ];

  return (
    <div className="ma ma-B">
      <MATopbar
        title="Meta Ads · Command"
        subtitle="DIAGNOSTIC VIEW · LIVE"
        tabs={tabs}
        activeTab={tab}
        onTab={setTab}
        right={<>
          <span className="ma-pill ma-pill-ok" style={{ padding: '5px 10px' }}>
            <span className="ma-live" />LIVE · 14s ago
          </span>
        </>}
      />

      <MAFilters>
        <MASelect value="all" onChange={() => {}} options={[{value:'all',label:'All Ad Accounts · 4'},{value:'1',label:'Serenity Springs · Main'}]} />
        <MASelect value="24h" onChange={() => {}} options={[{value:'24h',label:'Last 24 hours'},{value:'7d',label:'Last 7 days'},{value:'30d',label:'Last 30 days'}]} />
        <MASelect value="all" onChange={() => {}} options={[{value:'all',label:'All severities'},{value:'crit',label:'Critical only'},{value:'warn',label:'Warnings'}]} />
        <div style={{ flex: 1 }} />
        <button className="ma-top-profile" style={{ padding: '8px 12px', gap: 6 }}>
          <MAIcon name="bell" size={13} /><span style={{ fontSize: 12 }}>3 new alerts</span>
        </button>
        <button className="ma-top-profile" style={{ padding: '8px 12px', gap: 6, background: 'linear-gradient(135deg, rgba(0,128,255,0.3), rgba(0,230,230,0.2))', borderColor: 'rgba(0,230,230,0.5)' }}>
          <MAIcon name="wand-2" size={13} style={{ color: '#00e6e6' }} /><span style={{ fontSize: 12, color: '#fff' }}>Auto-fix</span>
        </button>
      </MAFilters>

      <div className="ma-page">
        {/* Hero diagnostic */}
        <DiagnosticHero />

        {/* Insights rail */}
        <div className="ma-sec-head">
          <h2>Needs attention</h2>
          <div className="ma-sec-rule" />
          <p>Ranked by impact · $ at risk</p>
        </div>
        <InsightsRail />

        {/* KPI with health indicators */}
        <div className="ma-sec-head" style={{ marginTop: 28 }}>
          <h2>Health check</h2>
          <div className="ma-sec-rule" />
          <p>All systems scored against targets</p>
        </div>
        <div className="ma-kpi-row" style={{ gridTemplateColumns: 'repeat(4, 1fr)', marginBottom: 28 }}>
          <HealthKPI label="Cost / lead" value="$93.24" target="$85.00" status="warn" delta="+9.7%" note="Above target 6 of last 7 days" />
          <HealthKPI label="CTR" value="1.94%" target="1.60%" status="ok" delta="+0.34pp" note="Trending up · all placements" />
          <HealthKPI label="Frequency" value="3.8" target="< 3.0" status="err" delta="+1.2" note="Saturation risk on 3 ad sets" />
          <HealthKPI label="ROAS" value="3.41×" target="3.00×" status="ok" delta="+13.7%" note="Beating target steadily" />
        </div>

        {/* Fatigue + heatmap */}
        <div style={{ display: 'grid', gridTemplateColumns: '1.1fr 1fr', gap: 20, marginBottom: 28 }}>
          <FatigueWatchlist />
          <FrequencyHeatmap />
        </div>

        {/* Placement diff + action log */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 }}>
          <PlacementDiff />
          <ActionLog />
        </div>
      </div>
    </div>
  );
}

function DiagnosticHero() {
  return (
    <div className="ma-panel" style={{ marginBottom: 22, padding: 24, background: 'linear-gradient(135deg, rgba(0,128,255,0.12), rgba(168,85,247,0.08))', borderColor: 'rgba(0,230,230,0.3)' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr auto', gap: 24, alignItems: 'center' }}>
        <div style={{ width: 64, height: 64, borderRadius: 16, background: 'linear-gradient(135deg, #0080ff, #00e6e6)', display: 'grid', placeItems: 'center', boxShadow: '0 0 32px rgba(0,230,230,0.35)' }}>
          <MAIcon name="activity" size={28} style={{ color: '#0a0e14' }} />
        </div>
        <div>
          <div style={{ fontSize: 11, color: '#00e6e6', letterSpacing: '0.16em', textTransform: 'uppercase', fontWeight: 600, marginBottom: 4 }}>Account Health · 78/100</div>
          <div style={{ fontSize: 22, fontWeight: 600, color: '#fff', lineHeight: 1.3, letterSpacing: '-0.01em' }}>
            3 issues costing an est. <span className="ma-grad-text">$2,180/week</span> — 1 critical, 2 warnings.
          </div>
          <div style={{ fontSize: 12.5, color: '#b8c1cc', marginTop: 6 }}>
            Top driver: <b style={{ color: '#fff' }}>Family Program · Reels</b> is under-delivering 52% below pacing. Fix now to recover ~$1,420/week.
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button style={{ padding: '10px 16px', background: 'rgba(10,14,20,0.6)', color: '#e6edf3', border: '1px solid rgba(30,58,95,0.6)', borderRadius: 10, fontFamily: 'inherit', fontSize: 12, cursor: 'pointer', display: 'inline-flex', gap: 6, alignItems: 'center' }}>
            <MAIcon name="external-link" size={12} />View report
          </button>
          <button style={{ padding: '10px 18px', background: 'linear-gradient(135deg, #0080ff, #00e6e6)', color: '#0a0e14', border: 'none', borderRadius: 10, fontFamily: 'inherit', fontSize: 12, fontWeight: 700, cursor: 'pointer', display: 'inline-flex', gap: 6, alignItems: 'center', boxShadow: '0 0 20px rgba(0,230,230,0.35)' }}>
            <MAIcon name="wand-2" size={12} />Auto-fix all
          </button>
        </div>
      </div>
    </div>
  );
}

function InsightsRail() {
  const insights = [
    { kind: 'alert', icon: 'alert-triangle', title: 'Family Program · Reels under-delivering 52% below pacing', desc: 'Est. $1,420/wk leaving the table. CPL up 91%. Likely creative fatigue + audience saturation.', meta: ['2h ago', 'Campaign · Reels', '$1,420/wk impact'] },
    { kind: 'warn', icon: 'repeat', title: 'Lookalike 1% ad set saturating · frequency 4.8', desc: 'Frequency crossed threshold yesterday. CTR fell 18% week-over-week. Recommend audience refresh or expansion to 2%.', meta: ['18h ago', 'Ad set', 'Medium risk'] },
    { kind: 'win', icon: 'sparkles', title: 'Reels · testimonial creative beating all other formats', desc: 'CPL 41% lower than account avg. Consider scaling budget from $85/day to $250/day for the variant.', meta: ['1d ago', 'Creative', '+$840 est. lift'] },
    { kind: 'info', icon: 'flag-triangle-right', title: 'New iOS 18 attribution gap detected', desc: 'Meta-reported conversions trailing CRM by 22% last week — up from 9%. Review CAPI events & UTM coverage.', meta: ['2d ago', 'Attribution', 'Tracking'] },
  ];
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 12 }}>
      {insights.map((i, idx) => (
        <div key={idx} className={`ma-insight ma-insight-${i.kind}`}>
          <div className="ma-insight-icon"><MAIcon name={i.icon} size={16} /></div>
          <div className="ma-insight-body">
            <div className="ma-insight-title">{i.title}</div>
            <p className="ma-insight-desc">{i.desc}</p>
            <div className="ma-insight-meta">{i.meta.map((m, j) => <span key={j}>{m}{j < i.meta.length - 1 && <span style={{ marginLeft: 10, opacity: 0.4 }}>·</span>}</span>)}</div>
          </div>
        </div>
      ))}
    </div>
  );
}

function HealthKPI({ label, value, target, status, delta, note }) {
  const colors = { ok: '#6B9D3E', warn: '#f5c85d', err: '#ff6b6b' };
  const ring = colors[status];
  return (
    <div className="ma-kpi" style={{ borderColor: ring + '55' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div className="ma-kpi-label">{label}</div>
        <span className={`ma-pill ${status === 'ok' ? 'ma-pill-ok' : status === 'warn' ? 'ma-pill-warn' : 'ma-pill-err'}`}>
          <span style={{ width: 5, height: 5, borderRadius: '50%', background: ring, display: 'inline-block', boxShadow: `0 0 6px ${ring}` }} />
          {status === 'ok' ? 'On target' : status === 'warn' ? 'Above target' : 'Saturating'}
        </span>
      </div>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, marginTop: 10 }}>
        <div className="ma-kpi-value ma-mono" style={{ color: ring }}>{value}</div>
        <div className="ma-mono" style={{ fontSize: 11, color: '#8b95a5' }}>target {target}</div>
      </div>
      <div style={{ fontSize: 11, color: '#b8c1cc', marginTop: 4 }}>{delta} · {note}</div>
    </div>
  );
}

function FatigueWatchlist() {
  const rows = [
    { name: 'Lookalike 1% · Feed', freq: 4.8, ctrDelta: -18, cpl: 112, days: 21, risk: 'high' },
    { name: 'Retargeting · 180d', freq: 4.2, ctrDelta: -9, cpl: 98, days: 14, risk: 'med' },
    { name: 'Interest · Recovery', freq: 3.4, ctrDelta: -5, cpl: 88, days: 9, risk: 'med' },
    { name: 'Broad · US 35-54', freq: 2.8, ctrDelta: -2, cpl: 81, days: 6, risk: 'low' },
  ];
  const riskColor = { high: '#ff6b6b', med: '#f5c85d', low: '#6B9D3E' };
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Creative fatigue watchlist</h3><p>Ad sets with rising frequency & falling CTR</p></div>
        <MAIcon name="repeat" size={16} color="#f5c85d" />
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {rows.map(r => (
          <div key={r.name} style={{ display: 'grid', gridTemplateColumns: '1.8fr 70px 1fr 70px auto', alignItems: 'center', gap: 12, padding: 10, background: 'rgba(30,38,49,0.3)', borderRadius: 10, border: '1px solid rgba(30,58,95,0.25)' }}>
            <div>
              <div style={{ fontSize: 12.5, color: '#fff', fontWeight: 500 }}>{r.name}</div>
              <div style={{ fontSize: 10.5, color: '#8b95a5' }}>Running {r.days} days</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div className="ma-mono" style={{ color: r.freq > 4 ? '#ff8a8a' : r.freq > 3 ? '#f5c85d' : '#9ccc65', fontSize: 14, fontWeight: 600 }}>{r.freq}</div>
              <div style={{ fontSize: 9, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Freq</div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <MASpark data={[40,38,42,36,34,30,28,26,24,22]} color="#ff6b6b" fill={false} width={70} height={20} />
              <span className="ma-mono" style={{ fontSize: 11, color: '#ff8a8a' }}>{r.ctrDelta}%</span>
            </div>
            <div className="ma-mono" style={{ textAlign: 'right', fontSize: 12, color: '#fff' }}>${r.cpl}</div>
            <span className="ma-pill" style={{ background: riskColor[r.risk] + '22', color: riskColor[r.risk], borderColor: riskColor[r.risk] + '66' }}>
              {r.risk.toUpperCase()}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

function FrequencyHeatmap() {
  // 7 days × 7 audiences — frequency values
  const audiences = ['LA 1%', 'LA 2%', 'Retgt 90d', 'Retgt 180d', 'Int · Rec', 'Broad US', 'Geo · SoCal'];
  const data = audiences.map(() => Array.from({ length: 10 }, () => Math.round((1.2 + Math.random() * 4) * 10) / 10));
  const heatColor = v => {
    if (v < 2) return ['#1e3a5f', '#7fc0ff'];
    if (v < 3) return ['#163a4e', '#00e6e6'];
    if (v < 3.8) return ['#4e4317', '#f5c85d'];
    return ['#4e1b2d', '#ff8a8a'];
  };
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Frequency by audience · 10 days</h3><p>Darker = saturating faster. Target &lt; 3.0</p></div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 10, color: '#8b95a5' }}>
          <span style={{ width: 10, height: 10, background: '#163a4e', borderRadius: 2 }} />Healthy
          <span style={{ width: 10, height: 10, background: '#4e4317', borderRadius: 2, marginLeft: 4 }} />Watch
          <span style={{ width: 10, height: 10, background: '#4e1b2d', borderRadius: 2, marginLeft: 4 }} />Saturating
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '82px repeat(10, 1fr)', gap: 3, fontSize: 10.5 }}>
        <div />
        {Array.from({ length: 10 }).map((_, i) => <div key={i} style={{ textAlign: 'center', color: '#8b95a5', fontFamily: 'JetBrains Mono', fontSize: 9.5 }}>{`D${i+1}`}</div>)}
        {audiences.map((a, ai) => (
          <React.Fragment key={a}>
            <div style={{ color: '#b8c1cc', fontSize: 11, paddingRight: 6, textAlign: 'right', alignSelf: 'center' }}>{a}</div>
            {data[ai].map((v, di) => {
              const [bg, fg] = heatColor(v);
              return (
                <div key={di} className="ma-heat-cell" style={{ background: bg, color: fg, border: `1px solid ${fg}22` }}>
                  {v}
                </div>
              );
            })}
          </React.Fragment>
        ))}
      </div>
    </div>
  );
}

function PlacementDiff() {
  const rows = [
    { name: 'Reels', spend: 12480, spendPct: 32, cpl: 61, leadPct: 38, arrow: 'up', delta: '+18%' },
    { name: 'Feed', spend: 14920, spendPct: 39, cpl: 88, leadPct: 32, arrow: 'flat', delta: '±0%' },
    { name: 'Stories', spend: 5240, spendPct: 14, cpl: 94, leadPct: 15, arrow: 'up', delta: '+6%' },
    { name: 'Audience Net', spend: 3120, spendPct: 8, cpl: 142, leadPct: 8, arrow: 'down', delta: '-9%' },
    { name: 'Marketplace', spend: 2650, spendPct: 7, cpl: 208, leadPct: 7, arrow: 'down', delta: '-21%' },
  ];
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Placement efficiency</h3><p>Spend share vs. lead share · detect where budget is misplaced</p></div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {rows.map(r => {
          const misaligned = Math.abs(r.spendPct - r.leadPct) > 3;
          return (
            <div key={r.name}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 5 }}>
                <span style={{ display: 'flex', gap: 8, alignItems: 'center', color: '#fff' }}>
                  <MAIcon name={r.name === 'Reels' ? 'video' : r.name === 'Feed' ? 'rectangle-horizontal' : r.name === 'Stories' ? 'rectangle-vertical' : 'grid-3x3'} size={12} />
                  {r.name}
                </span>
                <span style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
                  <span className="ma-mono" style={{ color: '#00e6e6', fontSize: 12 }}>${r.cpl} CPL</span>
                  <span className="ma-mono" style={{ color: r.arrow === 'up' ? '#9ccc65' : r.arrow === 'down' ? '#ff8a8a' : '#8b95a5', fontSize: 11 }}>{r.delta}</span>
                </span>
              </div>
              {/* Two parallel bars */}
              <div style={{ display: 'grid', gridTemplateColumns: '50px 1fr 40px', gap: 8, fontSize: 10, alignItems: 'center' }}>
                <span style={{ color: '#8b95a5', textTransform: 'uppercase', letterSpacing: '0.08em' }}>Spend</span>
                <div style={{ height: 8, background: 'rgba(30,58,95,0.3)', borderRadius: 2 }}>
                  <div style={{ width: `${r.spendPct * 2.5}%`, height: '100%', background: '#0080ff', borderRadius: 2 }} />
                </div>
                <span className="ma-mono" style={{ color: '#b8c1cc', textAlign: 'right' }}>{r.spendPct}%</span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '50px 1fr 40px', gap: 8, fontSize: 10, alignItems: 'center', marginTop: 3 }}>
                <span style={{ color: '#8b95a5', textTransform: 'uppercase', letterSpacing: '0.08em' }}>Leads</span>
                <div style={{ height: 8, background: 'rgba(30,58,95,0.3)', borderRadius: 2 }}>
                  <div style={{ width: `${r.leadPct * 2.5}%`, height: '100%', background: '#00e6e6', borderRadius: 2 }} />
                </div>
                <span className="ma-mono" style={{ color: '#b8c1cc', textAlign: 'right' }}>{r.leadPct}%</span>
              </div>
              {misaligned && (
                <div style={{ marginTop: 5, fontSize: 10.5, color: '#f5c85d', paddingLeft: 58 }}>
                  <MAIcon name="alert-triangle" size={10} style={{ marginRight: 4 }} />
                  Over-allocated by {r.spendPct - r.leadPct}pp vs. lead contribution
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function ActionLog() {
  const entries = [
    { time: '09:42', who: 'Clarion AI', action: 'Paused 3 under-performing ads', detail: '"Healing starts" variants · CPL > $180', impact: '+$420/wk', kind: 'win' },
    { time: 'Yesterday', who: 'Sarah P.', action: 'Increased budget on Reels testimonial', detail: '$85/d → $200/d · Adv. Campaign Budget', impact: '+$840/wk est.', kind: 'info' },
    { time: 'Yesterday', who: 'Clarion AI', action: 'Flagged frequency saturation', detail: 'Lookalike 1% crossed freq 4.8 threshold', impact: '—', kind: 'warn' },
    { time: '2d ago', who: 'David L.', action: 'Launched 4 new Reels variants', detail: 'Family Program · UGC set', impact: 'tracking', kind: 'info' },
    { time: '3d ago', who: 'Clarion AI', action: 'Rebalanced campaign budget', detail: 'Shifted $420/d from Audience Net to Reels', impact: '+$1,120/wk', kind: 'win' },
  ];
  const dot = { win: '#6B9D3E', info: '#00e6e6', warn: '#f5c85d' };
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Action log</h3><p>Last 3 days · AI + human</p></div>
        <button style={{ fontSize: 11, color: '#00e6e6', background: 'none', border: 'none', cursor: 'pointer' }}>View full log →</button>
      </div>
      <div style={{ position: 'relative' }}>
        <div style={{ position: 'absolute', left: 46, top: 8, bottom: 8, width: 1, background: 'rgba(30,58,95,0.5)' }} />
        {entries.map((e, i) => (
          <div key={i} style={{ display: 'grid', gridTemplateColumns: '40px 16px 1fr auto', gap: 10, padding: '10px 0', alignItems: 'flex-start' }}>
            <span className="ma-mono" style={{ fontSize: 11, color: '#8b95a5', textAlign: 'right', paddingTop: 2 }}>{e.time}</span>
            <div style={{ position: 'relative', display: 'grid', placeItems: 'center', paddingTop: 4 }}>
              <span style={{ width: 10, height: 10, borderRadius: '50%', background: dot[e.kind], boxShadow: `0 0 8px ${dot[e.kind]}`, position: 'relative', zIndex: 1 }} />
            </div>
            <div>
              <div style={{ fontSize: 12.5, color: '#fff', fontWeight: 500 }}>{e.action}</div>
              <div style={{ fontSize: 11, color: '#8b95a5', marginTop: 2 }}>{e.who} · {e.detail}</div>
            </div>
            <span className="ma-mono" style={{ fontSize: 11, color: e.kind === 'win' ? '#9ccc65' : '#b8c1cc', whiteSpace: 'nowrap' }}>{e.impact}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

Object.assign(window, { VariationB });

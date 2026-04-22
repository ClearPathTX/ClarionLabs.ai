// Leads tab — pipeline kanban, lead list, source attribution, SLA timer
const { useState: useLD } = React;

function LeadsTab() {
  const [view, setView] = useLD('list');

  const leads = [
    { id: 1, name: 'Jennifer M.', initials: 'JM', stage: 'admitted', source: 'Detox Conv · Reels', campaign: 'Detox', age: '35-44', loc: 'Los Angeles, CA', value: '$18,400', time: '2h ago', insurance: 'Blue Cross', score: 92 },
    { id: 2, name: 'Marcus T.', initials: 'MT', stage: 'scheduled', source: 'Retargeting · Video', campaign: 'Retargeting', age: '45-54', loc: 'San Diego, CA', value: '$14,200', time: '4h ago', insurance: 'Aetna', score: 88 },
    { id: 3, name: 'Sarah L.', initials: 'SL', stage: 'contacted', source: 'Brand · IG', campaign: 'Brand IG', age: '35-44', loc: 'Orange Co, CA', value: '$12,800', time: '6h ago', insurance: 'United', score: 81 },
    { id: 4, name: 'David K.', initials: 'DK', stage: 'new', source: 'Lookalike 1%', campaign: 'Detox', age: '45-54', loc: 'Phoenix, AZ', value: '—', time: '8h ago', insurance: 'Cigna', score: 74 },
    { id: 5, name: 'Ashley P.', initials: 'AP', stage: 'admitted', source: 'Family · Reels', campaign: 'Family Prog', age: '25-34', loc: 'Las Vegas, NV', value: '$16,200', time: '1d ago', insurance: 'Blue Cross', score: 95 },
    { id: 6, name: 'Robert G.', initials: 'RG', stage: 'contacted', source: 'Professionals · Feed', campaign: 'Professionals', age: '45-54', loc: 'Seattle, WA', value: '—', time: '1d ago', insurance: 'Self-pay', score: 78 },
    { id: 7, name: 'Emily R.', initials: 'ER', stage: 'scheduled', source: 'Interest · Recovery', campaign: 'Detox', age: '35-44', loc: 'Portland, OR', value: '$11,800', time: '1d ago', insurance: 'Kaiser', score: 85 },
    { id: 8, name: 'Michael H.', initials: 'MH', stage: 'disqualified', source: 'Broad US', campaign: 'Brand IG', age: '55-64', loc: 'Sacramento, CA', value: '—', time: '2d ago', insurance: 'Medicare', score: 42 },
    { id: 9, name: 'Patricia W.', initials: 'PW', stage: 'admitted', source: 'Testimonial · Reels', campaign: 'Detox', age: '35-44', loc: 'Los Angeles, CA', value: '$19,600', time: '2d ago', insurance: 'Cigna', score: 96 },
    { id: 10, name: 'James F.', initials: 'JF', stage: 'scheduled', source: 'Veterans · Video', campaign: 'Veterans', age: '35-44', loc: 'San Diego, CA', value: '$15,400', time: '2d ago', insurance: 'VA', score: 90 },
    { id: 11, name: 'Linda B.', initials: 'LB', stage: 'new', source: 'UGC · Stories', campaign: 'Family Prog', age: '45-54', loc: 'Los Angeles, CA', value: '—', time: '3d ago', insurance: 'Blue Cross', score: 71 },
    { id: 12, name: 'Thomas D.', initials: 'TD', stage: 'contacted', source: 'Lookalike 2%', campaign: 'Detox', age: '35-44', loc: 'Long Beach, CA', value: '—', time: '3d ago', insurance: 'Aetna', score: 76 },
  ];

  const stageCount = s => leads.filter(l => l.stage === s).length;

  return (
    <div className="ma-page">
      {/* Summary */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: 12, marginBottom: 22 }}>
        {[
          { label: 'New leads · 30d', value: '412', delta: '+18.7%', color: '#fff' },
          { label: 'CRM-qualified', value: '184', delta: '+22.4%', color: '#00e6e6' },
          { label: 'Admitted', value: '42', delta: '+16.2%', color: '#9ccc65' },
          { label: 'Pipeline value', value: '$771K', delta: '+24.1%', color: '#9ccc65' },
          { label: 'Avg response time', value: '4m 32s', delta: '-2m 11s', color: '#9ccc65', dir: 'down' },
        ].map(k => (
          <div key={k.label} className="ma-panel" style={{ padding: 16 }}>
            <div className="ma-kpi-label">{k.label}</div>
            <div className="ma-mono" style={{ fontSize: 22, color: k.color, fontWeight: 600, marginTop: 6, letterSpacing: '-0.015em' }}>{k.value}</div>
            <div className={`ma-kpi-delta ${k.dir === 'down' ? 'ma-up' : 'ma-up'}`} style={{ marginTop: 4 }}>
              <MAIcon name="trending-up" size={11} />{k.delta}
            </div>
          </div>
        ))}
      </div>

      {/* Attribution + SLA */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20, marginBottom: 28 }}>
        <LeadsSourceAttribution />
        <ResponseTimePanel />
      </div>

      {/* View toggle */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 600, color: '#fff', letterSpacing: '-0.015em' }}>Lead pipeline</h2>
        <div style={{ flex: 1 }} />
        <div style={{ display: 'flex', gap: 4, padding: 3, background: 'rgba(21,27,35,0.6)', border: '1px solid rgba(30,58,95,0.4)', borderRadius: 10 }}>
          {[['list','List','list'],['kanban','Kanban','columns']].map(([v,l,i]) => (
            <button key={v} onClick={() => setView(v)} className={`ma-chipbtn ${view === v ? 'on' : ''}`} style={{ border: 'none' }}>
              <MAIcon name={i} size={11} />{l}
            </button>
          ))}
        </div>
        <button className="ma-chipbtn"><MAIcon name="filter" size={11} />Filter</button>
        <button className="ma-btn ma-btn-primary" style={{ padding: '7px 12px' }}><MAIcon name="external-link" size={11} />Open in CRM</button>
      </div>

      {view === 'list' ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {leads.map(l => <LeadRow key={l.id} {...l} />)}
        </div>
      ) : (
        <div className="ma-kan">
          {[['new','New',stageCount('new'),'#00e6e6'],['contacted','Contacted',stageCount('contacted'),'#0080ff'],['scheduled','Scheduled',stageCount('scheduled'),'#a855f7'],['admitted','Admitted',stageCount('admitted'),'#6B9D3E'],['disqualified','Disqualified',stageCount('disqualified'),'#8b95a5']].map(([s,l,n,c]) => (
            <div key={s} className="ma-kan-col">
              <div className="ma-kan-head"><span style={{ color: c }}>{l}</span><span className="ma-kan-count">{n}</span></div>
              {leads.filter(L => L.stage === s).map(L => (
                <div key={L.id} className="ma-kan-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                    <div className="ma-kan-name">{L.name}</div>
                    <span className="ma-mono" style={{ fontSize: 10, color: L.score >= 90 ? '#9ccc65' : L.score >= 75 ? '#00e6e6' : L.score >= 60 ? '#f5c85d' : '#ff8a8a' }}>{L.score}</span>
                  </div>
                  <div style={{ fontSize: 10.5, color: '#b8c1cc', marginBottom: 6 }}>{L.source}</div>
                  <div className="ma-kan-meta">
                    <span>{L.loc.split(',')[0]}</span>
                    <span>{L.value !== '—' ? L.value : L.time}</span>
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function LeadRow({ initials, name, stage, source, loc, age, value, time, insurance, score }) {
  const stageClass = { new: 'ma-stage-new', contacted: 'ma-stage-contacted', scheduled: 'ma-stage-scheduled', admitted: 'ma-stage-admitted', disqualified: 'ma-stage-disqualified' }[stage];
  const scoreColor = score >= 90 ? '#9ccc65' : score >= 75 ? '#00e6e6' : score >= 60 ? '#f5c85d' : '#ff8a8a';
  return (
    <div className="ma-leadcard">
      <div className="ma-leadcard-av">{initials}</div>
      <div>
        <div className="ma-leadcard-name">{name}</div>
        <div className="ma-leadcard-meta">
          <span>{age} · {loc}</span>
          <span>·</span>
          <span>{insurance}</span>
          <span>·</span>
          <span style={{ color: '#e6edf3' }}>{source}</span>
        </div>
      </div>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
        <div style={{ textAlign: 'center' }}>
          <div style={{ fontSize: 9.5, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Score</div>
          <div className="ma-mono" style={{ fontSize: 15, color: scoreColor, fontWeight: 600 }}>{score}</div>
        </div>
        <div style={{ textAlign: 'center' }}>
          <div style={{ fontSize: 9.5, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Value</div>
          <div className="ma-mono" style={{ fontSize: 13, color: value !== '—' ? '#fff' : '#8b95a5', fontWeight: 600 }}>{value}</div>
        </div>
        <span className={`ma-stage-pill ${stageClass}`}>{stage}</span>
        <span className="ma-mono" style={{ fontSize: 11, color: '#8b95a5', minWidth: 60, textAlign: 'right' }}>{time}</span>
      </div>
      <div className="ma-row-actions" style={{ opacity: 1 }}>
        <button className="ma-iconbtn"><MAIcon name="phone" size={12} /></button>
        <button className="ma-iconbtn"><MAIcon name="message-circle" size={12} /></button>
        <button className="ma-iconbtn"><MAIcon name="more-horizontal" size={12} /></button>
      </div>
    </div>
  );
}

function LeadsSourceAttribution() {
  const sources = [
    { name: 'Testimonial · Reels', leads: 87, qual: 54, admit: 18, cpl: 37, col: '#00e6e6' },
    { name: 'Retargeting · Video', leads: 62, qual: 41, admit: 12, cpl: 48, col: '#0080ff' },
    { name: 'Detox · Conversion', leads: 54, qual: 32, admit: 9, cpl: 61, col: '#a855f7' },
    { name: 'Family · Reels', leads: 38, qual: 18, admit: 4, cpl: 82, col: '#f5c85d' },
    { name: 'Brand · IG', leads: 34, qual: 14, admit: 3, cpl: 74, col: '#6B9D3E' },
  ];
  const maxL = Math.max(...sources.map(s => s.leads));
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>Source attribution</h3><p>Leads → qualified → admitted</p></div>
        <span className="ma-pill ma-pill-info"><MAIcon name="git-merge" size={10} />Meta + CRM</span>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {sources.map(s => (
          <div key={s.name} style={{ display: 'grid', gridTemplateColumns: '160px 1fr auto', gap: 14, alignItems: 'center' }}>
            <span style={{ fontSize: 12, color: '#e6edf3' }}>{s.name}</span>
            <div style={{ position: 'relative', height: 24, borderRadius: 6, background: 'rgba(30,58,95,0.3)', overflow: 'hidden' }}>
              <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${(s.leads / maxL) * 100}%`, background: `linear-gradient(90deg, ${s.col}33, ${s.col}66)` }} />
              <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${(s.qual / maxL) * 100}%`, background: `linear-gradient(90deg, ${s.col}77, ${s.col})` }} />
              <div style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${(s.admit / maxL) * 100}%`, background: s.col }} />
              <div style={{ position: 'absolute', right: 8, top: 3, fontSize: 11, color: '#fff', fontFamily: 'JetBrains Mono' }}>{s.leads} → {s.qual} → <b>{s.admit}</b></div>
            </div>
            <span className="ma-mono" style={{ fontSize: 12, color: '#00e6e6', minWidth: 44, textAlign: 'right' }}>${s.cpl}</span>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 14, display: 'flex', gap: 14, fontSize: 10.5, color: '#8b95a5', paddingTop: 10, borderTop: '1px solid rgba(30,58,95,0.3)' }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 10, height: 10, background: 'rgba(0,230,230,0.25)', borderRadius: 2 }} />All leads</span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 10, height: 10, background: 'rgba(0,230,230,0.6)', borderRadius: 2 }} />CRM-qualified</span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}><span style={{ width: 10, height: 10, background: '#00e6e6', borderRadius: 2 }} />Admitted</span>
      </div>
    </div>
  );
}

function ResponseTimePanel() {
  const buckets = [
    { label: '< 5 min', pct: 68, color: '#6B9D3E' },
    { label: '5-15 min', pct: 18, color: '#00e6e6' },
    { label: '15-60 min', pct: 9, color: '#f5c85d' },
    { label: '> 1 hr', pct: 5, color: '#ff8a8a' },
  ];
  return (
    <div className="ma-panel">
      <div className="ma-panel-head">
        <div><h3>First-response SLA</h3><p>Meta lead → CRM contact</p></div>
        <MAIcon name="clock" size={14} color="#00e6e6" />
      </div>
      <div style={{ textAlign: 'center', marginBottom: 18 }}>
        <div className="ma-mono" style={{ fontSize: 36, color: '#9ccc65', fontWeight: 700, letterSpacing: '-0.02em' }}>4m 32s</div>
        <div style={{ fontSize: 11, color: '#8b95a5', marginTop: 2 }}>Avg response · 2m 11s faster than last month</div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {buckets.map(b => (
          <div key={b.label}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, marginBottom: 4 }}>
              <span style={{ color: '#e6edf3' }}>{b.label}</span>
              <span className="ma-mono" style={{ color: b.color }}>{b.pct}%</span>
            </div>
            <div className="ma-pacing-track">
              <div className="ma-pacing-fill" style={{ width: `${b.pct}%`, background: b.color }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

Object.assign(window, { LeadsTab });

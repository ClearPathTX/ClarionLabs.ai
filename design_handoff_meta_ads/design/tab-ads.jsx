// Ads tab — creative gallery, format breakdown, head-to-head
function AdsTab() {
  const ads = [
    { id:1, rank:1, title:'"You\'re not alone" · 30s', format:'Video · 9:16', placement:'Reels', spend:'$3,240', impr:'214K', ctr:'4.82%', leads:87, cpl:'$37.24', status:'top', isVideo:true },
    { id:2, rank:2, title:'"Healing starts here" · Carousel', format:'Carousel · 6', placement:'Feed', spend:'$2,180', impr:'186K', ctr:'3.18%', leads:48, cpl:'$45.42', status:'top' },
    { id:3, rank:3, title:'"One call away" · CTA', format:'Image · 1:1', placement:'Feed', spend:'$1,940', impr:'162K', ctr:'2.41%', leads:38, cpl:'$51.05', status:'ok' },
    { id:4, rank:4, title:'Family Program · UGC', format:'Video · 4:5', placement:'Stories', spend:'$1,820', impr:'148K', ctr:'2.08%', leads:32, cpl:'$56.88', status:'ok', isVideo:true },
    { id:5, rank:5, title:'Detox · Motion graphic', format:'Video · 1:1', placement:'Feed', spend:'$1,640', impr:'124K', ctr:'1.74%', leads:24, cpl:'$68.33', status:'ok', isVideo:true },
    { id:6, rank:6, title:'Insurance accepted · Static', format:'Image · 4:5', placement:'Feed', spend:'$1,420', impr:'118K', ctr:'1.62%', leads:22, cpl:'$64.55' },
    { id:7, rank:7, title:'Therapist intro · Talking head', format:'Video · 9:16', placement:'Reels', spend:'$1,240', impr:'94K', ctr:'2.94%', leads:20, cpl:'$62.00', isVideo:true },
    { id:8, rank:8, title:'Campus virtual tour', format:'Video · 16:9', placement:'Feed', spend:'$980', impr:'76K', ctr:'1.48%', leads:12, cpl:'$81.67', isVideo:true },
    { id:9, rank:9, title:'What to expect · Checklist', format:'Carousel · 4', placement:'Feed', spend:'$840', impr:'68K', ctr:'2.18%', leads:14, cpl:'$60.00' },
    { id:10, rank:10, title:'Grief & trauma · Testimonial', format:'Video · 4:5', placement:'Stories', spend:'$780', impr:'58K', ctr:'1.92%', leads:10, cpl:'$78.00', isVideo:true, status:'warn' },
    { id:11, rank:11, title:'24/7 hotline · Static', format:'Image · 1:1', placement:'Feed', spend:'$620', impr:'42K', ctr:'1.24%', leads:5, cpl:'$124.00', status:'warn' },
    { id:12, rank:12, title:'Aftercare program overview', format:'Video · 1:1', placement:'Feed', spend:'$540', impr:'38K', ctr:'1.08%', leads:4, cpl:'$135.00', status:'warn', isVideo:true },
  ];

  return (
    <div className="ma-page">
      {/* Format mix */}
      <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr 1fr', gap: 12, marginBottom: 24 }}>
        <div className="ma-panel" style={{ padding: 16 }}>
          <div className="ma-kpi-label">Format mix · spend</div>
          <FormatStacked />
        </div>
        <div className="ma-panel" style={{ padding: 16 }}>
          <div className="ma-kpi-label">Best performing format</div>
          <div style={{ marginTop: 10 }}>
            <div style={{ fontSize: 22, fontWeight: 600, color: '#fff', letterSpacing: '-0.015em' }}>Video · 9:16 Reels</div>
            <div style={{ fontSize: 12, color: '#b8c1cc', marginTop: 4 }}>CPL <span className="ma-mono" style={{ color: '#9ccc65' }}>$37</span> · 41% below avg</div>
            <div style={{ marginTop: 12, padding: 10, background: 'rgba(107,157,62,0.1)', border: '1px solid rgba(107,157,62,0.3)', borderRadius: 10, fontSize: 11.5, color: '#b8c1cc', lineHeight: 1.5 }}>
              <MAIcon name="sparkles" size={12} color="#9ccc65" /> Shift 15% of Feed video budget to Reels for estimated <b style={{ color: '#9ccc65' }}>+$1,240/wk lift</b>.
            </div>
          </div>
        </div>
        <div className="ma-panel" style={{ padding: 16 }}>
          <div className="ma-kpi-label">Creative rotation health</div>
          <div style={{ marginTop: 10 }}>
            <div style={{ fontSize: 22, fontWeight: 600, color: '#f5c85d', letterSpacing: '-0.015em' }}>12 / 47 fatigued</div>
            <div style={{ fontSize: 12, color: '#b8c1cc', marginTop: 4 }}>Running ≥ 21 days with declining CTR</div>
            <div style={{ marginTop: 12 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#8b95a5', marginBottom: 4 }}><span>Fresh &lt;7d</span><span>14</span></div>
              <div style={{ height: 6, background: 'rgba(30,58,95,0.4)', borderRadius: 3, marginBottom: 6, overflow: 'hidden' }}><div style={{ width: '30%', height: '100%', background: '#9ccc65' }} /></div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#8b95a5', marginBottom: 4 }}><span>Stable 7-21d</span><span>21</span></div>
              <div style={{ height: 6, background: 'rgba(30,58,95,0.4)', borderRadius: 3, marginBottom: 6, overflow: 'hidden' }}><div style={{ width: '45%', height: '100%', background: '#00e6e6' }} /></div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#8b95a5', marginBottom: 4 }}><span>Fatigued &gt;21d</span><span>12</span></div>
              <div style={{ height: 6, background: 'rgba(30,58,95,0.4)', borderRadius: 3, overflow: 'hidden' }}><div style={{ width: '25%', height: '100%', background: '#f5c85d' }} /></div>
            </div>
          </div>
        </div>
      </div>

      {/* Toolbar */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
        <h2 style={{ margin: 0, fontSize: 22, fontWeight: 600, color: '#fff', letterSpacing: '-0.015em' }}>Creative library</h2>
        <div style={{ flex: 1 }} />
        <div style={{ display: 'flex', gap: 6 }}>
          {['All', 'Video', 'Image', 'Carousel', 'Reels'].map((v, i) => (
            <button key={v} className={`ma-chipbtn ${i === 0 ? 'on' : ''}`}>{v}</button>
          ))}
        </div>
        <button className="ma-chipbtn"><MAIcon name="arrow-up-down" size={11} />Rank: CPL</button>
        <button className="ma-btn ma-btn-primary" style={{ padding: '7px 12px' }}><MAIcon name="plus" size={12} />New creative</button>
      </div>

      {/* Grid */}
      <div className="ma-adgrid">
        {ads.map(a => <AdCreativeCard key={a.id} {...a} />)}
      </div>

      {/* Head-to-head */}
      <div className="ma-sec-head" style={{ marginTop: 28 }}>
        <h2>Head-to-head · A/B</h2>
        <div className="ma-sec-rule" />
        <p>Winner will be auto-scaled on Nov 2</p>
      </div>
      <HeadToHead />
    </div>
  );
}

function AdCreativeCard({ rank, title, format, placement, spend, impr, ctr, leads, cpl, status, isVideo, id }) {
  return (
    <div className="ma-adcreative">
      <div className="ma-adcreative-media">
        <MACreativeLarge seed={id} />
        <div className="ma-adcreative-badge">
          <span style={{ color: status === 'top' ? '#9ccc65' : status === 'warn' ? '#f5c85d' : '#b8c1cc' }}>#{rank}</span>
          · {placement.toUpperCase()}
        </div>
        {isVideo && <div className="ma-adcreative-play"><div><MAIcon name="play" size={18} color="#fff" /></div></div>}
      </div>
      <div className="ma-adcreative-body">
        <div className="ma-adcreative-title">{title}</div>
        <div style={{ fontSize: 10.5, color: '#8b95a5', marginBottom: 8 }}>{format}</div>
        <div className="ma-adcreative-stats">
          <div className="ma-adcreative-stat">CTR<b>{ctr}</b></div>
          <div className="ma-adcreative-stat">Leads<b>{leads}</b></div>
          <div className="ma-adcreative-stat">CPL<b style={{ color: status === 'top' ? '#9ccc65' : status === 'warn' ? '#ff8a8a' : '#fff' }}>{cpl}</b></div>
        </div>
      </div>
    </div>
  );
}

function MACreativeLarge({ seed = 1 }) {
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
  const gid = 'lcg-' + seed;
  return (
    <svg viewBox="0 0 200 250" preserveAspectRatio="xMidYMid slice">
      <defs>
        <linearGradient id={gid} x1="0" x2="1" y1="0" y2="1"><stop offset="0%" stopColor={p[0]} /><stop offset="50%" stopColor={p[1]} /><stop offset="100%" stopColor={p[2]} /></linearGradient>
      </defs>
      <rect width="200" height="250" fill={`url(#${gid})`} />
      <circle cx={40 + (seed % 4) * 30} cy={60 + (seed % 3) * 20} r={30 + (seed % 3) * 8} fill="#fff" opacity="0.15" />
      <circle cx={140 - (seed % 3) * 20} cy={180 - (seed % 2) * 20} r={50} fill="#fff" opacity="0.08" />
      <rect x={30} y={170} width={140} height={8} rx={3} fill="#fff" opacity="0.7" />
      <rect x={30} y={188} width={100} height={5} rx={2} fill="#fff" opacity="0.45" />
      <rect x={30} y={210} width={70} height={18} rx={4} fill="#0a0e14" opacity="0.75" />
      <text x={65} y={222} fill="#fff" fontSize="8" textAnchor="middle" fontFamily="Inter" fontWeight="600">Learn more</text>
    </svg>
  );
}

function FormatStacked() {
  const data = [
    { label: 'Reels · 9:16', v: 38, color: '#00e6e6' },
    { label: 'Feed · 1:1', v: 28, color: '#0080ff' },
    { label: 'Stories · 4:5', v: 18, color: '#a855f7' },
    { label: 'Carousel', v: 12, color: '#f5c85d' },
    { label: 'Image', v: 4, color: '#6B9D3E' },
  ];
  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ display: 'flex', height: 24, borderRadius: 6, overflow: 'hidden', marginBottom: 10 }}>
        {data.map(d => <div key={d.label} style={{ width: `${d.v}%`, background: d.color, opacity: 0.9 }} title={`${d.label} ${d.v}%`} />)}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6, fontSize: 11 }}>
        {data.map(d => (
          <div key={d.label} style={{ display: 'flex', justifyContent: 'space-between', color: '#b8c1cc' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><span style={{ width: 8, height: 8, background: d.color, borderRadius: 2 }} />{d.label}</span>
            <span className="ma-mono">{d.v}%</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function HeadToHead() {
  const variants = [
    { label: 'A', title: 'Testimonial · 30s · "You\'re not alone"', ctr: '4.82%', cpl: '$37.24', leads: 87, lift: '+41%', winner: true, seed: 2 },
    { label: 'B', title: 'Founder intro · 30s · "Healing starts here"', ctr: '2.94%', cpl: '$62.88', leads: 52, lift: 'baseline', winner: false, seed: 5 },
  ];
  return (
    <div className="ma-panel">
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        {variants.map(v => (
          <div key={v.label} style={{ padding: 16, border: `1px solid ${v.winner ? 'rgba(107,157,62,0.5)' : 'rgba(30,58,95,0.4)'}`, borderRadius: 14, background: v.winner ? 'linear-gradient(180deg, rgba(107,157,62,0.08), transparent)' : 'rgba(10,14,20,0.3)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                <div style={{ width: 34, height: 34, borderRadius: 10, background: v.winner ? 'linear-gradient(135deg, #6B9D3E, #9ccc65)' : 'rgba(30,58,95,0.5)', color: v.winner ? '#fff' : '#b8c1cc', display: 'grid', placeItems: 'center', fontWeight: 700, fontSize: 14 }}>{v.label}</div>
                <div>
                  <div style={{ fontSize: 13, color: '#fff', fontWeight: 500 }}>Variant {v.label}</div>
                  <div style={{ fontSize: 11, color: '#8b95a5' }}>{v.title}</div>
                </div>
              </div>
              {v.winner && <span className="ma-pill ma-pill-ok"><MAIcon name="trophy" size={10} />Winner</span>}
            </div>
            <div style={{ display: 'flex', gap: 14 }}>
              <div style={{ width: 100, aspectRatio: '9/16', borderRadius: 10, overflow: 'hidden' }}>
                <MACreativeLarge seed={v.seed} />
              </div>
              <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, alignContent: 'flex-start' }}>
                <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>CTR</div><div className="ma-mono" style={{ fontSize: 18, color: '#fff', fontWeight: 600 }}>{v.ctr}</div></div>
                <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>Leads</div><div className="ma-mono" style={{ fontSize: 18, color: '#fff', fontWeight: 600 }}>{v.leads}</div></div>
                <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>CPL</div><div className="ma-mono" style={{ fontSize: 18, color: v.winner ? '#9ccc65' : '#fff', fontWeight: 600 }}>{v.cpl}</div></div>
                <div><div style={{ fontSize: 10, color: '#8b95a5', letterSpacing: '0.08em', textTransform: 'uppercase' }}>vs. Baseline</div><div className="ma-mono" style={{ fontSize: 18, color: v.winner ? '#9ccc65' : '#b8c1cc', fontWeight: 600 }}>{v.lift}</div></div>
              </div>
            </div>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 16, padding: 12, background: 'rgba(0,230,230,0.06)', border: '1px solid rgba(0,230,230,0.22)', borderRadius: 12, display: 'flex', gap: 10, alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ fontSize: 12, color: '#b8c1cc', display: 'flex', gap: 10, alignItems: 'center' }}>
          <MAIcon name="zap" size={14} color="#00e6e6" />
          Statistical significance reached · 99% confidence · running 14 days
        </div>
        <button className="ma-btn ma-btn-primary" style={{ padding: '7px 12px' }}><MAIcon name="arrow-up-right" size={11} />Scale winner</button>
      </div>
    </div>
  );
}

Object.assign(window, { AdsTab });

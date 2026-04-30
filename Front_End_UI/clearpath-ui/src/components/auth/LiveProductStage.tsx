import { FONT, MOTION, useAuthPalette } from '../../lib/clarion-tokens';
import { useTheme } from '../../context/ThemeContext';
import { Icon } from './AuthPrimitives';

/* ============================================================
 * ClarionLabs Auth · Live Product Stage
 * ------------------------------------------------------------
 * Replaces the decorative orb with an ambient, redacted preview
 * of what's inside the product. Three layers, top to bottom:
 *
 *   1. BriefingCard  — the SPEND / VOICE / OPPORTUNITY pattern
 *      from Command Center, with names blurred and a fixed-seed
 *      trajectory chart so it doesn't jiggle on re-render.
 *   2. ModuleStrip   — Meta · Google · CRM · CTM · B.E.N. · Sync
 *      status pills with pulsing indicators.
 *   3. StageDemoCta  — promoted "See it live · no signup" pill.
 *
 * All numbers are realistic but anonymized. The shape of real
 * data is the hook — for prospects on registration, and for
 * returning users who get a glance at what's waiting inside.
 * ============================================================ */

interface TrajectoryChartProps {
  width?: number;
  height?: number;
  accent: string;
}

/* Trajectory chart — fixed-seed series, draws in on a 7s loop. */
function TrajectoryChart({ width = 478, height = 88, accent }: TrajectoryChartProps) {
  const { COLOR } = useAuthPalette();
  const series = [42, 38, 44, 41, 46, 52, 49, 55, 58, 54, 61, 65, 62, 68, 72, 69, 74, 78, 75, 81, 84, 80, 86, 90];
  const min = 30, max = 95;
  const stepX = width / (series.length - 1);
  const yFor = (v: number) => height - ((v - min) / (max - min)) * (height - 10) - 5;
  const path = series.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(i * stepX).toFixed(1)} ${yFor(v).toFixed(1)}`).join(' ');
  const fill = `${path} L ${width} ${height} L 0 ${height} Z`;
  const anomalies = [{ i: 6 }, { i: 14 }, { i: 19 }];
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} style={{ display: 'block' }}>
      <defs>
        <linearGradient id="auth-chart-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%"  stopColor={accent} stopOpacity="0.28" />
          <stop offset="100%" stopColor={accent} stopOpacity="0" />
        </linearGradient>
      </defs>
      {[0.25, 0.5, 0.75].map((p) => (
        <line key={p} x1="0" y1={height * p} x2={width} y2={height * p}
          stroke={COLOR.ink} strokeOpacity="0.08" strokeDasharray="2 4" />
      ))}
      <path d={fill} fill="url(#auth-chart-fill)" />
      <path d={path}
        fill="none" stroke={COLOR.ink} strokeOpacity="0.85"
        strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"
        strokeDasharray="320" pathLength={320}
        style={{ animation: `auth-line-draw ${MOTION.chartDraw}` }}
      />
      {anomalies.map((a) => (
        <g key={a.i}>
          <circle cx={a.i * stepX} cy={yFor(series[a.i])} r="6" fill={accent} fillOpacity="0.18" />
          <circle cx={a.i * stepX} cy={yFor(series[a.i])} r="2.5" fill={accent}
            style={{ animation: `auth-anomaly ${MOTION.anomaly}`, transformOrigin: `${a.i * stepX}px ${yFor(series[a.i])}px` }}
          />
        </g>
      ))}
      <circle cx={width - 1} cy={yFor(series[series.length - 1])} r="3.2" fill={accent} />
    </svg>
  );
}

interface BriefingCardProps {
  accent?: string;
  indicator?: string;
}

/* Briefing card — redacted Command Center insight pattern. */
function BriefingCard({ accent: accentProp, indicator: indicatorProp }: BriefingCardProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const accent = accentProp ?? ROLE.eyebrow;
  const indicator = indicatorProp ?? ROLE.indicator;
  // Skeleton shimmer alpha — invert polarity so it reads as a faint
  // dark blob on light card / faint light blob on dark card.
  const skeletonRgb = isDark ? '255,255,255' : '12,26,42';
  const blur = (w: number, h: number, mute: number = 0.20) => (
    <span style={{
      display: 'inline-block', width: w, height: h, borderRadius: 4,
      background: `rgba(${skeletonRgb},${mute})`,
      filter: 'blur(2px)', verticalAlign: 'middle',
    }} />
  );
  // Card shadow — use the design-system tokens which already flip per
  // theme via the .mode-light / .mode-dark cascade on body.
  const cardShadow = isDark
    ? '0 1px 2px rgba(0,0,0,0.30), 0 32px 64px -20px rgba(0,0,0,0.55)'
    : '0 1px 2px rgba(12,26,42,0.04), 0 32px 64px -20px rgba(12,26,42,0.18)';
  return (
    <div style={{
      width: '100%', maxWidth: 720,
      background: COLOR.cardBg,
      backdropFilter: 'blur(14px)', WebkitBackdropFilter: 'blur(14px)',
      border: `1px solid ${COLOR.cardBorder}`,
      borderRadius: 16,
      padding: '40px 28px 44px',
      boxShadow: cardShadow,
      animation: `auth-fade-in ${MOTION.fadeIn}`,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{
            width: 7, height: 7, borderRadius: '50%', background: indicator,
            boxShadow: `0 0 10px ${indicator}`,
            animation: `auth-pulse ${MOTION.pulse}`,
          }} />
          <span style={{
            fontFamily: FONT.mono, fontSize: 10, fontWeight: 700,
            letterSpacing: '0.22em', textTransform: 'uppercase', color: indicator,
          }}>Briefing · Live</span>
        </div>
        <span style={{
          fontFamily: FONT.mono, fontSize: 10, fontWeight: 600,
          letterSpacing: '0.18em', textTransform: 'uppercase', color: COLOR.inkMute,
        }}>09:42 · Today</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
        {blur(118, 12, 0.20)}
        <span style={{ fontSize: 11, color: COLOR.inkMute, fontWeight: 500 }}>· 9 sources live</span>
      </div>
      <div style={{
        fontFamily: FONT.sans, fontSize: 15, fontWeight: 600, letterSpacing: '-0.012em',
        color: COLOR.ink, lineHeight: 1.45, marginBottom: 14,
      }}>
        3 anomalies detected — {blur(64, 11, 0.22)} spend up&nbsp;
        <span style={{ color: accent }}>34%</span>, voice down&nbsp;
        <span style={{ color: accent }}>−18%</span>.
      </div>
      <div style={{ marginBottom: 26, marginLeft: -2, marginRight: -2, width: '100%' }}>
        <TrajectoryChart accent={accent} width={680} height={210} />
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
        {[
          { label: 'Spend',       val: '$48.2K', delta: '+34%' },
          { label: 'Voice',       val: '−18%',   delta: 'vs WoW' },
          { label: 'Opportunity', val: '+$12K',  delta: 'CPL ↓' },
        ].map((m) => (
          <div key={m.label} style={{
            border: `1px solid ${COLOR.hairline}`,
            background: COLOR.surface2,
            borderRadius: 10, padding: '8px 10px',
            display: 'flex', flexDirection: 'column', gap: 4,
          }}>
            <div style={{
              fontFamily: FONT.mono, fontSize: 9.5, fontWeight: 700,
              letterSpacing: '0.20em', textTransform: 'uppercase', color: COLOR.inkMute,
            }}>{m.label}</div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
              <span style={{ fontSize: 18, fontWeight: 700, color: COLOR.ink, letterSpacing: '-0.02em' }}>
                {m.val}
              </span>
              <span style={{ fontSize: 10, color: accent, fontWeight: 600 }}>{m.delta}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

interface ModuleStripProps {
  accent?: string;
  indicator?: string;
}

/* Module health strip — six channels, deterministic state. */
function ModuleStrip({ accent: accentProp, indicator: indicatorProp }: ModuleStripProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const accent = accentProp ?? ROLE.primaryCta;
  const indicator = indicatorProp ?? ROLE.indicator;
  // Frosted-glass panel — translucent white on light canvas, very
  // faint translucent light on dark canvas so it reads as a glass
  // tint rather than a forgotten light-mode element.
  const panelBg = isDark ? 'rgba(255,255,255,0.04)' : 'rgba(255,255,255,0.6)';
  const modules = [
    { name: 'Meta',   status: 'live', tone: indicator },
    { name: 'Google', status: 'live', tone: indicator },
    { name: 'CRM',    status: 'live', tone: indicator },
    { name: 'CTM',    status: 'sync', tone: accent },
    { name: 'B.E.N.', status: 'live', tone: indicator },
    { name: 'Sync',   status: 'live', tone: indicator },
  ];
  return (
    <div style={{
      display: 'flex', alignItems: 'stretch',
      border: `1px solid ${COLOR.hairline}`,
      borderRadius: 10, overflow: 'hidden',
      background: panelBg,
      backdropFilter: 'blur(10px)', WebkitBackdropFilter: 'blur(10px)',
      width: '100%', maxWidth: 720,
      animation: `auth-fade-in 800ms ease-out 120ms both`,
    }}>
      {modules.map((m, i) => (
        <div key={m.name} style={{
          flex: 1, padding: '18px 8px',
          borderRight: i < modules.length - 1 ? `1px solid ${COLOR.hairline}` : 'none',
          display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 9,
        }}>
          <span style={{
            width: 6, height: 6, borderRadius: '50%', background: m.tone,
            boxShadow: `0 0 8px ${m.tone}`,
            animation: m.status === 'sync'
              ? `auth-spark ${MOTION.statusFast}`
              : `auth-pulse ${MOTION.statusSlow}`,
            animationDelay: `${i * 0.18}s`,
          }} />
          <span style={{
            fontFamily: FONT.mono, fontSize: 9, fontWeight: 700,
            letterSpacing: '0.18em', textTransform: 'uppercase',
            color: COLOR.ink, opacity: 0.85,
          }}>{m.name}</span>
        </div>
      ))}
    </div>
  );
}

interface StageDemoCtaProps {
  accent?: string;
  onClick?: () => void;
}

/* Promoted demo CTA — pill, lives at the foot of the stage. */
function StageDemoCta({ accent: accentProp, onClick }: StageDemoCtaProps) {
  const { COLOR, ROLE } = useAuthPalette();
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const accent = accentProp ?? ROLE.primaryCta;
  const inkOnAccent = accent === COLOR.rose ? COLOR.inkOnRose : COLOR.inkOnTeal;
  // Same frosted-glass treatment as ModuleStrip — flips polarity per
  // theme so it doesn't render as a chunk of white sitting on dark.
  const pillBg = isDark ? 'rgba(255,255,255,0.05)' : 'rgba(255,255,255,0.7)';
  return (
    <a href="#" onClick={(e) => { e.preventDefault(); onClick && onClick(); }} style={{
      display: 'inline-flex', alignItems: 'center', gap: 12,
      padding: '10px 14px 10px 12px',
      background: pillBg,
      border: `1px solid ${COLOR.divider}`,
      borderRadius: 999, textDecoration: 'none',
      color: COLOR.ink, fontFamily: FONT.sans,
      backdropFilter: 'blur(8px)', WebkitBackdropFilter: 'blur(8px)',
      transition: '160ms ease', width: 'fit-content',
    }}>
      <span style={{
        width: 26, height: 26, borderRadius: '50%', background: accent,
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        color: inkOnAccent, flexShrink: 0,
      }}>
        <Icon name="play" size={13} color={inkOnAccent} />
      </span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
        <span style={{ fontSize: 13, fontWeight: 600, letterSpacing: '-0.005em' }}>See it live</span>
        <span style={{ fontSize: 10.5, fontWeight: 500, color: COLOR.inkMute, letterSpacing: '0.04em' }}>
          Walk the dashboard · no signup
        </span>
      </span>
      <span style={{ marginLeft: 4, color: COLOR.inkMute, display: 'inline-flex' }}>
        <Icon name="arrow-right" size={14} color={COLOR.inkMute} />
      </span>
    </a>
  );
}

export interface LiveProductStageProps {
  accent?: string;
  indicator?: string;
  showDemo?: boolean;
  onDemoClick?: () => void;
}

export function LiveProductStage({
  accent: accentProp,
  indicator: indicatorProp,
  showDemo = true,
  onDemoClick,
}: LiveProductStageProps) {
  const { ROLE } = useAuthPalette();
  const accent = accentProp ?? ROLE.eyebrow;
  const indicator = indicatorProp ?? ROLE.indicator;
  return (
    <div style={{
      position: 'relative', zIndex: 1, width: '100%',
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', gap: 18,
      paddingTop: 12, paddingBottom: 12,
    }}>
      <BriefingCard accent={accent} indicator={indicator} />
      <ModuleStrip accent={accent} indicator={indicator} />
      {showDemo ? <StageDemoCta accent={ROLE.primaryCta} onClick={onDemoClick} /> : null}
    </div>
  );
}

export { BriefingCard, ModuleStrip, StageDemoCta, TrajectoryChart };
export default LiveProductStage;

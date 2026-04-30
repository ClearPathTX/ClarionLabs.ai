/* ============================================================
 * ClarionLabs · Design Tokens (TypeScript)
 * ------------------------------------------------------------
 * The single source of truth for design values consumed by
 * React components. Mirrors the contract from
 * `clarion-design-system/tokens/tokens.json` and
 * `auth-redesign/src/tokens.js` so the auth surface and the
 * brand mark components share one type-checked module.
 *
 * Theme is owned by ThemeContext — auth pages call
 * useAuthPalette() to pick the matching COLOR/ROLE palette
 * for the user's chosen theme.
 * ============================================================ */
import { useTheme } from '../context/ThemeContext';

/* ------------------------------------------------------------
 * Colors — split by mode. Most consumers use COLOR (dark).
 * ------------------------------------------------------------ */
export const COLOR_DARK = {
  // Brand accents
  teal: '#00c3b4',
  rose: '#ff4789',

  // Surfaces
  canvas:    '#0a1628',
  surface:   '#111f33',
  surface2:  '#18293f',
  surface3:  '#1f3250',

  // Auth-specific surface tokens
  stageGrad:  'linear-gradient(160deg, #0a1628 0%, #0d1d35 50%, #0a1628 100%)',
  inputBg:    'rgba(255,255,255,0.04)',
  cardBg:     'rgba(13,28,52,0.62)',
  cardBorder: 'rgba(255,255,255,0.10)',

  // Ink / text
  ink:     '#ffffff',
  inkSoft: 'rgba(240,246,255,0.72)',
  inkMute: 'rgba(240,246,255,0.42)',

  // Lines
  hairline: 'rgba(255,255,255,0.10)',
  divider:  'rgba(255,255,255,0.16)',

  // Computed contrast — text color on top of accents
  inkOnTeal: '#00302c',
  inkOnRose: '#ffffff',
} as const;

export const COLOR_LIGHT = {
  teal: '#00c3b4',
  rose: '#e01766',

  canvas:    '#e8f1f6',
  surface:   '#ffffff',
  surface2:  '#f2f7fb',
  surface3:  '#dde7ef',

  stageGrad:  'linear-gradient(160deg, #e8f1f6 0%, #ffffff 50%, #e8f1f6 100%)',
  inputBg:    'rgba(12,26,42,0.04)',
  cardBg:     'rgba(255,255,255,0.78)',
  cardBorder: 'rgba(12,26,42,0.10)',

  ink:     '#0c1a2a',
  inkSoft: 'rgba(12,26,42,0.68)',
  inkMute: 'rgba(12,26,42,0.40)',

  hairline: 'rgba(12,26,42,0.08)',
  divider:  'rgba(12,26,42,0.14)',

  inkOnTeal: '#00302c',
  inkOnRose: '#ffffff',
} as const;

/* Default export — the values used by components today.
 * Dark mode is still the global default for non-auth surfaces. */
export const COLOR = COLOR_DARK;

/* Auth-surface palette aliases. Kept for backwards-compat on any
 * lingering imports — new code should call useAuthPalette() instead
 * so the auth pages flip with the user's chosen theme. */
export const COLOR_AUTH = COLOR_LIGHT;

/* ------------------------------------------------------------
 * Roles — semantic accent assignments. Components reference
 * roles, not raw colors. If we ever flip the mix scheme, we
 * change this object only.
 *
 * Typed as `string` (not the narrow literal) so consumers can
 * compare `ROLE.x === COLOR.rose` without TS narrowing the
 * conditional to `false`. The runtime values are still the
 * locked accents below.
 * ------------------------------------------------------------ */
export const ROLE: {
  logo: string;
  primaryCta: string;
  eyebrow: string;
  link: string;
  focus: string;
  indicator: string;
} = {
  logo:       COLOR.rose, // rose
  primaryCta: COLOR.teal, // teal
  eyebrow:    COLOR.teal, // teal
  link:       COLOR.teal, // teal
  focus:      COLOR.teal, // teal
  indicator:  COLOR.teal, // teal — module status dots, briefing pulse
};

/* Auth-surface role palette. Same semantic mapping as ROLE, but the
 * accents come from COLOR_LIGHT so they hit AAA contrast on the light
 * canvas (brand teal #00c3b4, deeper rose #e01766). Mirrored as
 * ROLE_DARK for the dark theme. The useAuthPalette() hook below
 * picks between these based on the current theme. */
export const ROLE_AUTH_LIGHT: {
  logo: string;
  primaryCta: string;
  eyebrow: string;
  link: string;
  focus: string;
  indicator: string;
} = {
  logo:       COLOR_LIGHT.rose,
  primaryCta: COLOR_LIGHT.teal,
  eyebrow:    COLOR_LIGHT.teal,
  link:       COLOR_LIGHT.teal,
  focus:      COLOR_LIGHT.teal,
  indicator:  COLOR_LIGHT.teal,
};

export const ROLE_AUTH_DARK: typeof ROLE_AUTH_LIGHT = {
  logo:       COLOR_DARK.rose,
  primaryCta: COLOR_DARK.teal,
  eyebrow:    COLOR_DARK.teal,
  link:       COLOR_DARK.teal,
  focus:      COLOR_DARK.teal,
  indicator:  COLOR_DARK.teal,
};

/* Backwards-compat alias — prefer useAuthPalette() in new code. */
export const ROLE_AUTH = ROLE_AUTH_LIGHT;

/* ------------------------------------------------------------
 * Fonts
 * ------------------------------------------------------------ */
export const FONT = {
  display: "'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif",
  body:    "'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif",
  sans:    "'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif",
  mono:    "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace",
} as const;

/* ------------------------------------------------------------
 * Type ramp — auth surface tokens (matches auth-redesign exactly).
 * The full design-system ramp (display, h1..h3, body, mono,
 * eyebrow) is also exposed for non-auth consumers.
 * ------------------------------------------------------------ */
export const TYPE = {
  // Auth-locked specs
  h1:        { size: 38, weight: 700, tracking: '-0.03em',  leading: 1.05 },
  h1Compact: { size: 36, weight: 700, tracking: '-0.03em',  leading: 1.05 },
  h1Step2:   { size: 32, weight: 700, tracking: '-0.03em',  leading: 1.08 },
  body:      { size: 15, weight: 400, tracking: 'normal',   leading: 1.5  },
  bodySm:    { size: 14, weight: 400, tracking: 'normal',   leading: 1.5  },
  label:     { size: 12, weight: 600, tracking: '0.02em',   leading: 1.2  },
  eyebrow:   { size: 10.5, weight: 700, tracking: '0.22em', leading: 1.2 },
  micro:     { size: 11, weight: 500, tracking: 'normal',   leading: 1.5  },
  mono:      { size: 10, weight: 700, tracking: '0.20em',   leading: 1.2  },

  // Full design-system ramp (display surface, marketing, dashboards)
  display:   { size: 88, weight: 700, tracking: '-0.04em',  leading: 1.05 },
  h2:        { size: 36, weight: 600, tracking: '-0.02em',  leading: 1.15 },
  h3:        { size: 24, weight: 600, tracking: '-0.015em', leading: 1.25 },
  bodyLarge: { size: 20, weight: 400, tracking: '-0.01em',  leading: 1.5  },
  small:     { size: 13, weight: 400, tracking: 'normal',   leading: 1.4  },
} as const;

/* ------------------------------------------------------------
 * Radii (pixel values; CSS consumers use --r-* custom props)
 * ------------------------------------------------------------ */
export const RADIUS = {
  sm:   6,
  md:   10,
  lg:   14,
  xl:   16,
  card: 20,
  pill: 999,
} as const;

/* ------------------------------------------------------------
 * Spacing scale (4px base) — matches --sp-* tokens.
 * ------------------------------------------------------------ */
export const SPACING = {
  1:   4,
  2:   8,
  3:  12,
  4:  16,
  5:  20,
  6:  24,
  7:  32,
  8:  40,
  9:  48,
  10: 64,
  11: 80,
  12: 120,
} as const;

/* ------------------------------------------------------------
 * Layout — locked auth split-screen geometry.
 * Below 1100px wide the AuthFrame drops the LEFT stage and
 * renders the form pane only at full width.
 * ------------------------------------------------------------ */
export const LAYOUT = {
  width:        1280,
  heightShort:  820,    // sign-in, password-reset
  heightTall:   920,    // sign-up step 1 + step 2
  splitColumns: '1.05fr 0.95fr',
  framePad:     40,
  formPadX:     56,
  // Breakpoint below which the stage drops out entirely.
  splitMinWidth: 1100,
} as const;

/* ------------------------------------------------------------
 * Motion — durations + easings.
 * ------------------------------------------------------------ */
export const MOTION = {
  pulse:        '2.4s ease-in-out infinite',
  chartDraw:    '7s ease-in-out infinite',
  anomaly:      '4.4s ease-in-out infinite',
  statusFast:   '1.6s ease-in-out infinite',
  statusSlow:   '2.6s ease-in-out infinite',
  fadeIn:       '700ms ease-out both',
  // Design-system primitives (clarion ease + spring)
  ease:       'cubic-bezier(0.2, 0.8, 0.2, 1)',
  easeSpring: 'cubic-bezier(0.34, 1.56, 0.64, 1)',
  durFast:    '150ms',
  durMode:    '240ms',
  durEnter:   '600ms',
  durBuild:   '900ms',
} as const;

/* ------------------------------------------------------------
 * Shadows — pulled from clarion-tokens.css. Apply via style
 * prop or use the matching --shadow-* CSS var on a class.
 * ------------------------------------------------------------ */
export const SHADOW_DARK = {
  sm: '0 4px 12px rgba(0, 0, 0, 0.25)',
  md: '0 12px 36px rgba(0, 0, 0, 0.35)',
  lg: '0 24px 72px rgba(0, 0, 0, 0.45)',
} as const;

export const SHADOW_LIGHT = {
  sm: '0 4px 12px rgba(12, 26, 42, 0.06)',
  md: '0 12px 36px rgba(12, 26, 42, 0.10)',
  lg: '0 24px 72px rgba(12, 26, 42, 0.14)',
} as const;

export const SHADOW = SHADOW_DARK;

/* ------------------------------------------------------------
 * Combined default export for ergonomic imports.
 * ------------------------------------------------------------ */
export const tokens = {
  color: COLOR,
  colorDark: COLOR_DARK,
  colorLight: COLOR_LIGHT,
  role: ROLE,
  font: FONT,
  type: TYPE,
  radius: RADIUS,
  spacing: SPACING,
  layout: LAYOUT,
  motion: MOTION,
  shadow: SHADOW,
} as const;

export default tokens;

/* ------------------------------------------------------------
 * useAuthPalette — pick the right COLOR/ROLE pair for the
 * current theme. Auth components used to import COLOR_AUTH
 * (light-only) statically; this hook returns the same shape
 * but flips with ThemeContext so the auth pages honor the
 * user's saved theme.
 *
 * Usage:
 *   const { COLOR, ROLE } = useAuthPalette();
 *   // ... style={{ color: COLOR.ink }}, etc.
 * ------------------------------------------------------------ */
export interface AuthPalette {
  COLOR: typeof COLOR_LIGHT | typeof COLOR_DARK;
  ROLE: typeof ROLE_AUTH_LIGHT | typeof ROLE_AUTH_DARK;
}

const PALETTE_LIGHT: AuthPalette = { COLOR: COLOR_LIGHT, ROLE: ROLE_AUTH_LIGHT };
const PALETTE_DARK:  AuthPalette = { COLOR: COLOR_DARK,  ROLE: ROLE_AUTH_DARK  };

export function useAuthPalette(): AuthPalette {
  const { theme } = useTheme();
  return theme === 'dark' ? PALETTE_DARK : PALETTE_LIGHT;
}

import type { ReactNode } from 'react'

export type IconName =
  | 'user' | 'link' | 'shuffle' | 'activity' | 'users' | 'user_group'
  | 'card' | 'shield' | 'settings' | 'cog' | 'chevron' | 'chevron_r' | 'chevron_l' | 'chevron_d'
  | 'check' | 'x' | 'plus' | 'search' | 'refresh' | 'trash' | 'alert' | 'info'
  | 'sparkle' | 'bolt' | 'save' | 'tag' | 'megaphone' | 'funnel' | 'database'
  | 'bars' | 'download' | 'bucket' | 'target' | 'eye' | 'briefcase' | 'arrow_back'
  | 'arrow_right' | 'arrow_down' | 'branch' | 'grip' | 'crown' | 'mail' | 'sun' | 'moon'

const PATHS: Record<IconName, ReactNode> = {
  user: <><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-7 8-7s8 3 8 7"/></>,
  link: <><path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1"/><path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/></>,
  shuffle: <><path d="M4 7h4l8 10h4"/><path d="M20 17l-2 2 2 2"/><path d="M20 7l-2 2 2 2"/><path d="M4 17h4l3-4"/></>,
  activity: <><path d="M3 12h4l3-8 4 16 3-8h4"/></>,
  users: <><circle cx="9" cy="8" r="4"/><path d="M3 21c0-4 3-7 6-7s6 3 6 7"/><path d="M16 4a4 4 0 0 1 0 8"/><path d="M22 21c0-3-2-5-5-6"/></>,
  user_group: <><circle cx="12" cy="8" r="3"/><circle cx="5" cy="11" r="2"/><circle cx="19" cy="11" r="2"/><path d="M7 21c0-3 2-5 5-5s5 2 5 5"/></>,
  card: <><rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 11h18"/><path d="M7 16h4"/></>,
  shield: <><path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6l-8-3z"/></>,
  settings: <><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/></>,
  cog: <><path d="M12 2v3M12 19v3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2M2 12h3M19 12h3"/><circle cx="12" cy="12" r="4"/></>,
  chevron: <path d="M6 9l6 6 6-6"/>,
  chevron_r: <path d="M9 6l6 6-6 6"/>,
  chevron_l: <path d="M15 6l-6 6 6 6"/>,
  chevron_d: <path d="M19 9l-7 7-7-7"/>,
  check: <path d="M5 12l5 5 9-11"/>,
  x: <path d="M6 6l12 12M18 6 6 18"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-3-3"/></>,
  refresh: <path d="M21 8V3l-3.5 3.5A9 9 0 1 0 21 12"/>,
  trash: <><path d="M3 6h18"/><path d="M5 6v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></>,
  alert: <><path d="M12 9v4M12 17h.01"/><path d="m21 18-9-15-9 15h18z"/></>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 8h.01M11 12h1v4h1"/></>,
  sparkle: <><path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6L12 3z"/><path d="M19 14l.8 2.2L22 17l-2.2.8L19 20l-.8-2.2L16 17l2.2-.8L19 14z"/></>,
  bolt: <path d="M13 2 4 14h7l-2 8 9-12h-7l2-8z"/>,
  save: <><path d="M5 3h11l4 4v14H5z"/><path d="M9 3v6h6V3M9 21v-7h6v7"/></>,
  tag: <><path d="M20 12 12 4H4v8l8 8 8-8z"/><circle cx="8" cy="8" r="1.5"/></>,
  megaphone: <path d="M3 11v2a2 2 0 0 0 2 2h2v4l3-2v-2h2l8 4V5l-8 4H5a2 2 0 0 0-2 2z"/>,
  funnel: <path d="M3 4h18l-7 9v6l-4 2v-8L3 4z"/>,
  database: <><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/></>,
  bars: <path d="M4 20V10M10 20V4M16 20v-8M22 20v-4"/>,
  download: <><path d="M12 4v12M6 12l6 6 6-6"/><path d="M4 20h16"/></>,
  bucket: <><path d="M4 7h16l-2 12H6L4 7z"/><path d="M8 7c0-2 2-4 4-4s4 2 4 4"/></>,
  target: <><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/></>,
  eye: <><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></>,
  briefcase: <><rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18"/></>,
  arrow_back: <path d="M19 12H5M12 19l-7-7 7-7"/>,
  arrow_right: <path d="M5 12h14M13 5l7 7-7 7"/>,
  arrow_down: <path d="M12 5v14M5 13l7 7 7-7"/>,
  branch: <><circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="6" r="2"/><path d="M6 8v8"/><path d="M18 8v2a4 4 0 0 1-4 4H6"/></>,
  grip: <><circle cx="9" cy="6" r="1.5"/><circle cx="15" cy="6" r="1.5"/><circle cx="9" cy="12" r="1.5"/><circle cx="15" cy="12" r="1.5"/><circle cx="9" cy="18" r="1.5"/><circle cx="15" cy="18" r="1.5"/></>,
  crown: <path d="M3 8l4 4 5-8 5 8 4-4-2 12H5L3 8z"/>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></>,
  sun: <><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42M17.66 17.66l1.42 1.42M2 12h2M20 12h2M4.93 19.07l1.42-1.42M17.66 6.34l1.42-1.42"/></>,
  moon: <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>,
}

interface IconProps {
  name: IconName
  size?: number
  className?: string
}

/**
 * Inline-SVG icon set ported from the Settings redesign handoff.
 * Uses currentColor — colorize via parent `color` or className.
 */
export function Icon({ name, size = 18, className }: IconProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {PATHS[name]}
    </svg>
  )
}

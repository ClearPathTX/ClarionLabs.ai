/**
 * B.E.N. icon set — lucide-style, 24×24 viewBox, 1.75 stroke.
 * Inherits color from `currentColor`. Drop-in alongside lucide-react.
 */

import type { ReactNode } from 'react'

interface IconProps {
  d: ReactNode
  size?: number
  fill?: string
  sw?: number
}

const Icon = ({ d, size = 16, fill = 'none', sw = 1.75 }: IconProps) => (
  <svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill={fill}
    stroke="currentColor"
    strokeWidth={sw}
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    {d}
  </svg>
)

export const I = {
  search:   <Icon d={<><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>} />,
  plus:     <Icon d={<path d="M12 5v14M5 12h14" />} />,
  layers:   <Icon d={<><path d="m12 2 9 5-9 5-9-5 9-5z" /><path d="m3 12 9 5 9-5" /><path d="m3 17 9 5 9-5" /></>} />,
  bolt:     <Icon d={<path d="M13 2 3 14h8l-1 8 10-12h-8l1-8z" />} />,
  search2:  <Icon d={<><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></>} />,
  filter:   <Icon d={<path d="M3 5h18l-7 9v6l-4-2v-4z" />} />,
  sort:     <Icon d={<><path d="M3 6h18M6 12h12M10 18h4" /></>} />,
  refresh:  <Icon d={<><path d="M3 12a9 9 0 0 1 15.3-6.3L21 8" /><path d="M21 3v5h-5" /><path d="M21 12a9 9 0 0 1-15.3 6.3L3 16" /><path d="M3 21v-5h5" /></>} />,
  download: <Icon d={<><path d="M12 3v12" /><path d="m7 10 5 5 5-5" /><path d="M5 21h14" /></>} />,
  more:     <Icon d={<><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></>} />,
  chevR:    <Icon d={<path d="m9 6 6 6-6 6" />} />,
  chevL:    <Icon d={<path d="m15 6-6 6 6 6" />} />,
  chevD:    <Icon d={<path d="m6 9 6 6 6-6" />} />,
  bell:     <Icon d={<><path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" /></>} />,
  shield:   <Icon d={<path d="M12 3 4 6v6c0 5 3.5 8.5 8 9 4.5-.5 8-4 8-9V6z" />} />,
  users:    <Icon d={<><circle cx="9" cy="8" r="4" /><path d="M3 21v-1a6 6 0 0 1 12 0v1" /><path d="M16 4a4 4 0 0 1 0 8" /><path d="M22 21v-1a6 6 0 0 0-4-5.6" /></>} />,
  file:     <Icon d={<><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" /></>} />,
  edit:     <Icon d={<><path d="M11 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-6" /><path d="m18.5 2.5 3 3L11 16H8v-3z" /></>} />,
  eye:      <Icon d={<><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7z" /><circle cx="12" cy="12" r="3" /></>} />,
  chart:    <Icon d={<><path d="M3 3v18h18" /><path d="M7 14l4-4 3 3 5-7" /></>} />,
  list:     <Icon d={<><path d="M8 6h13M8 12h13M8 18h13" /><circle cx="3.5" cy="6" r="1" /><circle cx="3.5" cy="12" r="1" /><circle cx="3.5" cy="18" r="1" /></>} />,
}

import {
  Aperture, ArrowDownRight, ArrowRight, ArrowUp, ArrowUpRight,
  Activity, AlertOctagon, BarChart3, Bell, Camera, Check, Clock, FileText,
  LayoutGrid, List, MapPin, MessageSquare, Moon, Pause, PhoneCall, PhoneOff,
  RefreshCw, Search, Send, ShieldAlert, ShieldCheck, Sparkles, Sun, Target,
  TrendingUp, Users, X,
  type LucideIcon,
} from 'lucide-react'

/* ============================================================
 * McIcon — string-name → lucide component shim
 * ------------------------------------------------------------
 * The mission-control prototype passes lucide icon names as
 * strings. lucide-react ships them as named exports, so we
 * map by name. Unknown names fall back to a generic dot.
 * ============================================================ */

const ICON_MAP: Record<string, LucideIcon> = {
  'aperture': Aperture,
  'activity': Activity,
  'alert-octagon': AlertOctagon,
  'arrow-down-right': ArrowDownRight,
  'arrow-right': ArrowRight,
  'arrow-up': ArrowUp,
  'arrow-up-right': ArrowUpRight,
  'bar-chart-3': BarChart3,
  'bell': Bell,
  'camera': Camera,
  'check': Check,
  'clock': Clock,
  'file-text': FileText,
  'layout-grid': LayoutGrid,
  'list': List,
  'map-pin': MapPin,
  'message-square': MessageSquare,
  'moon': Moon,
  'pause': Pause,
  'phone-call': PhoneCall,
  'phone-off': PhoneOff,
  'refresh-cw': RefreshCw,
  'search': Search,
  'send': Send,
  'shield-alert': ShieldAlert,
  'shield-check': ShieldCheck,
  'sparkles': Sparkles,
  'sun': Sun,
  'target': Target,
  'trending-up': TrendingUp,
  'users': Users,
  'x': X,
}

export interface McIconProps {
  name: string
  className?: string
  size?: number
  style?: React.CSSProperties
}

export function McIcon({ name, className, size = 16, style }: McIconProps) {
  const Cmp = ICON_MAP[name]
  if (!Cmp) {
    return (
      <span
        aria-hidden
        style={{
          display: 'inline-block',
          width: size,
          height: size,
          borderRadius: '50%',
          background: 'currentColor',
          opacity: 0.4,
          ...style,
        }}
        className={className}
      />
    )
  }
  return <Cmp className={className} size={size} style={style} aria-hidden />
}

export default McIcon

import {
  Aperture, ArrowDownRight, ArrowRight, ArrowUp, ArrowUpRight,
  Activity, AlertOctagon, AlertTriangle, BarChart3, Bell, Camera,
  Check, CheckSquare, ChevronRight, Clock,
  Database, DollarSign, Feather, FileText, Globe, Headphones, HeartPulse, Info,
  LayoutGrid, List, MapPin, Megaphone, Menu, MessageCircle, MessageSquare, MessagesSquare,
  Mic, Moon, Pause, PhoneCall, PhoneOff, PlusCircle,
  RefreshCw, Search, Send, Shield, ShieldAlert, ShieldCheck, Sparkles,
  Sun, Target, TrendingDown, TrendingUp, Users, Video, X,
  type LucideIcon,
} from 'lucide-react'
import { BENMark } from '../brand/BENMark'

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
  'alert-triangle': AlertTriangle,
  'arrow-down-right': ArrowDownRight,
  'arrow-right': ArrowRight,
  'arrow-up': ArrowUp,
  'arrow-up-right': ArrowUpRight,
  'bar-chart-3': BarChart3,
  'bell': Bell,
  'camera': Camera,
  'check': Check,
  'check-square': CheckSquare,
  'chevron-right': ChevronRight,
  'clock': Clock,
  'database': Database,
  'dollar-sign': DollarSign,
  'feather': Feather,
  'file-text': FileText,
  'globe': Globe,
  'headphones': Headphones,
  'heart-pulse': HeartPulse,
  'info': Info,
  'layout-grid': LayoutGrid,
  'list': List,
  'map-pin': MapPin,
  'megaphone': Megaphone,
  'menu': Menu,
  'message-circle': MessageCircle,
  'message-square': MessageSquare,
  'messages-square': MessagesSquare,
  'mic': Mic,
  'moon': Moon,
  'pause': Pause,
  'phone-call': PhoneCall,
  'phone-off': PhoneOff,
  'plus-circle': PlusCircle,
  'refresh-cw': RefreshCw,
  'search': Search,
  'send': Send,
  'shield': Shield,
  'shield-alert': ShieldAlert,
  'shield-check': ShieldCheck,
  'sparkles': Sparkles,
  'sun': Sun,
  'target': Target,
  'trending-down': TrendingDown,
  'trending-up': TrendingUp,
  'users': Users,
  'video': Video,
  'x': X,
}

export interface McIconProps {
  name: string
  className?: string
  size?: number
  style?: React.CSSProperties
}

export function McIcon({ name, className, size = 16, style }: McIconProps) {
  // Custom brand marks that aren't Lucide icons
  if (name === 'ben-mark') {
    return <span className={className} style={style}><BENMark size={size} /></span>
  }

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

import type { LucideIcon } from 'lucide-react'
import {
  Database,
  BarChart3,
  FileText,
  Megaphone,
  Users,
  MessagesSquare,
  Search,
  CheckSquare,
  Globe,
  Video,
  Facebook,
  Shield,
  Phone,
  Activity,
  Send,
  RefreshCw,
  Brain,
  TrendingUp,
  Sparkles,
  Webhook,
  Calendar,
} from 'lucide-react'
import { authApi } from '../services/authApi'

export interface Module {
  id: string
  title: string
  description: string
  icon: LucideIcon
  path: string
  gradient: string
  requiresAdmin?: boolean
  repAccessible?: boolean
  repAdminAccessible?: boolean
  /** When true, SaaS users with the "rep" role can see this module. */
  saasRepAccessible?: boolean
}

export interface ModuleCategory {
  label: string
  color: string
  modules: Module[]
}

export type ModuleCategoryKey = 'analytics' | 'content' | 'productivity'

export const moduleCategories: Record<ModuleCategoryKey, ModuleCategory> = {
  // NOTE: AI Intelligence section removed from the dashboard surface — Clarion
  // is accessed via the hero AI asker and the brand mark in the header. The
  // /analyst route still exists for direct navigation.
  analytics: {
    label: 'Analytics & Data',
    color: 'green',
    modules: [
      {
        id: 'crm',
        title: 'CRM',
        description: 'Prospects & call tracking',
        icon: Users,
        path: '/crm',
        gradient: 'from-pink-500 to-rose-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'database',
        title: 'Database',
        description: 'Explore & query data',
        icon: Database,
        path: '/database',
        gradient: 'from-blue-500 to-indigo-600',
        requiresAdmin: true,
      },
      {
        id: 'meta-dashboard',
        title: 'Meta Ads',
        description: 'Facebook & Instagram analytics',
        icon: Facebook,
        path: '/meta-dashboard',
        gradient: 'from-blue-600 to-indigo-700',
        requiresAdmin: true,
      },
      {
        id: 'meta-ctm',
        title: 'Meta → CTM',
        description: 'Prospect forwarding configuration & monitoring',
        icon: Webhook,
        path: '/meta-ctm',
        gradient: 'from-blue-500 to-cyan-600',
        requiresAdmin: true,
      },
      {
        id: 'googleads',
        title: 'Google Ads',
        description: 'Search + PMax performance',
        icon: Megaphone,
        path: '/google-ads-dashboard',
        gradient: 'from-orange-500 to-amber-500',
        requiresAdmin: true,
      },
      {
        id: 'ctm-dashboard',
        title: 'CTM Dashboard',
        description: 'Call tracking metrics & analytics',
        icon: Phone,
        path: '/ctm-dashboard',
        gradient: 'from-cyan-500 to-teal-600',
        requiresAdmin: false,
      },
      {
        id: 'synth-report',
        title: 'SynthReport',
        description: 'Unified performance dashboard',
        icon: TrendingUp,
        path: '/synth-report',
        gradient: 'from-violet-500 to-purple-700',
        requiresAdmin: false,
      },
      {
        id: 'pulse',
        title: 'Pulse',
        description: 'Daily briefings + 30d/7d insights & actions',
        icon: Sparkles,
        path: '/pulse',
        gradient: 'from-rose-500 to-fuchsia-600',
        requiresAdmin: false,
      },
      {
        id: 'sync-monitor',
        title: 'Sync Monitor',
        description: 'Cross-org sync health',
        icon: RefreshCw,
        path: '/sync-monitor',
        gradient: 'from-purple-500 to-pink-600',
        requiresAdmin: true,
      },
    ],
  },
  content: {
    label: 'Content & Marketing',
    color: 'purple',
    modules: [
      {
        id: 'blogpost',
        title: 'Blog Writer',
        description: 'AI content generation',
        icon: FileText,
        path: '/blogpost',
        gradient: 'from-purple-500 to-fuchsia-600',
        requiresAdmin: true,
      },
      {
        id: 'prospector',
        title: 'Prospector',
        description: 'Find business prospects',
        icon: Search,
        path: '/prospector',
        gradient: 'from-teal-500 to-cyan-600',
        requiresAdmin: true,
      },
      {
        id: 'media-generator',
        title: 'Media Generator',
        description: 'AI-powered ad creatives',
        icon: Video,
        path: '/media-generator',
        gradient: 'from-rose-500 to-pink-600',
        requiresAdmin: true,
      },
      {
        // The /googleads route hosts <GoogleAdsGenerator /> — an AI tool
        // that drafts Google Ads copy. Originally mis-categorized as
        // the Google Ads analytics dashboard; relocated here in v2.3a.
        id: 'ads-generator',
        title: 'Ads Generator',
        description: 'AI-drafted Google Ads copy',
        icon: Megaphone,
        path: '/googleads',
        gradient: 'from-orange-500 to-amber-500',
        requiresAdmin: true,
      },
    ],
  },
  productivity: {
    label: 'Productivity',
    color: 'amber',
    modules: [
      {
        id: 'ben',
        title: 'B.E.N.',
        description: 'Benefits Eligibility Navigator',
        icon: Shield,
        path: '/ben',
        gradient: 'from-green-500 to-emerald-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'tasks',
        title: 'Tasks',
        description: 'Team task management',
        icon: CheckSquare,
        path: '/tasks',
        gradient: 'from-amber-500 to-orange-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'schedule',
        title: 'Schedule',
        description: 'Shifts & slot self-claim',
        icon: Calendar,
        path: '/schedule',
        gradient: 'from-blue-500 to-indigo-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'messages',
        title: 'Messages',
        description: 'Team chat & DMs',
        icon: MessagesSquare,
        path: '/messages',
        gradient: 'from-violet-500 to-purple-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'website-builder',
        title: 'Sites',
        description: 'Build & deploy websites',
        icon: Globe,
        path: '/website-builder',
        gradient: 'from-lime-500 to-green-600',
        requiresAdmin: true,
      },
      {
        id: 'auto-dialer',
        title: 'Power Dialer',
        description: 'Continuous auto-dial system',
        icon: Phone,
        path: '/auto-dialer',
        gradient: 'from-orange-500 to-red-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'live-calls',
        title: 'Live Calls',
        description: 'Listen in & coach reps in real time',
        icon: Phone,
        path: '/live-calls',
        gradient: 'from-rose-500 to-orange-500',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'live-coach',
        title: 'Live Call Coach',
        description: 'Real-time AI coaching during calls',
        icon: Brain,
        path: '/live-coach',
        gradient: 'from-cyan-500 to-blue-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'sms-inbox',
        title: 'SMS Inbox',
        description: 'Two-way prospect messaging',
        icon: Send,
        path: '/sms-inbox',
        gradient: 'from-green-500 to-emerald-600',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'messenger-inbox',
        title: 'Messenger Inbox',
        description: 'Facebook Messenger prospects',
        icon: Facebook,
        path: '/messenger-inbox',
        gradient: 'from-blue-600 to-indigo-700',
        requiresAdmin: false,
        repAccessible: true,
      },
      {
        id: 'rep-monitor',
        title: 'Rep Monitor',
        description: 'Real-time dialer statistics',
        icon: Phone,
        path: '/rep-monitor',
        gradient: 'from-yellow-500 to-orange-600',
        requiresAdmin: true,
      },
      {
        id: 'activity',
        title: 'Activity',
        description: 'User activity & security',
        icon: Activity,
        path: '/activity',
        gradient: 'from-indigo-500 to-purple-600',
        requiresAdmin: true,
      },
    ],
  },
}

export function getVisibleCategories(): Record<string, ModuleCategory> {
  const isClient = authApi.isClient()
  const isRep = authApi.isRep()
  const isRepAdmin = authApi.isRepAdmin()
  const isMediaGenerator = authApi.isMediaGenerator()

  return Object.entries(moduleCategories).reduce<Record<string, ModuleCategory>>(
    (acc, [key, category]) => {
      const filtered = category.modules.filter((m) => {
        if (isMediaGenerator) {
          return m.id === 'media-generator' || m.id === 'meta-dashboard' || m.id === 'analyst'
        }
        if (isRepAdmin) {
          return m.repAccessible === true || m.repAdminAccessible === true
        }
        if (isRep) {
          return m.repAccessible === true
        }
        if (isClient) {
          return !m.requiresAdmin
        }
        return true
      })
      if (filtered.length > 0) {
        acc[key] = { ...category, modules: filtered }
      }
      return acc
    },
    {}
  )
}

export function getAllModules(): Module[] {
  return Object.values(moduleCategories).flatMap((c) => c.modules)
}

export function findModuleByPath(pathname: string): Module | undefined {
  const modules = getAllModules()
  const exact = modules.find((m) => m.path === pathname)
  if (exact) return exact
  return modules
    .filter((m) => pathname.startsWith(m.path + '/'))
    .sort((a, b) => b.path.length - a.path.length)[0]
}

export const saasModuleCategories: Record<string, ModuleCategory> = {
  // NOTE: AI Intelligence section removed — Clarion is accessed via the
  // hero AI asker and the brand mark in the header. /saas/analyst still
  // routes correctly for direct navigation.
  analytics: {
    label: 'Analytics & Data',
    color: 'green',
    modules: [
      {
        id: 'saas-analytics',
        title: 'Google Ads Dashboard',
        description: 'Real-time KPIs & metrics',
        icon: BarChart3,
        path: '/saas/analytics',
        gradient: 'from-emerald-500 to-teal-600',
      },
      {
        id: 'saas-crm',
        title: 'CRM',
        description: 'Prospect management & call tracking',
        icon: Users,
        path: '/saas/crm',
        gradient: 'from-amber-500 to-orange-600',
        saasRepAccessible: true,
      },
      {
        id: 'saas-meta',
        title: 'Meta Ads',
        description: 'Facebook & Instagram analytics',
        icon: Facebook,
        path: '/saas/meta',
        gradient: 'from-blue-600 to-indigo-700',
      },
      {
        id: 'saas-ctm',
        title: 'CTM Dashboard',
        description: 'Call tracking metrics & analytics',
        icon: Phone,
        path: '/saas/ctm-dashboard',
        gradient: 'from-cyan-500 to-teal-600',
      },
      {
        id: 'saas-synth',
        title: 'SynthReport',
        description: 'Unified performance dashboard',
        icon: TrendingUp,
        path: '/saas/synth-report',
        gradient: 'from-violet-500 to-purple-700',
      },
      {
        id: 'saas-pulse',
        title: 'Pulse',
        description: 'Daily briefings + 30d/7d insights & actions',
        icon: Sparkles,
        path: '/saas/pulse',
        gradient: 'from-rose-500 to-fuchsia-600',
      },
      {
        id: 'saas-sync',
        title: 'Data Sync',
        description: 'Monitor sync status & health',
        icon: RefreshCw,
        path: '/saas/sync',
        gradient: 'from-purple-500 to-pink-600',
      },
    ],
  },
  productivity: {
    label: 'Productivity',
    color: 'amber',
    modules: [
      {
        id: 'saas-ben',
        title: 'B.E.N.',
        description: 'Benefits Eligibility Navigator',
        icon: Shield,
        path: '/saas/ben',
        gradient: 'from-green-500 to-emerald-600',
        saasRepAccessible: true,
      },
      {
        id: 'saas-messages',
        title: 'Messages',
        description: 'Team chat & DMs',
        icon: MessagesSquare,
        path: '/saas/messages',
        gradient: 'from-violet-500 to-purple-600',
        saasRepAccessible: true,
      },
      {
        id: 'saas-schedule',
        title: 'Schedule',
        description: 'Shifts & slot self-claim',
        icon: Calendar,
        path: '/saas/schedule',
        gradient: 'from-blue-500 to-indigo-600',
        saasRepAccessible: true,
      },
    ],
  },
}

export function getSaasVisibleCategories(): Record<string, ModuleCategory> {
  const saasUser = JSON.parse(localStorage.getItem('saas_user') || '{}')
  const isRep = saasUser?.role === 'rep'

  if (!isRep) return saasModuleCategories

  // Reps only see modules flagged as saasRepAccessible
  return Object.entries(saasModuleCategories).reduce<Record<string, ModuleCategory>>(
    (acc, [key, category]) => {
      const filtered = category.modules.filter((m) => m.saasRepAccessible === true)
      if (filtered.length > 0) {
        acc[key] = { ...category, modules: filtered }
      }
      return acc
    },
    {}
  )
}

export function getAllSaasModules(): Module[] {
  return Object.values(saasModuleCategories).flatMap((c) => c.modules)
}

export function findSaasModuleByPath(pathname: string): Module | undefined {
  const modules = getAllSaasModules()
  const exact = modules.find((m) => m.path === pathname)
  if (exact) return exact
  return modules
    .filter((m) => pathname.startsWith(m.path + '/'))
    .sort((a, b) => b.path.length - a.path.length)[0]
}

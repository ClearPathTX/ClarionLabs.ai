import { lazy, Suspense, useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
import { ToastProvider } from './components/ui/Toast'
import { ProtectedRoute } from './components/ProtectedRoute'
import { authApi } from './services/authApi'
import { FacilityProvider } from './context/FacilityContext'

/* Eagerly imported: auth + landing routes the user hits on first paint.
 * Everything else is lazy-loaded so the initial JS bundle stops dragging
 * along the entire dashboard surface. Pages with named exports are wrapped
 * in `lazyNamed(...)` so React.lazy still gets a {default} module. */
import { Login } from './pages/Login'
import { ClientLogin } from './pages/ClientLogin'
import { ResetPassword } from './pages/ResetPassword'
import { ForgotPassword } from './pages/ForgotPassword'
import { Home } from './pages/Home'

function lazyNamed<K extends string>(
  loader: () => Promise<{ [P in K]: React.ComponentType<any> }>,
  name: K,
) {
  return lazy(() => loader().then(m => ({ default: m[name] })))
}

/* Suspense fallback while a lazy route chunk is downloading. Intentionally
 * minimal — most chunks land in <100ms on a warm network and the user never
 * sees this; making it heavier would just flash on slow connections. */
const RouteLoadingFallback = () => (
  <div
    style={{
      minHeight: '100vh',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      background: 'var(--canvas, #0a1628)',
      color: 'var(--ink-mute, rgba(240, 246, 255, 0.38))',
      fontSize: 13,
    }}
  >
    <span>Loading…</span>
  </div>
)

const Database = lazyNamed(() => import('./pages/Database'), 'Database')
const ClientDashboard = lazyNamed(() => import('./pages/ClientDashboard'), 'ClientDashboard')
const Analyst = lazyNamed(() => import('./pages/Analyst'), 'Analyst')
const AnalystV3 = lazy(() => import('./pages/analyst/AnalystV3'))
const TemplatesPage = lazy(() => import('./pages/analyst/TemplatesPage'))
const TemplateDetail = lazy(() => import('./pages/analyst/TemplateDetail'))
const TemplateRunDetail = lazy(() => import('./pages/analyst/TemplateRunDetail'))
const Settings = lazyNamed(() => import('./pages/Settings'), 'Settings')

// Feature flag: V3 is the default Analyst experience. Set
// VITE_USE_ANALYST_V3=false to fall back to the legacy single-file page if a
// regression surfaces. Read once at module load — flipping requires a page
// reload, which is intentional.
const USE_ANALYST_V3 = (() => {
  const v = (import.meta.env.VITE_USE_ANALYST_V3 ?? 'true').toString().toLowerCase()
  return v !== '0' && v !== 'false' && v !== 'no'
})()
const AnalystPage: React.ComponentType = USE_ANALYST_V3 ? AnalystV3 : Analyst
const BlogpostJournalist = lazyNamed(() => import('./pages/BlogpostJournalist'), 'BlogpostJournalist')
const GoogleAdsGenerator = lazyNamed(() => import('./pages/GoogleAdsGenerator'), 'GoogleAdsGenerator')
const CRMHome = lazyNamed(() => import('./pages/CRMHome'), 'CRMHome')
const MyLeads = lazy(() => import('./pages/MyLeads'))
const Leads = lazyNamed(() => import('./pages/Leads'), 'Leads')
const OpportunityDetail = lazyNamed(() => import('./pages/OpportunityDetail'), 'OpportunityDetail')
const Contacts = lazyNamed(() => import('./pages/Contacts'), 'Contacts')
const ContactDetail = lazyNamed(() => import('./pages/ContactDetail'), 'ContactDetail')
const ContactImport = lazyNamed(() => import('./pages/ContactImport'), 'ContactImport')
const CRMDashboard = lazyNamed(() => import('./pages/CRMDashboard'), 'CRMDashboard')
const LeadDetail = lazyNamed(() => import('./pages/LeadDetail'), 'LeadDetail')
const MetaLeadDetail = lazyNamed(() => import('./pages/MetaLeadDetail'), 'MetaLeadDetail')
const ActivityInsights = lazyNamed(() => import('./pages/ActivityInsights'), 'ActivityInsights')
const CRMCalendar = lazyNamed(() => import('./pages/CRMCalendar'), 'CRMCalendar')
const CRMSettings = lazyNamed(() => import('./pages/CRMSettings'), 'CRMSettings')
const RecycleBin = lazyNamed(() => import('./pages/RecycleBin'), 'RecycleBin')
const CRMReportBuilder = lazyNamed(() => import('./pages/CRMReportBuilder'), 'CRMReportBuilder')
const VOBDashboard = lazyNamed(() => import('./pages/VOBDashboard'), 'VOBDashboard')
const Recommendations = lazy(() => import('./pages/Recommendations'))
const OutcomesDashboard = lazy(() => import('./pages/OutcomesDashboard'))
const Messages = lazy(() => import('./pages/Messages'))
const LeadProspector = lazyNamed(() => import('./pages/LeadProspector'), 'LeadProspector')
const Tasks = lazy(() => import('./pages/Tasks'))
const WebsiteBuilder = lazyNamed(() => import('./pages/WebsiteBuilder'), 'WebsiteBuilder')
const WebsitePreview = lazyNamed(() => import('./pages/WebsitePreview'), 'WebsitePreview')
const MediaGenerator = lazyNamed(() => import('./pages/MediaGenerator'), 'MediaGenerator')
const MetaDashboard = lazyNamed(() => import('./pages/MetaDashboard'), 'MetaDashboard')
const GoogleAdsDashboard = lazyNamed(() => import('./pages/GoogleAdsDashboard'), 'GoogleAdsDashboard')
const GoogleAdsCampaignDetail = lazyNamed(() => import('./pages/GoogleAdsCampaignDetail'), 'GoogleAdsCampaignDetail')
const GoogleAdsAdGroupDetail = lazyNamed(() => import('./pages/GoogleAdsAdGroupDetail'), 'GoogleAdsAdGroupDetail')
const GoogleAdsAdDetail = lazyNamed(() => import('./pages/GoogleAdsAdDetail'), 'GoogleAdsAdDetail')
const GoogleAdsKeywordDetail = lazyNamed(() => import('./pages/GoogleAdsKeywordDetail'), 'GoogleAdsKeywordDetail')
const GoogleAdsSearchTermDetail = lazyNamed(() => import('./pages/GoogleAdsSearchTermDetail'), 'GoogleAdsSearchTermDetail')
const GoogleAdsConversionActionDetail = lazyNamed(() => import('./pages/GoogleAdsConversionActionDetail'), 'GoogleAdsConversionActionDetail')
const GoogleAdsLandingPageDetail = lazyNamed(() => import('./pages/GoogleAdsLandingPageDetail'), 'GoogleAdsLandingPageDetail')
const BEN = lazyNamed(() => import('./pages/BEN'), 'BEN')
// AutoDialer is now mounted by <PersistentDialerHost/> at App root, not via
// the route element. The /auto-dialer route resolves to a placeholder; the
// host shows/hides the persistent mount based on pathname.
const ActivityDashboard = lazyNamed(() => import('./pages/ActivityDashboard'), 'ActivityDashboard')
const RepMonitor = lazyNamed(() => import('./pages/RepMonitor'), 'RepMonitor')
const LiveCalls = lazyNamed(() => import('./pages/LiveCalls'), 'LiveCalls')
const SMSInbox = lazyNamed(() => import('./pages/SMSInbox'), 'SMSInbox')
const AdminSyncDashboard = lazyNamed(() => import('./pages/AdminSyncDashboard'), 'AdminSyncDashboard')
const MessengerInbox = lazyNamed(() => import('./pages/MessengerInbox'), 'MessengerInbox')
const LiveCallCoach = lazyNamed(() => import('./pages/LiveCallCoach'), 'LiveCallCoach')
const CTMDashboard = lazyNamed(() => import('./pages/CTMDashboard'), 'CTMDashboard')
const CTMAgentProfile = lazyNamed(() => import('./pages/CTMAgentProfile'), 'CTMAgentProfile')
// SynthReport is mounted via MissionControl (Home initialView="synth"),
// not as a top-level route — direct import was leftover from earlier
// routing and was failing the build with TS6133 (unused).
import { CtmPhoneWidget } from './components/CtmPhoneWidget'
import { HelpWidget } from './components/saas/HelpWidget'
import { AnalystWidgetProvider } from './contexts/AnalystWidgetContext'
import { BENWidgetProvider } from './contexts/BENWidgetContext'
import { MessengerWidgetProvider } from './contexts/MessengerWidgetContext'
import { TourProvider } from './contexts/TourContext'
import { AnalystWidgetGlobal } from './components/AnalystWidgetGlobal'
import { BENWidgetGlobal } from './components/BENWidgetGlobal'
import { MessengerWidgetGlobal } from './components/MessengerWidgetGlobal'
import { ActiveCallProvider } from './contexts/ActiveCallContext'
import { CoachingProvider } from './contexts/CoachingContext'
import { CoachingBar } from './components/calls/CoachingBar'
import { CoachingModal } from './components/calls/CoachingModal'
import { PersistentDialerHost } from './components/calls/PersistentDialerHost'
import { BNotesBubble } from './components/BNotesBubble'
import { MiniCallBar } from './components/calls/MiniCallBar'
import { WidgetLauncherProvider } from './contexts/WidgetLauncherContext'
import { WidgetLauncher } from './components/WidgetLauncher'
import { NewMessageToastWatcher } from './components/NewMessageToastWatcher'
const MLVersioning = lazyNamed(() => import('./pages/MLVersioning'), 'MLVersioning')
const MetaCtmPage = lazyNamed(() => import('./pages/MetaCtmPage'), 'MetaCtmPage')
const Landing = lazyNamed(() => import('./pages/Landing'), 'Landing')
const Pricing = lazyNamed(() => import('./pages/Pricing'), 'Pricing')
const ProductIndex = lazyNamed(() => import('./pages/product/ProductIndex'), 'ProductIndex')
const ProductAnalyst = lazyNamed(() => import('./pages/product/ProductAnalyst'), 'ProductAnalyst')
const ProductPulse = lazyNamed(() => import('./pages/product/ProductPulse'), 'ProductPulse')
const ProductSynthReport = lazyNamed(() => import('./pages/product/ProductSynthReport'), 'ProductSynthReport')
const ProductConnectedSystems = lazyNamed(() => import('./pages/product/ProductConnectedSystems'), 'ProductConnectedSystems')
const SolutionsIndex = lazyNamed(() => import('./pages/solutions/SolutionsIndex'), 'SolutionsIndex')
const SolutionMarketingTeams = lazyNamed(() => import('./pages/solutions/SolutionMarketingTeams'), 'SolutionMarketingTeams')
const SolutionAdmissionsTeams = lazyNamed(() => import('./pages/solutions/SolutionAdmissionsTeams'), 'SolutionAdmissionsTeams')
const Security = lazyNamed(() => import('./pages/Security'), 'Security')
const Customers = lazyNamed(() => import('./pages/Customers'), 'Customers')
const CompanyContact = lazyNamed(() => import('./pages/company/CompanyContact'), 'CompanyContact')
const LegalBAA = lazyNamed(() => import('./pages/legal/LegalBAA'), 'LegalBAA')
const ResourcesChangelog = lazyNamed(() => import('./pages/resources/ResourcesChangelog'), 'ResourcesChangelog')
const ResourcesBlog = lazyNamed(() => import('./pages/resources/ResourcesBlog'), 'ResourcesBlog')
const ResourcesDocs = lazyNamed(() => import('./pages/resources/ResourcesDocs'), 'ResourcesDocs')

// Dialer is standalone-only. CTM transfer mode is disabled product-wide;
// VITE_DIALER_MODE is intentionally ignored so a misconfigured build can't
// flip the dialer back to a mode that's no longer supported.
const DIALER_MODE = 'standalone' as const

// SaaS Platform — eager pages are auth + utility (verify email, accept invite,
// SSO callback) that hit first paint. The dashboards are lazy.
// Note: /saas/connections, /saas/profile, /saas/team-management, /saas/admin
// are kept as redirects to /saas/settings tabs in the Routes block below.
import { SaaSVerifyEmail } from './pages/saas/SaaSVerifyEmail'
import { SSOCallback } from './pages/saas/SSOCallback'
import { SaaSAcceptInvitation } from './pages/saas/SaaSAcceptInvitation'
import { PrivacyPolicy } from './pages/PrivacyPolicy'
import { CookiePolicy } from './pages/CookiePolicy'
import { SharedAnalysis } from './pages/SharedAnalysis'
import { CookieConsentBanner } from './components/CookieConsentBanner'
import { PendingDeletionBannerGlobal } from './components/PendingDeletionBannerGlobal'
import { SaaSGlobalBanners } from './components/saas/SaaSGlobalBanners'
import { saasApi } from './services/saasApi'

const SaaSRegister = lazyNamed(() => import('./pages/saas/SaaSRegister'), 'SaaSRegister')
const SaaSDashboard = lazyNamed(() => import('./pages/saas/SaaSDashboard'), 'SaaSDashboard')
const SaaSCheckoutSuccess = lazy(() => import('./pages/saas/SaaSCheckoutSuccess'))
const MetaAccountPicker = lazyNamed(() => import('./pages/saas/MetaAccountPicker'), 'MetaAccountPicker')
const MetaPagePicker = lazyNamed(() => import('./pages/saas/MetaPagePicker'), 'MetaPagePicker')
const SaaSMetaDashboard = lazyNamed(() => import('./pages/saas/SaaSMetaDashboard'), 'SaaSMetaDashboard')
const SaaSGoogleAdsDashboard = lazyNamed(() => import('./pages/saas/SaaSGoogleAdsDashboard'), 'SaaSGoogleAdsDashboard')
const BenchmarkPage = lazy(() => import('./pages/saas/BenchmarkPage'))
const SaaSSyncDashboard = lazyNamed(() => import('./pages/saas/SaaSSyncDashboard'), 'SaaSSyncDashboard')
const SaaSUsageDashboard = lazyNamed(() => import('./pages/saas/SaaSUsageDashboard'), 'SaaSUsageDashboard')
// SaaSUnifiedSettings retired — /saas/settings now mounts the unified Settings
// component from src/pages/Settings.tsx (URL-driven tab state + legacy ?tab= remap).
const SaaSHelpCenter = lazyNamed(() => import('./pages/saas/SaaSHelpCenter'), 'SaaSHelpCenter')
const CTMIntegrationPage = lazyNamed(() => import('./pages/saas/CTMIntegration'), 'CTMIntegrationPage')
const SaaSBEN = lazyNamed(() => import('./pages/saas/SaaSBEN'), 'SaaSBEN')
const Schedule = lazyNamed(() => import('./pages/Schedule'), 'Schedule')
const ScheduleTemplates = lazyNamed(() => import('./pages/ScheduleTemplates'), 'ScheduleTemplates')
const Rotations = lazyNamed(() => import('./pages/Rotations'), 'Rotations')
const RotationBuilder = lazyNamed(() => import('./pages/RotationBuilder'), 'RotationBuilder')
const ScheduleSettings = lazyNamed(() => import('./pages/ScheduleSettings'), 'ScheduleSettings')
const SaaSMessages = lazyNamed(() => import('./pages/saas/SaaSMessages'), 'SaaSMessages')
const SaaSBillerQueue = lazyNamed(() => import('./pages/saas/biller/SaaSBillerQueue'), 'SaaSBillerQueue')
const AuditLog = lazyNamed(() => import('./pages/AuditLog'), 'AuditLog')
import { SaaSProtectedRoute } from './components/saas/SaaSProtectedRoute'
import { SaaSAdminRoute } from './components/saas/SaaSAdminRoute'

const PhoneWidgetGlobal = () => {
  const location = useLocation()
  if (location.pathname.startsWith('/saas/')) return null
  if (!authApi.isAuthenticated()) return null
  if (!authApi.isRep() && !authApi.isRepAdmin() && !authApi.isAdmin()) return null

  if (DIALER_MODE === 'standalone') {
    // Standalone mode uses the in-page call panel in AutoDialer.tsx instead
    return null
  }
  return <CtmPhoneWidget />
}

/** SaaSGlobalBanners renders the trial / dunning / lockout banner stack on
 *  every non-shell SaaS page. The MissionControl-wrapped routes
 *  (/saas/dashboard, /saas/synth-report, /saas/pulse) already mount the same
 *  banners via their `topBanners` slot, so we suppress here to avoid double
 *  rendering. Anonymous + billing-callback routes also skip — there's no
 *  authenticated profile to read, and the banner would be useless. */
const SAAS_GLOBAL_BANNERS_SKIP_PREFIXES = [
  '/saas/dashboard',
  '/saas/synth-report',
  '/saas/pulse',
  '/saas/login',
  '/saas/register',
  '/saas/verify-email',
  '/saas/invite',
  '/saas/billing',
  '/saas/salesforce-mapping',
  '/saas/meta-accounts',
  '/saas/meta-pages',
]
const SaaSGlobalBannersMount = () => {
  const location = useLocation()
  if (!location.pathname.startsWith('/saas/')) return null
  if (SAAS_GLOBAL_BANNERS_SKIP_PREFIXES.some((p) => location.pathname.startsWith(p))) {
    return null
  }
  return <SaaSGlobalBanners />
}

/** HelpWidget renders anywhere the user is authenticated — the route gate
 *  was removed when the standalone FAB was retired (the WidgetLauncher now
 *  owns the bottom-right corner, so HelpWidget can't crowd page content the
 *  way the previous floating button did). */
const HelpWidgetGlobal = () => {
  if (!authApi.isAuthenticated()) return null
  return <HelpWidget />
}

// Route guard: Blocks reps from admin-only pages (used inside ProtectedRoute)
// Allows rep_admin users to access admin pages
const RepGuard = ({ children }: { children: React.ReactNode }) => {
  if (authApi.isRep() && !authApi.isRepAdmin()) {
    return <Navigate to="/auto-dialer" replace />
  }
  return <>{children}</>
}

// Route guard: Only allows Admin users
// Used for Rep Monitor and admin-only features
const AdminOnlyGuard = ({ children }: { children: React.ReactNode }) => {
  if (!authApi.isAdmin()) {
    return <Navigate to="/home" replace />
  }
  return <>{children}</>
}

// Route guard: Blocks media_generator users from all pages except Media Generator
const MediaGeneratorGuard = ({ children }: { children: React.ReactNode }) => {
  if (authApi.isMediaGenerator()) {
    return <Navigate to="/media-generator" replace />
  }
  return <>{children}</>
}

// Salesforce OAuth landing — CPTS hardcodes its post-Salesforce-OAuth redirect
// to /saas/salesforce-mapping. If a `sf_oauth_return` flag is set in localStorage
// (e.g. registration step 2), bounce the user back there with `?salesforce=connected`
// so the mapping setup happens later from settings, not blocking the connect flow.
// Without the flag, fall through to the settings → mappings tab with the
// `?salesforce=connected` query param so the page can surface a welcome banner.
const SalesforceMappingLanding = () => {
  let ret: string | null = null
  try {
    ret = localStorage.getItem('sf_oauth_return')
    if (ret) localStorage.removeItem('sf_oauth_return')
  } catch { /* localStorage unavailable */ }
  if (ret) {
    const sep = ret.includes('?') ? '&' : '?'
    return <Navigate to={`${ret}${sep}salesforce=connected`} replace />
  }
  return <Navigate to="/saas/settings?tab=mappings&salesforce=connected" replace />
}

// Public landing redirect: if the visitor already has a live session, send them
// to their dashboard instead of the marketing page. JWT-decode mirrors the
// pattern used by <ProtectedRoute> (ProtectedRoute.tsx). Anonymous or expired-
// token visitors fall through to <Landing />.
const RootRoute = () => {
  try {
    const saasToken = localStorage.getItem('saas_token')
    if (saasToken) {
      const parts = saasToken.split('.')
      if (parts.length === 3) {
        const payload = JSON.parse(atob(parts[1]))
        if (payload.exp && payload.exp * 1000 > Date.now()) {
          return <Navigate to="/saas/dashboard" replace />
        }
      }
    }
    const authToken = localStorage.getItem('auth_token')
    if (authToken) {
      const parts = authToken.split('.')
      if (parts.length === 3) {
        const payload = JSON.parse(atob(parts[1]))
        if (payload.exp && payload.exp * 1000 > Date.now()) {
          if (payload.type === 'saas_access') {
            return <Navigate to="/saas/dashboard" replace />
          }
          return <Navigate to="/home" replace />
        }
      }
    }
  } catch { /* fall through to landing */ }
  return <Landing />
}

function App() {
  // One-shot legacy-session repair on app boot. If the user is signed in
  // with a pre-`user_type` cached profile (so the rest of the app falls
  // back to the legacy `is_saas_user` marker), this transparently
  // refreshes their cached record from /auth/me. No re-login needed —
  // it's the "graceful, not destructive" path from ticket 86e1ajkay.
  useEffect(() => {
    void authApi.repairLegacySession()
  }, [])

  // Auth-expired listener. apiFetch dispatches `clarion:auth-expired` when
  // a backend call returns 401 with a Bearer token attached. This is the
  // single place that handles the cleanup so individual call sites don't
  // each open-code logout-and-redirect logic. Skipped if already on a
  // public/login route to avoid a redirect loop after voluntary logout.
  useEffect(() => {
    const onExpired = () => {
      const path = window.location.pathname
      if (path === '/login' || path === '/client-login' || path === '/') return
      authApi.logout()
      // Preserve where the user was so we can bounce them back after login.
      // Login.tsx reads `?redirect=` (the existing post-login nav param) and
      // `?session_expired=1` (handled below) to show a clear notice.
      const redirect = encodeURIComponent(path + window.location.search)
      window.location.href = `/login?session_expired=1&redirect=${redirect}`
    }
    window.addEventListener('clarion:auth-expired', onExpired)
    return () => window.removeEventListener('clarion:auth-expired', onExpired)
  }, [])

  // Billers get a stripped-down portal — no global widgets (B.E.N., Clarion,
  // Phone, Help, Messenger FAB, MiniCallBar). Re-read on every render so a
  // post-login navigation picks the new role up without a hard refresh.
  // Source of truth is `membership.role`; legacy `role` is a fallback for
  // pre-PR-1 sessions that haven't been refreshed via /saas/profile yet.
  const _saasUser = saasApi.getUser()
  const isBiller =
    (_saasUser?.membership?.role ?? _saasUser?.role) === 'biller'

  return (
    <ErrorBoundary>
      <ToastProvider>
        <FacilityProvider>
        <BrowserRouter>
          <ActiveCallProvider>
          <CoachingProvider>
          <AnalystWidgetProvider>
          <BENWidgetProvider>
          <MessengerWidgetProvider>
          <WidgetLauncherProvider>
          <TourProvider>
          <PersistentDialerHost />
          <BNotesBubble />
          <Suspense fallback={<RouteLoadingFallback />}>
          <Routes>
        {/* Public routes - no authentication required */}
        <Route path="/" element={<RootRoute />} />
        <Route path="/pricing" element={<Pricing />} />
        {/* Public marketing deep pages (Phase 1 + 2) */}
        <Route path="/product" element={<ProductIndex />} />
        <Route path="/product/analyst" element={<ProductAnalyst />} />
        <Route path="/product/pulse" element={<ProductPulse />} />
        <Route path="/product/synth-report" element={<ProductSynthReport />} />
        <Route path="/product/connected-systems" element={<ProductConnectedSystems />} />
        <Route path="/solutions" element={<SolutionsIndex />} />
        <Route path="/solutions/marketing-teams" element={<SolutionMarketingTeams />} />
        <Route path="/solutions/admissions-teams" element={<SolutionAdmissionsTeams />} />
        <Route path="/security" element={<Security />} />
        <Route path="/customers" element={<Customers />} />
        <Route path="/company/contact" element={<CompanyContact />} />
        <Route path="/legal/baa" element={<LegalBAA />} />
        <Route path="/resources/changelog" element={<ResourcesChangelog />} />
        <Route path="/resources/blog" element={<ResourcesBlog />} />
        <Route path="/resources/docs" element={<ResourcesDocs />} />
        <Route path="/login" element={<Login />} />
        <Route path="/client-login" element={<ClientLogin />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/privacy" element={<PrivacyPolicy />} />
        <Route path="/cookie-policy" element={<CookiePolicy />} />
        {/* Phase 10 Track B2 — public shared-analysis viewer. NO auth wrapper —
            anyone with the token can read. Token resolution / revocation /
            expiry enforcement lives in the analysis_share_api backend. */}
        <Route path="/shared/analysis/:token" element={<SharedAnalysis />} />

        {/* Protected routes - authentication required */}
        <Route path="/home" element={<ProtectedRoute><Home /></ProtectedRoute>} />
        <Route path="/database" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Database /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/dashboard" element={<Navigate to="/google-ads-dashboard" replace />} />
        <Route path="/dashboard/campaign/:campaignId" element={<Navigate to="/google-ads-dashboard" replace />} />
        <Route path="/client-dashboard" element={<ProtectedRoute><MediaGeneratorGuard><ClientDashboard /></MediaGeneratorGuard></ProtectedRoute>} />
        {/* AI Analyst - accessible to media_generator role (no MediaGeneratorGuard here) */}
        <Route path="/analyst" element={<ProtectedRoute><RepGuard><AnalystPage /></RepGuard></ProtectedRoute>} />
        <Route path="/analyst/templates" element={<ProtectedRoute><RepGuard><TemplatesPage /></RepGuard></ProtectedRoute>} />
        <Route path="/analyst/templates/:id" element={<ProtectedRoute><RepGuard><TemplateDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/analyst/template-runs/:id" element={<ProtectedRoute><RepGuard><TemplateRunDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/blogpost" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><BlogpostJournalist /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/googleads" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><GoogleAdsGenerator /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* CRM - accessible to reps (but still requires auth) */}
        <Route path="/crm" element={<ProtectedRoute><MediaGeneratorGuard><CRMHome /></MediaGeneratorGuard></ProtectedRoute>} />
        {/* Canonical leads list is now /crm/leads (see below). Old /prospects
            URL redirects there so existing bookmarks keep working. */}
        <Route path="/crm/prospects" element={<Navigate to="/crm/leads" replace />} />
        <Route path="/crm/prospects/:id" element={<ProtectedRoute><MediaGeneratorGuard><OpportunityDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/my-prospects" element={<ProtectedRoute><MediaGeneratorGuard><MyLeads /></MediaGeneratorGuard></ProtectedRoute>} />
        {/* Redirects: old opportunity routes → leads */}
        <Route path="/crm/opportunities" element={<Navigate to="/crm/leads" replace />} />
        <Route path="/crm/opportunities/:id" element={<ProtectedRoute><MediaGeneratorGuard><OpportunityDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/my-opportunities" element={<Navigate to="/crm/my-prospects" replace />} />
        <Route path="/crm/contacts" element={<ProtectedRoute><MediaGeneratorGuard><Contacts /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/contacts/import" element={<ProtectedRoute><MediaGeneratorGuard><ContactImport /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/contacts/:contactId" element={<ProtectedRoute><MediaGeneratorGuard><ContactDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/vob-dashboard" element={<ProtectedRoute><MediaGeneratorGuard><VOBDashboard /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/calendar" element={<ProtectedRoute><MediaGeneratorGuard><CRMCalendar /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/settings" element={<ProtectedRoute><MediaGeneratorGuard><CRMSettings /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/recycle-bin" element={<ProtectedRoute><MediaGeneratorGuard><RecycleBin /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/reports" element={<ProtectedRoute><MediaGeneratorGuard><CRMReportBuilder /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/dashboard" element={<ProtectedRoute><MediaGeneratorGuard><CRMDashboard /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/activity-insights" element={<ProtectedRoute><MediaGeneratorGuard><ActivityInsights /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/call-notes-analytics" element={<Navigate to="/crm/activity-insights" replace />} />
        <Route path="/crm/meta-leads/:leadId" element={<ProtectedRoute><MediaGeneratorGuard><MetaLeadDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        {/* Canonical leads list. */}
        <Route path="/crm/leads" element={<ProtectedRoute><MediaGeneratorGuard><Leads /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/leads/:leadId" element={<ProtectedRoute><MediaGeneratorGuard><OpportunityDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/leads/:leadId/classic" element={<ProtectedRoute><MediaGeneratorGuard><LeadDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/my-leads" element={<Navigate to="/crm/my-prospects" replace />} />

        <Route path="/recommendations" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Recommendations /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/outcomes" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><OutcomesDashboard /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/settings" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Settings /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Messages - accessible to reps (but still requires auth) */}
        <Route path="/messages" element={<ProtectedRoute><MediaGeneratorGuard><Messages /></MediaGeneratorGuard></ProtectedRoute>} />

        <Route path="/prospector" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><LeadProspector /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Tasks - accessible to reps (but still requires auth) */}
        <Route path="/tasks" element={<ProtectedRoute><MediaGeneratorGuard><Tasks /></MediaGeneratorGuard></ProtectedRoute>} />

        <Route path="/website-builder" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><WebsiteBuilder /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/website-preview/:websiteId" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><WebsitePreview /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        {/* Media Generator & Meta Dashboard - accessible to media_generator role (no MediaGeneratorGuard here) */}
        <Route path="/media-generator" element={<ProtectedRoute><RepGuard><ErrorBoundary><MediaGenerator /></ErrorBoundary></RepGuard></ProtectedRoute>} />
        <Route path="/meta-dashboard" element={<ProtectedRoute><RepGuard><MetaDashboard /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard" element={<ProtectedRoute><RepGuard><GoogleAdsDashboard /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/campaign/:campaignId" element={<ProtectedRoute><RepGuard><GoogleAdsCampaignDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/campaign/:campaignId/ad-group/:adGroupId" element={<ProtectedRoute><RepGuard><GoogleAdsAdGroupDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/campaign/:campaignId/ad-group/:adGroupId/ad/:adId" element={<ProtectedRoute><RepGuard><GoogleAdsAdDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/keyword" element={<ProtectedRoute><RepGuard><GoogleAdsKeywordDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/search-term" element={<ProtectedRoute><RepGuard><GoogleAdsSearchTermDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/conversion-action/:actionId" element={<ProtectedRoute><RepGuard><GoogleAdsConversionActionDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/google-ads-dashboard/landing-page" element={<ProtectedRoute><RepGuard><GoogleAdsLandingPageDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/ctm-dashboard" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><CTMDashboard /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/ctm-dashboard/agent/:agentName" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><CTMAgentProfile /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* B.E.N. - accessible to reps (but still requires auth) */}
        <Route path="/ben" element={<ProtectedRoute><MediaGeneratorGuard><BEN /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Schedule - org-scoped shift management + slot self-claim.
            No AdminOnlyGuard on /templates: backend gates by `schedule.admin`
            capability (which rep_admin + manager hold). Role-based guard
            previously bounced rep_admin users — who see the Templates button
            on /schedule — to /home. */}
        <Route path="/schedule" element={<ProtectedRoute><Schedule /></ProtectedRoute>} />
        <Route path="/schedule/templates" element={<ProtectedRoute><ScheduleTemplates /></ProtectedRoute>} />
        <Route path="/schedule/rotations" element={<ProtectedRoute><Rotations /></ProtectedRoute>} />
        <Route path="/schedule/rotations/:rotationId" element={<ProtectedRoute><RotationBuilder /></ProtectedRoute>} />
        <Route path="/schedule/settings" element={<ProtectedRoute><ScheduleSettings /></ProtectedRoute>} />

        {/* Auto-Dialer — actual page is mounted by <PersistentDialerHost/>
            (App root, lazy: only mounts after first visit) so the rep can
            navigate elsewhere mid-call without dropping audio. The host
            uses CSS to show/hide the dialer based on the route, keeping
            its state, WebSocket, and Twilio Device alive across pages.

            Safety: PersistentDialerHost only mounts AFTER the rep visits
            /auto-dialer at least once in this tab — so a tab that never
            opens the dialer never registers a Twilio Device. This
            preserves the cross-tab safety property that previously came
            from scoping TwilioDeviceProvider to this Route.

            This Route element renders nothing because the persistent host
            already has the dialer in the DOM and will reveal it when the
            URL matches. Auth + media-generator guards still gate access
            (the host itself checks auth), so visiting /auto-dialer
            unauthenticated still falls through to the catch-all. */}
        <Route path="/auto-dialer" element={<ProtectedRoute><MediaGeneratorGuard><span /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Live Call Coach - real-time AI coaching during CTM calls */}
        <Route path="/live-coach" element={<ProtectedRoute><MediaGeneratorGuard><LiveCallCoach /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* SynthReport - inline tab on the Mission Control shell. Same
            component as /home, just mounted with initialView="synth" so
            deep-links and the McHeader tab share one mount. */}
        <Route path="/synth-report" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Home initialView="synth" /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Pulse - inline tab on the Mission Control shell. Same component
            as /home, just mounted with initialView="pulse" so deep-links
            land on the Pulse view. Tab switching inside MC is state-only. */}
        <Route path="/pulse" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Home initialView="pulse" /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* SMS Inbox - SendBlue messaging for Meta leads (accessible to all reps) */}
        <Route path="/sms-inbox" element={<ProtectedRoute><MediaGeneratorGuard><SMSInbox /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Messenger Inbox - Facebook Messenger conversations with leads (accessible to all reps) */}
        <Route path="/messenger-inbox" element={<ProtectedRoute><MediaGeneratorGuard><MessengerInbox /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Activity Dashboard - admin only */}
        <Route path="/activity" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><ActivityDashboard /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Rep Monitor - admin only */}
        <Route path="/rep-monitor" element={<ProtectedRoute><MediaGeneratorGuard><AdminOnlyGuard><RepMonitor /></AdminOnlyGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Live Calls (Feature 1: listen-in / whisper coaching) - all org members */}
        <Route path="/live-calls" element={<ProtectedRoute><MediaGeneratorGuard><LiveCalls /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Sync Monitor - admin only (unified sync dashboard) */}
        <Route path="/sync-monitor" element={<ProtectedRoute><AdminOnlyGuard><AdminSyncDashboard /></AdminOnlyGuard></ProtectedRoute>} />

        {/* ML Model Versioning - admin only */}
        <Route path="/ml-versioning" element={<ProtectedRoute><AdminOnlyGuard><MLVersioning /></AdminOnlyGuard></ProtectedRoute>} />

        {/* Meta → CTM forwarding (ClearPath internal admins only) */}
        <Route path="/meta-ctm" element={<ProtectedRoute><AdminOnlyGuard><MetaCtmPage /></AdminOnlyGuard></ProtectedRoute>} />

        {/* Help center — accessible from both staff (/home) and SaaS (/saas/dashboard)
            surfaces. SaaSHelpCenter is content-only (no SaaS-specific guards in
            its body); it's wrapped in the matching auth route per surface. */}
        <Route path="/help" element={<ProtectedRoute><SaaSHelpCenter /></ProtectedRoute>} />

        {/* SaaS Platform routes */}
        <Route path="/saas/register" element={<SaaSRegister />} />
        {/* SSO callback — receives tokens from IdP redirect */}
        <Route path="/sso/callback" element={<SSOCallback />} />
        {/* Redirect /saas/login to unified login - all users login the same way */}
        <Route path="/saas/login" element={<Navigate to="/login" replace />} />
        <Route path="/saas/dashboard" element={<SaaSProtectedRoute><SaaSDashboard /></SaaSProtectedRoute>} />
        {/* Settings is unified: same component serves internal + SaaS users. The
         *  tab state is URL-driven (?tab=...) with legacy-id remap so existing
         *  `/saas/settings?tab=mappings`-style redirects keep working. */}
        <Route path="/saas/settings" element={<SaaSProtectedRoute><Settings /></SaaSProtectedRoute>} />
        <Route path="/saas/connections" element={<Navigate to="/saas/settings?tab=connections" replace />} />
        <Route path="/saas/ctm-integration" element={<SaaSProtectedRoute><CTMIntegrationPage /></SaaSProtectedRoute>} />
        <Route path="/saas/salesforce-mapping" element={<SalesforceMappingLanding />} />
        <Route path="/saas/profile" element={<Navigate to="/saas/settings?tab=account" replace />} />
        <Route path="/saas/billing/success" element={<SaaSProtectedRoute><SaaSCheckoutSuccess /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-accounts" element={<SaaSProtectedRoute><MetaAccountPicker /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-pages" element={<SaaSProtectedRoute><MetaPagePicker /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-leads" element={<Navigate to="/saas/meta?tab=leads" replace />} />

        {/* SaaS App routes - same components but with SaaS auth */}
        <Route path="/saas/analyst" element={<SaaSProtectedRoute><AnalystPage /></SaaSProtectedRoute>} />
        <Route path="/saas/analyst/templates" element={<SaaSProtectedRoute><TemplatesPage /></SaaSProtectedRoute>} />
        <Route path="/saas/analyst/templates/:id" element={<SaaSProtectedRoute><TemplateDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analyst/template-runs/:id" element={<SaaSProtectedRoute><TemplateRunDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics" element={<SaaSProtectedRoute><SaaSGoogleAdsDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/benchmark" element={<SaaSProtectedRoute><BenchmarkPage /></SaaSProtectedRoute>} />  {/* Epic 12 Phase 5.2 */}
        <Route path="/saas/analytics/campaign/:campaignId" element={<SaaSProtectedRoute><GoogleAdsCampaignDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/campaign/:campaignId/ad-group/:adGroupId" element={<SaaSProtectedRoute><GoogleAdsAdGroupDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/campaign/:campaignId/ad-group/:adGroupId/ad/:adId" element={<SaaSProtectedRoute><GoogleAdsAdDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/keyword" element={<SaaSProtectedRoute><GoogleAdsKeywordDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/search-term" element={<SaaSProtectedRoute><GoogleAdsSearchTermDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/conversion-action/:actionId" element={<SaaSProtectedRoute><GoogleAdsConversionActionDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/landing-page" element={<SaaSProtectedRoute><GoogleAdsLandingPageDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/recommendations" element={<SaaSProtectedRoute><Recommendations /></SaaSProtectedRoute>} />
        <Route path="/saas/outcomes" element={<SaaSProtectedRoute><OutcomesDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/meta" element={<SaaSProtectedRoute><SaaSMetaDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/sync" element={<SaaSProtectedRoute><SaaSSyncDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/ctm-dashboard" element={<SaaSProtectedRoute><CTMDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/ctm-dashboard/agent/:agentName" element={<SaaSProtectedRoute><CTMAgentProfile /></SaaSProtectedRoute>} />
        <Route path="/saas/synth-report" element={<SaaSProtectedRoute><RepGuard><SaaSDashboard initialView="synth" /></RepGuard></SaaSProtectedRoute>} />
        <Route path="/saas/pulse" element={<SaaSProtectedRoute><RepGuard><SaaSDashboard initialView="pulse" /></RepGuard></SaaSProtectedRoute>} />
        <Route path="/saas/crm" element={<SaaSProtectedRoute><CRMHome /></SaaSProtectedRoute>} />
        {/* Canonical leads list is now /saas/crm/leads (see below). Old
            /prospects URL redirects there so bookmarks keep working. */}
        <Route path="/saas/crm/prospects" element={<Navigate to="/saas/crm/leads" replace />} />
        <Route path="/saas/crm/prospects/:id" element={<SaaSProtectedRoute><OpportunityDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/my-prospects" element={<SaaSProtectedRoute><MyLeads /></SaaSProtectedRoute>} />
        {/* Redirects: old opportunity routes → leads */}
        <Route path="/saas/crm/opportunities" element={<Navigate to="/saas/crm/leads" replace />} />
        <Route path="/saas/crm/opportunities/:id" element={<SaaSProtectedRoute><OpportunityDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/my-opportunities" element={<Navigate to="/saas/crm/my-prospects" replace />} />
        <Route path="/saas/crm/contacts" element={<SaaSProtectedRoute><Contacts /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/contacts/import" element={<SaaSProtectedRoute><ContactImport /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/contacts/:contactId" element={<SaaSProtectedRoute><ContactDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/vob-dashboard" element={<SaaSProtectedRoute><VOBDashboard /></SaaSProtectedRoute>} />
        {/* Biller portal — dedicated UI for external billing-company staff */}
        <Route path="/saas/biller" element={<Navigate to="/saas/biller/queue" replace />} />
        <Route path="/saas/biller/queue" element={<SaaSProtectedRoute><SaaSBillerQueue /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/calendar" element={<SaaSProtectedRoute><CRMCalendar /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/settings" element={<SaaSProtectedRoute><CRMSettings /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/recycle-bin" element={<SaaSProtectedRoute><RecycleBin /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/reports" element={<SaaSProtectedRoute><CRMReportBuilder /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/dashboard" element={<SaaSProtectedRoute><CRMDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/activity-insights" element={<SaaSProtectedRoute><ActivityInsights /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/call-notes-analytics" element={<Navigate to="/saas/crm/activity-insights" replace />} />
        <Route path="/saas/crm/meta-leads/:leadId" element={<SaaSProtectedRoute><MetaLeadDetail /></SaaSProtectedRoute>} />
        {/* Canonical leads list. */}
        <Route path="/saas/crm/leads" element={<SaaSProtectedRoute><Leads /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/leads/:leadId" element={<SaaSProtectedRoute><OpportunityDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/leads/:leadId/classic" element={<SaaSProtectedRoute><LeadDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/my-leads" element={<Navigate to="/saas/crm/my-prospects" replace />} />
        <Route path="/saas/team" element={<Navigate to="/saas/settings?tab=team" replace />} />
        <Route path="/saas/usage" element={<SaaSProtectedRoute><SaaSUsageDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/admin" element={<Navigate to="/saas/settings?tab=organization" replace />} />
        <Route path="/saas/audit" element={<SaaSProtectedRoute><SaaSAdminRoute><AuditLog /></SaaSAdminRoute></SaaSProtectedRoute>} />
        <Route path="/saas/ben" element={<SaaSProtectedRoute><SaaSBEN /></SaaSProtectedRoute>} />
        <Route path="/saas/messages" element={<SaaSProtectedRoute><SaaSMessages /></SaaSProtectedRoute>} />
        <Route path="/saas/schedule" element={<SaaSProtectedRoute><Schedule /></SaaSProtectedRoute>} />
        <Route path="/saas/schedule/templates" element={<SaaSProtectedRoute><SaaSAdminRoute><ScheduleTemplates /></SaaSAdminRoute></SaaSProtectedRoute>} />
        <Route path="/saas/schedule/rotations" element={<SaaSProtectedRoute><Rotations /></SaaSProtectedRoute>} />
        <Route path="/saas/schedule/rotations/:rotationId" element={<SaaSProtectedRoute><RotationBuilder /></SaaSProtectedRoute>} />
        <Route path="/saas/schedule/settings" element={<SaaSProtectedRoute><ScheduleSettings /></SaaSProtectedRoute>} />
        <Route path="/saas/help" element={<SaaSProtectedRoute><SaaSHelpCenter /></SaaSProtectedRoute>} />
        <Route path="/saas/invite/accept" element={<SaaSAcceptInvitation />} />
        <Route path="/verify-email" element={<SaaSVerifyEmail />} />

        {/* Fallback - redirect to login */}
        <Route path="*" element={<Navigate to="/login" replace />} />
          </Routes>
          </Suspense>
          {!isBiller && (
            <>
              <SaaSGlobalBannersMount />
              <PendingDeletionBannerGlobal />
              <PhoneWidgetGlobal />
              <HelpWidgetGlobal />
              <AnalystWidgetGlobal />
              <BENWidgetGlobal />
              <MessengerWidgetGlobal />
              <WidgetLauncher />
              <NewMessageToastWatcher />
              <MiniCallBar />
              <CoachingBar />
              <CoachingModal />
            </>
          )}
          <CookieConsentBanner />
          </TourProvider>
          </WidgetLauncherProvider>
          </MessengerWidgetProvider>
          </BENWidgetProvider>
          </AnalystWidgetProvider>
          </CoachingProvider>
          </ActiveCallProvider>
        </BrowserRouter>
        </FacilityProvider>
      </ToastProvider>
    </ErrorBoundary>
  )
}

export default App

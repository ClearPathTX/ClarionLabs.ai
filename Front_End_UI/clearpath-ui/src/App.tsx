import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
import { ToastProvider } from './components/ui/Toast'
import { ProtectedRoute } from './components/ProtectedRoute'
import { Login } from './pages/Login'
import { ClientLogin } from './pages/ClientLogin'
import { ResetPassword } from './pages/ResetPassword'
import { ForgotPassword } from './pages/ForgotPassword'
import { Home } from './pages/Home'
import { Database } from './pages/Database'
import { Dashboard } from './pages/Dashboard'
import { ClientDashboard } from './pages/ClientDashboard'
import { CampaignDetail } from './pages/CampaignDetail'
import { Analyst } from './pages/Analyst'
import AnalystV3 from './pages/analyst/AnalystV3'
import { Settings } from './pages/Settings'

// Feature flag: V3 is the default Analyst experience. Set
// VITE_USE_ANALYST_V3=false to fall back to the legacy single-file page if a
// regression surfaces. Read once at module load — flipping requires a page
// reload, which is intentional.
const USE_ANALYST_V3 = (() => {
  const v = (import.meta.env.VITE_USE_ANALYST_V3 ?? 'true').toString().toLowerCase()
  return v !== '0' && v !== 'false' && v !== 'no'
})()
const AnalystPage: React.ComponentType = USE_ANALYST_V3 ? AnalystV3 : Analyst
import { BlogpostJournalist } from './pages/BlogpostJournalist'
import { GoogleAdsGenerator } from './pages/GoogleAdsGenerator'
import { CRMHome } from './pages/CRMHome'
import MyLeads from './pages/MyLeads'
import { Opportunities } from './pages/Opportunities'
import { OpportunityDetail } from './pages/OpportunityDetail'
import { Contacts } from './pages/Contacts'
import { ContactDetail } from './pages/ContactDetail'
import { ContactImport } from './pages/ContactImport'
import { CRMDashboard } from './pages/CRMDashboard'
import { LeadDetail } from './pages/LeadDetail'
import { MetaLeadDetail } from './pages/MetaLeadDetail'
import { ActivityInsights } from './pages/ActivityInsights'
import { CRMCalendar } from './pages/CRMCalendar'
import { CRMSettings } from './pages/CRMSettings'
import { CRMReportBuilder } from './pages/CRMReportBuilder'
import { VOBDashboard } from './pages/VOBDashboard'
import DataImportWizard from './pages/DataImportWizard'
import Recommendations from './pages/Recommendations'
import OutcomesDashboard from './pages/OutcomesDashboard'
import Messages from './pages/Messages'
import { LeadProspector } from './pages/LeadProspector'
import Tasks from './pages/Tasks'
import { WebsiteBuilder } from './pages/WebsiteBuilder'
import { WebsitePreview } from './pages/WebsitePreview'
import { MediaGenerator } from './pages/MediaGenerator'
import { MetaDashboard } from './pages/MetaDashboard'
import { GoogleAdsDashboard } from './pages/GoogleAdsDashboard'
import { GoogleAdsCampaignDetail } from './pages/GoogleAdsCampaignDetail'
import { GoogleAdsAdGroupDetail } from './pages/GoogleAdsAdGroupDetail'
import { GoogleAdsAdDetail } from './pages/GoogleAdsAdDetail'
import { GoogleAdsKeywordDetail } from './pages/GoogleAdsKeywordDetail'
import { GoogleAdsSearchTermDetail } from './pages/GoogleAdsSearchTermDetail'
import { GoogleAdsConversionActionDetail } from './pages/GoogleAdsConversionActionDetail'
import { GoogleAdsLandingPageDetail } from './pages/GoogleAdsLandingPageDetail'
import { BEN } from './pages/BEN'
import { AutoDialer } from './pages/AutoDialer'
import { ActivityDashboard } from './pages/ActivityDashboard'
import { RepMonitor } from './pages/RepMonitor'
import { SMSInbox } from './pages/SMSInbox'
import { AdminSyncDashboard } from './pages/AdminSyncDashboard'
import { MessengerInbox } from './pages/MessengerInbox'
import { LiveCallCoach } from './pages/LiveCallCoach'
import { CTMDashboard } from './pages/CTMDashboard'
import { CTMAgentProfile } from './pages/CTMAgentProfile'
// SynthReport is mounted via MissionControl (Home initialView="synth"),
// not as a top-level route — direct import was leftover from earlier
// routing and was failing the build with TS6133 (unused).
import { CtmPhoneWidget } from './components/CtmPhoneWidget'
import { TwilioDeviceProvider } from './contexts/TwilioDeviceContext'
import { HelpWidget } from './components/saas/HelpWidget'
import { AnalystWidgetProvider } from './contexts/AnalystWidgetContext'
import { AnalystWidgetGlobal } from './components/AnalystWidgetGlobal'
import { MLVersioning } from './pages/MLVersioning'
import { authApi } from './services/authApi'

const DIALER_MODE = import.meta.env.VITE_DIALER_MODE || 'ctm'

// SaaS Platform imports
import { SaaSRegister } from './pages/saas/SaaSRegister'
import { SaaSDashboard } from './pages/saas/SaaSDashboard'
// SaaSConnections and SaaSProfile routes now redirect to /saas/settings
import SaaSCheckoutSuccess from './pages/saas/SaaSCheckoutSuccess'
import { MetaAccountPicker } from './pages/saas/MetaAccountPicker'
import { MetaPagePicker } from './pages/saas/MetaPagePicker'
import { SaaSMetaDashboard } from './pages/saas/SaaSMetaDashboard'
import { SaaSGoogleAdsDashboard } from './pages/saas/SaaSGoogleAdsDashboard'
import { SaaSSyncDashboard } from './pages/saas/SaaSSyncDashboard'
// SaaSTeamManagement route now redirects to /saas/settings?tab=team
import { SaaSAcceptInvitation } from './pages/saas/SaaSAcceptInvitation'
import { SaaSUsageDashboard } from './pages/saas/SaaSUsageDashboard'
// SaaSAdminConsole route now redirects to /saas/settings?tab=organization
import { SaaSUnifiedSettings } from './pages/saas/SaaSUnifiedSettings'
import { SaaSHelpCenter } from './pages/saas/SaaSHelpCenter'
import { SaaSVerifyEmail } from './pages/saas/SaaSVerifyEmail'
import { SSOCallback } from './pages/saas/SSOCallback'
import { PrivacyPolicy } from './pages/PrivacyPolicy'
import { CookiePolicy } from './pages/CookiePolicy'
import { CookieConsentBanner } from './components/CookieConsentBanner'
import { PendingDeletionBannerGlobal } from './components/PendingDeletionBannerGlobal'
import { AuditLog } from './pages/AuditLog'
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

/** HelpWidget renders ONLY on the Mission Control dashboards. Inner
 *  pages (CRM, dialer, modules, etc.) have their own context and the
 *  floating button was getting in the way of in-page UI. If we ever
 *  want help across more pages, add them to this allowlist — explicit
 *  beats spreading the widget everywhere again. */
const HELP_WIDGET_PATHS = [
  '/home', '/saas/dashboard',
  '/pulse', '/saas/pulse',
  '/synth-report', '/saas/synth-report',
]
const HelpWidgetGlobal = () => {
  const location = useLocation()
  if (!HELP_WIDGET_PATHS.includes(location.pathname)) return null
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
// Without the flag, fall through to the settings → mappings tab as before.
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
  return <Navigate to="/saas/settings?tab=mappings" replace />
}

function App() {
  return (
    <ErrorBoundary>
      <ToastProvider>
        <BrowserRouter>
          <AnalystWidgetProvider>
          <Routes>
        {/* Public routes - no authentication required */}
        <Route path="/" element={<Login />} />
        <Route path="/login" element={<Login />} />
        <Route path="/client-login" element={<ClientLogin />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/privacy" element={<PrivacyPolicy />} />
        <Route path="/cookie-policy" element={<CookiePolicy />} />

        {/* Protected routes - authentication required */}
        <Route path="/home" element={<ProtectedRoute><Home /></ProtectedRoute>} />
        <Route path="/database" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Database /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/dashboard" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><Dashboard /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/client-dashboard" element={<ProtectedRoute><MediaGeneratorGuard><ClientDashboard /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/dashboard/campaign/:campaignId" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><CampaignDetail /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        {/* AI Analyst - accessible to media_generator role (no MediaGeneratorGuard here) */}
        <Route path="/analyst" element={<ProtectedRoute><RepGuard><AnalystPage /></RepGuard></ProtectedRoute>} />
        <Route path="/blogpost" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><BlogpostJournalist /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/googleads" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><GoogleAdsGenerator /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* CRM - accessible to reps (but still requires auth) */}
        <Route path="/crm" element={<ProtectedRoute><MediaGeneratorGuard><CRMHome /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/opportunities" element={<ProtectedRoute><MediaGeneratorGuard><Opportunities /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/opportunities/:leadId" element={<ProtectedRoute><MediaGeneratorGuard><OpportunityDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/my-opportunities" element={<ProtectedRoute><MediaGeneratorGuard><MyLeads /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/contacts" element={<ProtectedRoute><MediaGeneratorGuard><Contacts /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/contacts/import" element={<ProtectedRoute><MediaGeneratorGuard><ContactImport /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/contacts/:contactId" element={<ProtectedRoute><MediaGeneratorGuard><ContactDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/vob-dashboard" element={<ProtectedRoute><MediaGeneratorGuard><VOBDashboard /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/calendar" element={<ProtectedRoute><MediaGeneratorGuard><CRMCalendar /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/settings" element={<ProtectedRoute><MediaGeneratorGuard><CRMSettings /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/reports" element={<ProtectedRoute><MediaGeneratorGuard><CRMReportBuilder /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/import" element={<ProtectedRoute><MediaGeneratorGuard><DataImportWizard /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/dashboard" element={<ProtectedRoute><MediaGeneratorGuard><CRMDashboard /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/activity-insights" element={<ProtectedRoute><MediaGeneratorGuard><ActivityInsights /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/call-notes-analytics" element={<Navigate to="/crm/activity-insights" replace />} />
        <Route path="/crm/meta-leads/:leadId" element={<ProtectedRoute><MediaGeneratorGuard><MetaLeadDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        {/* Redirects: old lead routes → opportunities */}
        <Route path="/crm/leads" element={<Navigate to="/crm/opportunities" replace />} />
        <Route path="/crm/leads/:leadId" element={<ProtectedRoute><MediaGeneratorGuard><OpportunityDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/leads/:leadId/classic" element={<ProtectedRoute><MediaGeneratorGuard><LeadDetail /></MediaGeneratorGuard></ProtectedRoute>} />
        <Route path="/crm/my-leads" element={<Navigate to="/crm/my-opportunities" replace />} />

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

        {/* Auto-Dialer - accessible to reps (but still requires auth).
            TwilioDeviceProvider is scoped here (not at App root) so only this
            route registers a Twilio Voice Device. Registering globally meant
            every tab of the app (BEN, CRM, etc.) registered a Device under
            the same `rep_{id}` identity — incoming calls could be silently
            auto-accepted by a non-dialer tab, bridging the rep's mic into a
            voicemail with no UI to hang up. Scoping to this route fixes it. */}
        <Route path="/auto-dialer" element={<ProtectedRoute><MediaGeneratorGuard><TwilioDeviceProvider><AutoDialer /></TwilioDeviceProvider></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Live Call Coach - real-time AI coaching during CTM calls */}
        <Route path="/live-coach" element={<ProtectedRoute><MediaGeneratorGuard><LiveCallCoach /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* SynthReport - inline tab on the Mission Control shell. Same
            component as /home, just mounted with initialView="synth" so
            deep-links and the McHeader tab share one mount. */}
        <Route path="/synth-report" element={<ProtectedRoute><MediaGeneratorGuard><Home initialView="synth" /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Pulse - inline tab on the Mission Control shell. Same component
            as /home, just mounted with initialView="pulse" so deep-links
            land on the Pulse view. Tab switching inside MC is state-only. */}
        <Route path="/pulse" element={<ProtectedRoute><MediaGeneratorGuard><Home initialView="pulse" /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* SMS Inbox - SendBlue messaging for Meta leads (accessible to all reps) */}
        <Route path="/sms-inbox" element={<ProtectedRoute><MediaGeneratorGuard><SMSInbox /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Messenger Inbox - Facebook Messenger conversations with leads (accessible to all reps) */}
        <Route path="/messenger-inbox" element={<ProtectedRoute><MediaGeneratorGuard><MessengerInbox /></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Activity Dashboard - admin only */}
        <Route path="/activity" element={<ProtectedRoute><MediaGeneratorGuard><RepGuard><ActivityDashboard /></RepGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Rep Monitor - admin only */}
        <Route path="/rep-monitor" element={<ProtectedRoute><MediaGeneratorGuard><AdminOnlyGuard><RepMonitor /></AdminOnlyGuard></MediaGeneratorGuard></ProtectedRoute>} />

        {/* Sync Monitor - admin only (unified sync dashboard) */}
        <Route path="/sync-monitor" element={<ProtectedRoute><AdminOnlyGuard><AdminSyncDashboard /></AdminOnlyGuard></ProtectedRoute>} />

        {/* ML Model Versioning - admin only */}
        <Route path="/ml-versioning" element={<ProtectedRoute><AdminOnlyGuard><MLVersioning /></AdminOnlyGuard></ProtectedRoute>} />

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
        <Route path="/saas/settings" element={<SaaSProtectedRoute><SaaSUnifiedSettings /></SaaSProtectedRoute>} />
        <Route path="/saas/connections" element={<Navigate to="/saas/settings?tab=connections" replace />} />
        <Route path="/saas/salesforce-mapping" element={<SalesforceMappingLanding />} />
        <Route path="/saas/profile" element={<Navigate to="/saas/settings?tab=account" replace />} />
        <Route path="/saas/billing/success" element={<SaaSProtectedRoute><SaaSCheckoutSuccess /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-accounts" element={<SaaSProtectedRoute><MetaAccountPicker /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-pages" element={<SaaSProtectedRoute><MetaPagePicker /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-leads" element={<Navigate to="/saas/meta?tab=leads" replace />} />

        {/* SaaS App routes - same components but with SaaS auth */}
        <Route path="/saas/analyst" element={<SaaSProtectedRoute><AnalystPage /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics" element={<SaaSProtectedRoute><SaaSGoogleAdsDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/campaign/:campaignId" element={<SaaSProtectedRoute><GoogleAdsCampaignDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/campaign/:campaignId/ad-group/:adGroupId" element={<SaaSProtectedRoute><GoogleAdsAdGroupDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/campaign/:campaignId/ad-group/:adGroupId/ad/:adId" element={<SaaSProtectedRoute><GoogleAdsAdDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/keyword" element={<SaaSProtectedRoute><GoogleAdsKeywordDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/search-term" element={<SaaSProtectedRoute><GoogleAdsSearchTermDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/conversion-action/:actionId" element={<SaaSProtectedRoute><GoogleAdsConversionActionDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics/landing-page" element={<SaaSProtectedRoute><GoogleAdsLandingPageDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/recommendations" element={<SaaSProtectedRoute><Recommendations /></SaaSProtectedRoute>} />
        <Route path="/saas/outcomes" element={<SaaSProtectedRoute><OutcomesDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/campaign/:campaignId" element={<SaaSProtectedRoute><CampaignDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/meta" element={<SaaSProtectedRoute><SaaSMetaDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/sync" element={<SaaSProtectedRoute><SaaSSyncDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/ctm-dashboard" element={<SaaSProtectedRoute><CTMDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/ctm-dashboard/agent/:agentName" element={<SaaSProtectedRoute><CTMAgentProfile /></SaaSProtectedRoute>} />
        <Route path="/saas/synth-report" element={<SaaSProtectedRoute><SaaSDashboard initialView="synth" /></SaaSProtectedRoute>} />
        <Route path="/saas/pulse" element={<SaaSProtectedRoute><SaaSDashboard initialView="pulse" /></SaaSProtectedRoute>} />
        <Route path="/saas/crm" element={<SaaSProtectedRoute><CRMHome /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/opportunities" element={<SaaSProtectedRoute><Opportunities /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/opportunities/:leadId" element={<SaaSProtectedRoute><OpportunityDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/my-opportunities" element={<SaaSProtectedRoute><MyLeads /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/contacts" element={<SaaSProtectedRoute><Contacts /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/contacts/import" element={<SaaSProtectedRoute><ContactImport /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/contacts/:contactId" element={<SaaSProtectedRoute><ContactDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/vob-dashboard" element={<SaaSProtectedRoute><VOBDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/calendar" element={<SaaSProtectedRoute><CRMCalendar /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/settings" element={<SaaSProtectedRoute><CRMSettings /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/reports" element={<SaaSProtectedRoute><CRMReportBuilder /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/import" element={<SaaSProtectedRoute><DataImportWizard /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/dashboard" element={<SaaSProtectedRoute><CRMDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/activity-insights" element={<SaaSProtectedRoute><ActivityInsights /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/call-notes-analytics" element={<Navigate to="/saas/crm/activity-insights" replace />} />
        <Route path="/saas/crm/meta-leads/:leadId" element={<SaaSProtectedRoute><MetaLeadDetail /></SaaSProtectedRoute>} />
        {/* Redirects: old lead routes → opportunities */}
        <Route path="/saas/crm/leads" element={<Navigate to="/saas/crm/opportunities" replace />} />
        <Route path="/saas/crm/leads/:leadId" element={<SaaSProtectedRoute><OpportunityDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/leads/:leadId/classic" element={<SaaSProtectedRoute><LeadDetail /></SaaSProtectedRoute>} />
        <Route path="/saas/crm/my-leads" element={<Navigate to="/saas/crm/my-opportunities" replace />} />
        <Route path="/saas/team" element={<Navigate to="/saas/settings?tab=team" replace />} />
        <Route path="/saas/usage" element={<SaaSProtectedRoute><SaaSUsageDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/admin" element={<Navigate to="/saas/settings?tab=organization" replace />} />
        <Route path="/saas/audit" element={<SaaSProtectedRoute><SaaSAdminRoute><AuditLog /></SaaSAdminRoute></SaaSProtectedRoute>} />
        <Route path="/saas/help" element={<SaaSProtectedRoute><SaaSHelpCenter /></SaaSProtectedRoute>} />
        <Route path="/saas/invite/accept" element={<SaaSAcceptInvitation />} />
        <Route path="/verify-email" element={<SaaSVerifyEmail />} />

        {/* Fallback - redirect to login */}
        <Route path="*" element={<Navigate to="/login" replace />} />
          </Routes>
          <PendingDeletionBannerGlobal />
          <PhoneWidgetGlobal />
          <HelpWidgetGlobal />
          <AnalystWidgetGlobal />
          <CookieConsentBanner />
          </AnalystWidgetProvider>
        </BrowserRouter>
      </ToastProvider>
    </ErrorBoundary>
  )
}

export default App

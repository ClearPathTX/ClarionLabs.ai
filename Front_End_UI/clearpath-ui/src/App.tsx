import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
import { ToastProvider } from './components/ui/Toast'
import { ProtectedRoute } from './components/ProtectedRoute'
import { Login } from './pages/Login'
import { ClientLogin } from './pages/ClientLogin'
import { ResetPassword } from './pages/ResetPassword'
import { Home } from './pages/Home'
import { Database } from './pages/Database'
import { Dashboard } from './pages/Dashboard'
import { ClientDashboard } from './pages/ClientDashboard'
import { CampaignDetail } from './pages/CampaignDetail'
import { Analyst } from './pages/Analyst'
import { Settings } from './pages/Settings'
import { BlogpostJournalist } from './pages/BlogpostJournalist'
import { GoogleAdsGenerator } from './pages/GoogleAdsGenerator'
import { CRM } from './pages/CRM'
import { CRMDashboard } from './pages/CRMDashboard'
import { LeadDetail } from './pages/LeadDetail'
import Recommendations from './pages/Recommendations'
import OutcomesDashboard from './pages/OutcomesDashboard'
import Messages from './pages/Messages'
import { LeadProspector } from './pages/LeadProspector'
import Tasks from './pages/Tasks'
import { WebsiteBuilder } from './pages/WebsiteBuilder'
import { WebsitePreview } from './pages/WebsitePreview'
import { MediaGenerator } from './pages/MediaGenerator'
import { MetaDashboard } from './pages/MetaDashboard'
import { BEN } from './pages/BEN'
import { AutoDialer } from './pages/AutoDialer'
import { ActivityDashboard } from './pages/ActivityDashboard'
import { authApi } from './services/authApi'

// SaaS Platform imports
import { SaaSRegister } from './pages/saas/SaaSRegister'
import { SaaSDashboard } from './pages/saas/SaaSDashboard'
import { SaaSConnections } from './pages/saas/SaaSConnections'
import { SaaSProfile } from './pages/saas/SaaSProfile'
import SaaSCheckoutSuccess from './pages/saas/SaaSCheckoutSuccess'
import { MetaAccountPicker } from './pages/saas/MetaAccountPicker'
import { SaaSMetaDashboard } from './pages/saas/SaaSMetaDashboard'
import { SaaSProtectedRoute } from './components/saas/SaaSProtectedRoute'

// Route guard: Blocks reps from admin-only pages (used inside ProtectedRoute)
const RepGuard = ({ children }: { children: React.ReactNode }) => {
  if (authApi.isRep()) {
    return <Navigate to="/auto-dialer" replace />
  }
  return <>{children}</>
}

function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
        {/* Public routes - no authentication required */}
        <Route path="/" element={<Login />} />
        <Route path="/login" element={<Login />} />
        <Route path="/client-login" element={<ClientLogin />} />
        <Route path="/reset-password" element={<ResetPassword />} />

        {/* Protected routes - authentication required */}
        <Route path="/home" element={<ProtectedRoute><Home /></ProtectedRoute>} />
        <Route path="/database" element={<ProtectedRoute><RepGuard><Database /></RepGuard></ProtectedRoute>} />
        <Route path="/dashboard" element={<ProtectedRoute><RepGuard><Dashboard /></RepGuard></ProtectedRoute>} />
        <Route path="/client-dashboard" element={<ProtectedRoute><ClientDashboard /></ProtectedRoute>} />
        <Route path="/dashboard/campaign/:campaignId" element={<ProtectedRoute><RepGuard><CampaignDetail /></RepGuard></ProtectedRoute>} />
        <Route path="/analyst" element={<ProtectedRoute><RepGuard><Analyst /></RepGuard></ProtectedRoute>} />
        <Route path="/blogpost" element={<ProtectedRoute><RepGuard><BlogpostJournalist /></RepGuard></ProtectedRoute>} />
        <Route path="/googleads" element={<ProtectedRoute><RepGuard><GoogleAdsGenerator /></RepGuard></ProtectedRoute>} />

        {/* CRM - accessible to reps (but still requires auth) */}
        <Route path="/crm" element={<ProtectedRoute><CRM /></ProtectedRoute>} />
        <Route path="/crm/dashboard" element={<ProtectedRoute><CRMDashboard /></ProtectedRoute>} />
        <Route path="/crm/leads/:leadId" element={<ProtectedRoute><LeadDetail /></ProtectedRoute>} />

        <Route path="/recommendations" element={<ProtectedRoute><RepGuard><Recommendations /></RepGuard></ProtectedRoute>} />
        <Route path="/outcomes" element={<ProtectedRoute><RepGuard><OutcomesDashboard /></RepGuard></ProtectedRoute>} />
        <Route path="/settings" element={<ProtectedRoute><RepGuard><Settings /></RepGuard></ProtectedRoute>} />

        {/* Messages - accessible to reps (but still requires auth) */}
        <Route path="/messages" element={<ProtectedRoute><Messages /></ProtectedRoute>} />

        <Route path="/prospector" element={<ProtectedRoute><RepGuard><LeadProspector /></RepGuard></ProtectedRoute>} />

        {/* Tasks - accessible to reps (but still requires auth) */}
        <Route path="/tasks" element={<ProtectedRoute><Tasks /></ProtectedRoute>} />

        <Route path="/website-builder" element={<ProtectedRoute><RepGuard><WebsiteBuilder /></RepGuard></ProtectedRoute>} />
        <Route path="/website-preview/:websiteId" element={<ProtectedRoute><RepGuard><WebsitePreview /></RepGuard></ProtectedRoute>} />
        <Route path="/media-generator" element={<ProtectedRoute><RepGuard><ErrorBoundary><MediaGenerator /></ErrorBoundary></RepGuard></ProtectedRoute>} />
        <Route path="/meta-dashboard" element={<ProtectedRoute><RepGuard><MetaDashboard /></RepGuard></ProtectedRoute>} />

        {/* B.E.N. - accessible to reps (but still requires auth) */}
        <Route path="/ben" element={<ProtectedRoute><BEN /></ProtectedRoute>} />

        {/* Auto-Dialer - accessible to reps (but still requires auth) */}
        <Route path="/auto-dialer" element={<ProtectedRoute><AutoDialer /></ProtectedRoute>} />

        {/* Activity Dashboard - admin only */}
        <Route path="/activity" element={<ProtectedRoute><RepGuard><ActivityDashboard /></RepGuard></ProtectedRoute>} />

        {/* SaaS Platform routes */}
        <Route path="/saas/register" element={<SaaSRegister />} />
        {/* Redirect /saas/login to unified login - all users login the same way */}
        <Route path="/saas/login" element={<Navigate to="/login" replace />} />
        <Route path="/saas/dashboard" element={<SaaSProtectedRoute><SaaSDashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/connections" element={<SaaSProtectedRoute><SaaSConnections /></SaaSProtectedRoute>} />
        <Route path="/saas/profile" element={<SaaSProtectedRoute><SaaSProfile /></SaaSProtectedRoute>} />
        <Route path="/saas/billing/success" element={<SaaSProtectedRoute><SaaSCheckoutSuccess /></SaaSProtectedRoute>} />
        <Route path="/saas/meta-accounts" element={<SaaSProtectedRoute><MetaAccountPicker /></SaaSProtectedRoute>} />

        {/* SaaS App routes - same components but with SaaS auth */}
        <Route path="/saas/analyst" element={<SaaSProtectedRoute><Analyst /></SaaSProtectedRoute>} />
        <Route path="/saas/analytics" element={<SaaSProtectedRoute><Dashboard /></SaaSProtectedRoute>} />
        <Route path="/saas/meta" element={<SaaSProtectedRoute><SaaSMetaDashboard /></SaaSProtectedRoute>} />

        {/* Fallback - redirect to login */}
        <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  )
}

export default App

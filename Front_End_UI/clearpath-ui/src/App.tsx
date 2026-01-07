import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
import { ToastProvider } from './components/ui/Toast'
import { Login } from './pages/Login'
import { ClientLogin } from './pages/ClientLogin'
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
import { authApi } from './services/authApi'

// Route guard: Blocks reps from admin-only pages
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
        <Route path="/" element={<Login />} />
        <Route path="/login" element={<Login />} />
        <Route path="/client-login" element={<ClientLogin />} />
        <Route path="/home" element={<Home />} />
        <Route path="/database" element={<RepGuard><Database /></RepGuard>} />
        <Route path="/dashboard" element={<RepGuard><Dashboard /></RepGuard>} />
        <Route path="/client-dashboard" element={<RepGuard><ClientDashboard /></RepGuard>} />
        <Route path="/dashboard/campaign/:campaignId" element={<RepGuard><CampaignDetail /></RepGuard>} />
        <Route path="/analyst" element={<RepGuard><Analyst /></RepGuard>} />
        <Route path="/blogpost" element={<RepGuard><BlogpostJournalist /></RepGuard>} />
        <Route path="/googleads" element={<RepGuard><GoogleAdsGenerator /></RepGuard>} />
        {/* CRM - accessible to reps */}
        <Route path="/crm" element={<CRM />} />
        <Route path="/crm/dashboard" element={<CRMDashboard />} />
        <Route path="/crm/leads/:leadId" element={<LeadDetail />} />
        <Route path="/recommendations" element={<RepGuard><Recommendations /></RepGuard>} />
        <Route path="/outcomes" element={<RepGuard><OutcomesDashboard /></RepGuard>} />
        <Route path="/settings" element={<RepGuard><Settings /></RepGuard>} />
        {/* Messages - accessible to reps */}
        <Route path="/messages" element={<Messages />} />
        <Route path="/prospector" element={<RepGuard><LeadProspector /></RepGuard>} />
        {/* Tasks - accessible to reps */}
        <Route path="/tasks" element={<Tasks />} />
        <Route path="/website-builder" element={<RepGuard><WebsiteBuilder /></RepGuard>} />
        <Route path="/website-preview/:websiteId" element={<RepGuard><WebsitePreview /></RepGuard>} />
        <Route path="/media-generator" element={<RepGuard><ErrorBoundary><MediaGenerator /></ErrorBoundary></RepGuard>} />
        <Route path="/meta-dashboard" element={<RepGuard><MetaDashboard /></RepGuard>} />
        {/* B.E.N. - accessible to reps */}
        <Route path="/ben" element={<BEN />} />
        {/* Auto-Dialer - accessible to reps */}
        <Route path="/auto-dialer" element={<AutoDialer />} />
        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  )
}

export default App

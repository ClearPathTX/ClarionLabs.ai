import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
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

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Login />} />
        <Route path="/login" element={<Login />} />
        <Route path="/client-login" element={<ClientLogin />} />
        <Route path="/home" element={<Home />} />
        <Route path="/database" element={<Database />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/client-dashboard" element={<ClientDashboard />} />
        <Route path="/dashboard/campaign/:campaignId" element={<CampaignDetail />} />
        <Route path="/analyst" element={<Analyst />} />
        <Route path="/blogpost" element={<BlogpostJournalist />} />
        <Route path="/googleads" element={<GoogleAdsGenerator />} />
        <Route path="/crm" element={<CRM />} />
        <Route path="/crm/dashboard" element={<CRMDashboard />} />
        <Route path="/crm/leads/:leadId" element={<LeadDetail />} />
        <Route path="/recommendations" element={<Recommendations />} />
        <Route path="/outcomes" element={<OutcomesDashboard />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/messages" element={<Messages />} />
        <Route path="/prospector" element={<LeadProspector />} />
        <Route path="/tasks" element={<Tasks />} />
        <Route path="/website-builder" element={<WebsiteBuilder />} />
        <Route path="/website-preview/:websiteId" element={<WebsitePreview />} />
        <Route path="/media-generator" element={<ErrorBoundary><MediaGenerator /></ErrorBoundary>} />
        <Route path="/meta-dashboard" element={<MetaDashboard />} />
        <Route path="/ben" element={<BEN />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App

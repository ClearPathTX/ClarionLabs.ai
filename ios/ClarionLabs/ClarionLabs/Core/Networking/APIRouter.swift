import Foundation

/// Every API endpoint expressed as an enum case.
/// Each case knows its HTTP method, path, query params, and body.
enum APIRouter: Sendable {

    // MARK: - Configuration

    static var baseURL: URL {
        APIEnvironment.current.baseURL
    }

    // MARK: - Auth

    case login(email: String, password: String)
    case saasLogin(email: String, password: String)
    case saasDemoLogin
    case register(email: String, password: String, firstName: String, lastName: String, companyName: String, baaAccepted: Bool)
    case refreshToken(refreshToken: String)
    case logout(refreshToken: String?)
    case profile
    case saasProfile
    case resendVerification(email: String)
    case forgotPassword(email: String)
    case resetPassword(token: String, newPassword: String)
    case changePassword(currentPassword: String, newPassword: String)
    case organizations

    // MARK: - SynthReport Dashboard

    case synthKPIs(startDate: String?, endDate: String?)
    case synthCampaigns(startDate: String?, endDate: String?, channel: String?)
    case synthLeads(startDate: String?, endDate: String?, page: Int, pageSize: Int)
    case synthWeekly(startDate: String?, endDate: String?)
    case synthOverview(startDate: String, endDate: String)
    case synthAvailableTabs
    case synthGoogleSummary(startDate: String?, endDate: String?)
    case synthMetaSummary(startDate: String?, endDate: String?)
    case synthMetaDemographics(startDate: String?, endDate: String?)
    case synthMetaCreatives(startDate: String?, endDate: String?)
    case synthGoogleKeywords(startDate: String?, endDate: String?)
    case synthSFLeadsBatch(startDate: String?, endDate: String?, owner: String?, stage: String?, sourceGroup: String?)
    case synthSFOppsBatch(startDate: String?, endDate: String?, owner: String?, stage: String?, sourceGroup: String?)
    case synthSFLeadsSourceGroupDetail(groupName: String, startDate: String?, endDate: String?)
    case synthSFOppsSourceGroupDetail(groupName: String, startDate: String?, endDate: String?)
    case synthTakeaways(reportType: String)
    case synthListViews(reportType: String?)
    case synthCreateView(body: SynthSavedViewCreate)
    case synthUpdateView(viewId: Int, body: SynthSavedViewUpdate)
    case synthDeleteView(viewId: Int)

    // MARK: - CTM Dashboard

    case ctmKPIs(days: Int?, startDate: String?, endDate: String?)
    case ctmVolumeTrend(days: Int?, startDate: String?, endDate: String?)
    case ctmCallStatus(days: Int?, startDate: String?, endDate: String?)
    case ctmOutcomes(days: Int?, startDate: String?, endDate: String?)
    case ctmAgents(days: Int?, startDate: String?, endDate: String?)
    case ctmAgentProfile(agentName: String, days: Int?, startDate: String?, endDate: String?)
    case ctmGeo(days: Int?, startDate: String?, endDate: String?)
    case ctmTopKeywords(days: Int?, startDate: String?, endDate: String?)
    case ctmCalls(days: Int?, startDate: String?, endDate: String?, page: Int, pageSize: Int, callStatus: String?, agentName: String?)
    case ctmAll(days: Int?, startDate: String?, endDate: String?)
    case ctmTrackingSources(days: Int?, startDate: String?, endDate: String?, limit: Int?)
    case ctmTrackingNumbers(days: Int?, startDate: String?, endDate: String?, limit: Int?)
    case ctmAttribution(days: Int?, startDate: String?, endDate: String?, limit: Int?)
    case ctmLikelihood(days: Int?, startDate: String?, endDate: String?)
    case ctmFirstCall(days: Int?, startDate: String?, endDate: String?)

    // MARK: - Google Ads Analytics

    case analyticsKPIs(days: Int?, campaignIds: String?, startDate: String?, endDate: String?)
    case analyticsCampaigns(days: Int?, campaignIds: String?, startDate: String?, endDate: String?)
    case analyticsTimeseries(days: Int?, campaignIds: String?, startDate: String?, endDate: String?)
    case analyticsLandingPages(days: Int?, campaignIds: String?, startDate: String?, endDate: String?)
    case analyticsFacilities
    case analyticsCampaignDetails(campaignId: Int, days: Int?)

    // MARK: - CRM

    case crmLeads(page: Int, pageSize: Int, status: String?, search: String?, sortBy: String?, sortOrder: String?, dateFrom: String?, dateTo: String?, assignedTo: Int?, vobVerified: Bool?, admitted: Bool?, campaignId: Int?, leadSource: String?, includeDeleted: Bool?)
    case crmLeadDetail(leadId: Int)
    case crmCreateLead(body: LeadCreateRequest)
    case crmUpdateLead(leadId: Int, body: LeadUpdateRequest)
    case crmBulkUpdate(leadIds: [Int], updates: [String: String])
    case crmBulkEdit(leadIds: [Int], body: BulkEditRequest)
    case crmBulkDelete(leadIds: [Int])
    case crmLeadCalls(leadId: Int)
    case crmCalls(callOutcome: String?, dateFrom: String?, dateTo: String?, limit: Int?)
    case crmAnalyticsOverview(dateFrom: String?, dateTo: String?)
    case crmAnalyticsFunnel(dateFrom: String?, dateTo: String?)
    case crmAnalyticsCampaigns(days: Int?, dateFrom: String?, dateTo: String?)
    case crmAnalyticsCallAnalytics(dateFrom: String?, dateTo: String?)
    case crmAnalyticsGeographic(dateFrom: String?, dateTo: String?)
    case crmResponseMetricsCTMFirstCalls(days: Int?)
    case crmFilterStatuses
    case crmFilterSources
    case crmFilterCallOutcomes
    case crmDeleteLead(leadId: Int)
    case crmRestoreLead(leadId: Int)

    // MARK: - CRM Notes

    case crmLeadNotes(leadId: Int, noteType: String?, pinnedOnly: Bool?, page: Int?, pageSize: Int?)
    case crmCreateNote(leadId: Int, content: String, noteType: String?, isPinned: Bool?, parentNoteId: String?)
    case crmUpdateNote(leadId: Int, noteId: String, content: String?, isPinned: Bool?)
    case crmDeleteNote(leadId: Int, noteId: String)

    // MARK: - CRM Tasks

    case crmLeadTasks(leadId: Int, status: String?, includeDone: Bool?, page: Int?, pageSize: Int?)
    case crmCreateTask(leadId: Int, body: TaskCreateRequest)
    case crmUpdateTask(leadId: Int, taskId: Int, body: TaskUpdateRequest)
    case crmDeleteTask(leadId: Int, taskId: Int)
    case crmMyTasks(status: String?, bucket: String?, overdueOnly: Bool?, page: Int?, pageSize: Int?)
    case crmTaskStats

    // MARK: - CRM SMS

    case crmSendSMS(leadId: Int, message: String, toPhone: String?)
    case crmRunVobCheck(leadId: Int, body: RunVobCheckRequest)
    case crmLeadBenEligibility(leadId: Int)

    // MARK: - CRM Team

    case crmTeam

    // MARK: - Meta Leads (Power Dialer)

    case metaLeads(page: Int?, pageSize: Int?, search: String?, dialerStatus: String?, state: String?, campaignId: String?, dateFrom: String?, dateTo: String?)
    case metaLeadDetail(leadId: Int)
    case metaLeadUpdate(leadId: Int, body: MetaLeadUpdateRequest)
    case metaLeadStatusUpdate(leadId: Int, status: String)
    case metaLeadStats

    // MARK: - Meta Ads Dashboard

    case metaAccounts
    case metaKPIs(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaFunnel(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaCampaigns(days: Int?, status: String?, accountId: String?, campaignId: String?, minSpend: Double?)
    case metaTopCampaigns(days: Int?, limit: Int?, accountId: String?, campaignId: String?)
    case metaCampaignsPacing(accountId: String?)
    case metaTopAdsLeads(limit: Int?, startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaTopAdsEfficiency(limit: Int?, startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaTimeseries(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsAge(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsGender(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsStates(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsAgeGenderHeatmap(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsInterest(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsLocation(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsPlatform(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsCities(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsRadius(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaDemographicsDMA(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaCreativeCTA(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaCreativeQuality(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaCreativeDayOfWeek(startDate: String?, endDate: String?, accountId: String?, campaignId: String?)
    case metaMediaGallery(accountId: String, limit: Int?)
    case metaImagePerformance(accountId: String, imageHash: String, startDate: String?, endDate: String?)

    // MARK: - AI Analyst (SSE — handled via SSEClient, but route defined here)

    case analystChatStream(message: String, conversationHistory: [[String: String]]?, conversationId: Int?)

    // MARK: - Team Messaging

    case dmConversations
    case dmMessages(userId: Int, limit: Int?, beforeId: Int?)
    case dmSend(userId: Int, content: String)
    case dmMarkRead(messageId: Int)
    case dmMarkAllRead(userId: Int)
    case chatRooms
    case chatRoomDetail(roomId: Int)
    case chatRoomCreate(name: String, description: String?, isPrivate: Bool, memberIds: [Int])
    case chatRoomMessages(roomId: Int)
    case chatRoomSend(roomId: Int, content: String)
    case chatRoomMarkRead(roomId: Int)
    case messagingUnread
    case messagingUserSearch(query: String)

    // MARK: - SMS / iMessage

    case smsConversations(search: String?, hasUnread: Bool?, skip: Int?, limit: Int?)
    case smsMessages(leadId: Int, skip: Int?, limit: Int?)
    case smsSend(leadId: Int, content: String, mediaUrl: String?)
    case smsMarkRead(leadId: Int)
    case smsStats

    // MARK: - Facebook Messenger

    case fbConversations(search: String?, hasUnread: Bool?, skip: Int?, limit: Int?)
    case fbMessages(leadId: Int, skip: Int?, limit: Int?)
    case fbSend(leadId: Int, content: String)
    case fbMarkRead(leadId: Int)
    case fbStats

    // MARK: - B.E.N.

    case benPatients(skip: Int?, limit: Int?)
    case benPatientDetail(patientId: String)
    case benCreatePatient(body: PatientCreateRequest)
    case benUpdatePatient(patientId: String, body: PatientUpdateRequest)
    case benDeletePatient(patientId: String)
    case benCreatePolicy(body: PolicyCreateRequest)
    case benUpdatePolicy(policyId: String, body: PolicyUpdateRequest)
    case benDeletePolicy(policyId: String)
    case benEligibilityCheck(body: EligibilityCheckRequest)
    case benEligibilityChecks(skip: Int?, limit: Int?, status: String?, patientId: String?, payerName: String?)
    case benCheckDetail(checkId: String)
    case benSmartVerify(body: SmartVerifyRequest)
    case benPayerSearch(query: String, limit: Int?)
    case benPayersAll
    case benExportJSON(checkId: String)
    case benExportCSV(checkId: String)
    case benExportPDF(checkId: String)
    case benAnalyticsDashboard(days: Int?, dateFrom: String?, dateTo: String?)
    case benCheckNotes(checkId: String)
    case benAddCheckNote(checkId: String, content: String)

    // MARK: - CRM Call Notes Analytics

    case crmCallNotesAnalytics(days: Int?, includeTrends: Bool?)
    case crmCallNotesTimeseries(days: Int?, interval: String?)
    case crmCallNotesBarriers(days: Int?)
    case crmCallNotesTrends
    case crmCallNotesPatterns(days: Int?)

    // MARK: - Team Management

    case teamMembers
    case teamInvite(email: String, role: String)
    case teamInvitations
    case teamRevokeInvitation(invitationId: String)
    case teamUpdateRole(memberId: String, role: String)
    case teamRemoveMember(memberId: String)

    // MARK: - Data Sync

    case syncStatus
    case syncMetrics
    case syncHealth
    case syncAccounts
    case syncJobs(platform: String?, status: String?, limit: Int?)

    // MARK: - CRM Export & Related

    case crmExportCSV(status: String?, search: String?, dateFrom: String?, dateTo: String?, assignedTo: Int?, vobVerified: Bool?, admitted: Bool?, campaignId: Int?, leadSource: String?)
    case crmRelatedLeads(leadId: Int)

    // MARK: - Connections

    case connectionsStatus

    // MARK: - Notifications

    case notifications(limit: Int?, unreadOnly: Bool?, notificationType: String?)
    case notificationStats
    case markNotificationRead(notificationId: Int)
    case markAllNotificationsRead

    // MARK: - Push

    case registerDeviceToken(deviceToken: String, deviceId: String)

    // MARK: - Billing (SaaS, admin-only)

    case billingSubscription
    case billingHistory
    case billingPlans
    case billingCustomerPortal(returnUrl: String)

    // MARK: - Token Usage (SaaS)

    case usageSummary(days: Int?)
    case usageByEndpoint(days: Int?)
    case usageByModel(days: Int?)
    case usageDailyTrend(days: Int?)
    case usageAdminSummary(days: Int?)
    case usageAdminByUser(days: Int?)

    // MARK: - SaaS Org Settings & Features

    case saasFeatures
    case saasOrgSettings
    case saasUpdateOrgSettings(body: OrgSettingsUpdate)
    case saasBAAStatus
    case saasBAAAccept

    // MARK: - URL Request Builder

    var method: HTTPMethod {
        switch self {
        case .login, .saasLogin, .saasDemoLogin, .register, .refreshToken, .logout(_), .resendVerification,
             .forgotPassword, .resetPassword, .changePassword,
             .crmCreateLead, .crmBulkUpdate, .crmBulkEdit, .crmRestoreLead, .crmCreateNote, .crmCreateTask,
             .crmSendSMS, .crmRunVobCheck,
             .metaLeadStatusUpdate,
             .analystChatStream,
             .dmSend, .dmMarkAllRead, .chatRoomCreate, .chatRoomSend,
             .smsSend, .smsMarkRead,
             .fbSend, .fbMarkRead,
             .benCreatePatient, .benCreatePolicy, .benEligibilityCheck,
             .benSmartVerify, .benAddCheckNote,
             .markAllNotificationsRead, .registerDeviceToken,
             .teamInvite,
             .billingCustomerPortal, .saasBAAAccept,
             .synthCreateView:
            return .POST
        case .crmUpdateLead, .crmUpdateNote, .crmUpdateTask,
             .metaLeadUpdate,
             .dmMarkRead, .chatRoomMarkRead, .markNotificationRead:
            return .PATCH
        case .teamUpdateRole, .saasUpdateOrgSettings, .synthUpdateView:
            return .PUT
        case .crmDeleteLead, .crmDeleteNote, .crmDeleteTask,
             .crmBulkDelete,
             .benDeletePatient, .benDeletePolicy,
             .teamRevokeInvitation, .teamRemoveMember,
             .synthDeleteView:
            return .DELETE
        case .benUpdatePatient, .benUpdatePolicy:
            return .PATCH
        default:
            return .GET
        }
    }

    var path: String {
        switch self {
        // Auth
        case .login: return "/auth/login"
        case .saasLogin: return "/saas/login"
        case .saasDemoLogin: return "/saas/demo-login"
        case .register: return "/saas/register"
        case .refreshToken: return "/saas/refresh"
        case .logout(_): return "/saas/logout"
        case .profile: return "/auth/me"
        case .saasProfile: return "/saas/profile"
        case .resendVerification: return "/saas/resend-verification"
        case .forgotPassword: return "/saas/forgot-password"
        case .resetPassword: return "/saas/reset-password"
        case .changePassword: return "/saas/profile/password"
        case .organizations: return "/saas/organizations"

        // SynthReport
        case .synthKPIs: return "/synth-report/kpis"
        case .synthCampaigns: return "/synth-report/campaigns"
        case .synthLeads: return "/synth-report/leads"
        case .synthWeekly: return "/synth-report/weekly"
        case .synthOverview: return "/synth-report/overview"
        case .synthAvailableTabs: return "/synth-report/available-tabs"
        case .synthGoogleSummary: return "/synth-report/google/summary"
        case .synthMetaSummary: return "/synth-report/meta/summary"
        case .synthMetaDemographics: return "/synth-report/meta/demographics"
        case .synthMetaCreatives: return "/synth-report/meta/creatives"
        case .synthGoogleKeywords: return "/synth-report/google/keywords"
        case .synthSFLeadsBatch: return "/synth-report/sf-leads/batch"
        case .synthSFOppsBatch: return "/synth-report/sf-opps/batch"
        case .synthSFLeadsSourceGroupDetail: return "/synth-report/sf-leads/source-group-detail"
        case .synthSFOppsSourceGroupDetail: return "/synth-report/sf-opps/source-group-detail"
        case .synthTakeaways: return "/synth-report/takeaways"
        case .synthListViews, .synthCreateView: return "/synth-report/views"
        case .synthUpdateView(let id, _), .synthDeleteView(let id): return "/synth-report/views/\(id)"

        // CTM
        case .ctmKPIs: return "/ctm-dashboard/kpis"
        case .ctmVolumeTrend: return "/ctm-dashboard/volume-trend"
        case .ctmCallStatus: return "/ctm-dashboard/call-status"
        case .ctmOutcomes: return "/ctm-dashboard/outcomes"
        case .ctmAgents: return "/ctm-dashboard/agents"
        case .ctmAgentProfile(let name, _, _, _): return "/ctm-dashboard/agents/\(name)"
        case .ctmGeo: return "/ctm-dashboard/geo"
        case .ctmTopKeywords: return "/ctm-dashboard/top-keywords"
        case .ctmCalls: return "/ctm-dashboard/calls"
        case .ctmAll: return "/ctm-dashboard/all"
        case .ctmTrackingSources: return "/ctm-dashboard/tracking-sources"
        case .ctmTrackingNumbers: return "/ctm-dashboard/tracking-numbers"
        case .ctmAttribution: return "/ctm-dashboard/attribution"
        case .ctmLikelihood: return "/ctm-dashboard/likelihood"
        case .ctmFirstCall: return "/ctm-dashboard/first-call"

        // Analytics
        case .analyticsKPIs: return "/analytics/kpis"
        case .analyticsCampaigns: return "/analytics/campaigns"
        case .analyticsTimeseries: return "/analytics/timeseries"
        case .analyticsLandingPages: return "/analytics/landing-pages"
        case .analyticsFacilities: return "/analytics/facilities"
        case .analyticsCampaignDetails(let cid, _): return "/analytics/campaigns/\(cid)/details"

        // CRM
        case .crmLeads: return "/crm/leads"
        case .crmLeadDetail(let id): return "/crm/leads/\(id)"
        case .crmCreateLead: return "/crm/leads"
        case .crmUpdateLead(let id, _): return "/crm/leads/\(id)/status"
        case .crmBulkUpdate: return "/crm/leads/bulk-update"
        case .crmBulkEdit: return "/crm/leads/bulk-update"
        case .crmBulkDelete: return "/crm/leads/bulk"
        case .crmLeadCalls(let id): return "/crm/leads/\(id)/calls"
        case .crmCalls: return "/crm/calls"
        case .crmAnalyticsOverview: return "/crm/analytics/overview"
        case .crmAnalyticsFunnel: return "/crm/analytics/funnel"
        case .crmAnalyticsCampaigns: return "/crm/analytics/campaigns"
        case .crmAnalyticsCallAnalytics: return "/crm/analytics/call-analytics"
        case .crmAnalyticsGeographic: return "/crm/analytics/geographic"
        case .crmResponseMetricsCTMFirstCalls: return "/crm/response-metrics/ctm-first-calls"
        case .crmFilterStatuses: return "/crm/filters/statuses"
        case .crmFilterSources: return "/crm/filters/sources"
        case .crmFilterCallOutcomes: return "/crm/filters/call-outcomes"
        case .crmDeleteLead(let id): return "/crm/leads/\(id)"
        case .crmRestoreLead(let id): return "/crm/leads/\(id)/restore"

        // CRM Notes
        case .crmLeadNotes(let id, _, _, _, _): return "/crm/leads/\(id)/notes"
        case .crmCreateNote(let id, _, _, _, _): return "/crm/leads/\(id)/notes"
        case .crmUpdateNote(let leadId, let noteId, _, _): return "/crm/leads/\(leadId)/notes/\(noteId)"
        case .crmDeleteNote(let leadId, let noteId): return "/crm/leads/\(leadId)/notes/\(noteId)"

        // CRM Tasks
        case .crmLeadTasks(let id, _, _, _, _): return "/crm/leads/\(id)/tasks"
        case .crmCreateTask(let id, _): return "/crm/leads/\(id)/tasks"
        case .crmUpdateTask(let leadId, let taskId, _): return "/crm/leads/\(leadId)/tasks/\(taskId)"
        case .crmDeleteTask(let leadId, let taskId): return "/crm/leads/\(leadId)/tasks/\(taskId)"
        case .crmMyTasks: return "/crm/tasks/my"
        case .crmTaskStats: return "/crm/tasks/stats"

        // CRM SMS
        case .crmSendSMS(let id, _, _): return "/crm/leads/\(id)/sms"
        case .crmRunVobCheck(let id, _): return "/crm/leads/\(id)/run-vob-check"
        case .crmLeadBenEligibility(let id): return "/crm/leads/\(id)/ben-eligibility"

        // CRM Team
        case .crmTeam: return "/crm/team"

        // Meta Leads
        case .metaLeads: return "/power-dialer-leads/"
        case .metaLeadDetail(let id): return "/power-dialer-leads/\(id)"
        case .metaLeadUpdate(let id, _): return "/power-dialer-leads/\(id)"
        case .metaLeadStatusUpdate(let id, _): return "/power-dialer-leads/\(id)/status"
        case .metaLeadStats: return "/power-dialer-leads/stats"

        // Meta Ads
        case .metaAccounts: return "/meta/accounts"
        case .metaKPIs: return "/meta/kpis"
        case .metaFunnel: return "/meta/funnel"
        case .metaCampaigns: return "/meta/campaigns"
        case .metaTopCampaigns: return "/meta/campaigns/top"
        case .metaCampaignsPacing: return "/meta/campaigns/pacing"
        case .metaTopAdsLeads: return "/meta/ads/top/leads"
        case .metaTopAdsEfficiency: return "/meta/ads/top/efficiency"
        case .metaTimeseries: return "/meta/timeseries"
        case .metaDemographicsAge: return "/meta/demographics/age"
        case .metaDemographicsGender: return "/meta/demographics/gender"
        case .metaDemographicsStates: return "/meta/demographics/states"
        case .metaDemographicsAgeGenderHeatmap: return "/meta/demographics/age-gender-heatmap"
        case .metaDemographicsInterest: return "/meta/demographics/interest"
        case .metaDemographicsLocation: return "/meta/demographics/location"
        case .metaDemographicsPlatform: return "/meta/demographics/platform"
        case .metaDemographicsCities: return "/meta/demographics/cities"
        case .metaDemographicsRadius: return "/meta/demographics/cities-by-radius"
        case .metaDemographicsDMA: return "/meta/demographics/dma"
        case .metaCreativeCTA: return "/meta/creative/cta-performance"
        case .metaCreativeQuality: return "/meta/creative/quality-rankings"
        case .metaCreativeDayOfWeek: return "/meta/creative/day-of-week-heatmap"
        case .metaMediaGallery(let acc, _): return "/meta/media/gallery/\(acc)"
        case .metaImagePerformance(let acc, let hash, _, _): return "/meta/image/performance/\(acc)/\(hash)"

        // Analyst
        case .analystChatStream: return "/analyst/chat/stream"

        // Team Messaging
        case .dmConversations: return "/messaging/dm/conversations"
        case .dmMessages(let userId, _, _): return "/messaging/dm/\(userId)"
        case .dmSend(let userId, _): return "/messaging/dm/\(userId)"
        case .dmMarkRead(let msgId): return "/messaging/dm/\(msgId)/read"
        case .dmMarkAllRead(let userId): return "/messaging/dm/\(userId)/read-all"
        case .chatRooms: return "/messaging/rooms"
        case .chatRoomDetail(let id): return "/messaging/rooms/\(id)"
        case .chatRoomCreate: return "/messaging/rooms"
        case .chatRoomMessages(let id): return "/messaging/rooms/\(id)/messages"
        case .chatRoomSend(let id, _): return "/messaging/rooms/\(id)/messages"
        case .chatRoomMarkRead(let id): return "/messaging/rooms/\(id)/read"
        case .messagingUnread: return "/messaging/unread"
        case .messagingUserSearch: return "/messaging/users/search"

        // SMS
        case .smsConversations: return "/messenger/conversations"
        case .smsMessages(let id, _, _): return "/messenger/conversations/\(id)/messages"
        case .smsSend(let id, _, _): return "/messenger/conversations/\(id)/send"
        case .smsMarkRead(let id): return "/messenger/conversations/\(id)/read"
        case .smsStats: return "/messenger/stats"

        // FB Messenger
        case .fbConversations: return "/fb-messenger/conversations"
        case .fbMessages(let id, _, _): return "/fb-messenger/conversations/\(id)/messages"
        case .fbSend(let id, _): return "/fb-messenger/conversations/\(id)/send"
        case .fbMarkRead(let id): return "/fb-messenger/conversations/\(id)/read"
        case .fbStats: return "/fb-messenger/stats"

        // B.E.N.
        case .benPatients: return "/ben/patients"
        case .benPatientDetail(let id): return "/ben/patients/\(id)"
        case .benCreatePatient: return "/ben/patients"
        case .benUpdatePatient(let id, _): return "/ben/patients/\(id)"
        case .benDeletePatient(let id): return "/ben/patients/\(id)"
        case .benCreatePolicy: return "/ben/policies"
        case .benUpdatePolicy(let id, _): return "/ben/policies/\(id)"
        case .benDeletePolicy(let id): return "/ben/policies/\(id)"
        case .benEligibilityCheck: return "/ben/eligibility/check"
        case .benEligibilityChecks: return "/ben/eligibility/checks"
        case .benCheckDetail(let id): return "/ben/eligibility/checks/\(id)"
        case .benSmartVerify: return "/ben/smart-verify"
        case .benPayerSearch: return "/ben/payers/search"
        case .benPayersAll: return "/ben/payers/all"
        case .benExportJSON(let id): return "/ben/eligibility/checks/\(id)/export/json"
        case .benExportCSV(let id): return "/ben/eligibility/checks/\(id)/export/csv"
        case .benExportPDF(let id): return "/ben/eligibility/checks/\(id)/export/pdf"
        case .benAnalyticsDashboard: return "/ben/analytics/dashboard"
        case .benCheckNotes(let id): return "/ben/eligibility/checks/\(id)/notes"
        case .benAddCheckNote(let id, _): return "/ben/eligibility/checks/\(id)/notes"

        // Team Management
        case .teamMembers: return "/saas/members"
        case .teamInvite: return "/saas/invitations"
        case .teamInvitations: return "/saas/invitations"
        case .teamRevokeInvitation(let id): return "/saas/invitations/\(id)"
        case .teamUpdateRole(let id, _): return "/saas/members/\(id)/role"
        case .teamRemoveMember(let id): return "/saas/members/\(id)"

        // Data Sync
        case .syncStatus: return "/saas/sync/status"
        case .syncMetrics: return "/saas/sync/metrics"
        case .syncHealth: return "/saas/sync/health"
        case .syncAccounts: return "/saas/sync/accounts"
        case .syncJobs: return "/saas/sync/jobs"

        // CRM Export & Related
        case .crmExportCSV: return "/crm/leads/export/csv"
        case .crmRelatedLeads(let id): return "/crm/leads/\(id)/related"

        // Connections
        case .connectionsStatus: return "/saas/connections/status"

        // Call Notes Analytics
        case .crmCallNotesAnalytics: return "/crm/call-notes/analytics"
        case .crmCallNotesTimeseries: return "/crm/call-notes/timeseries"
        case .crmCallNotesBarriers: return "/crm/call-notes/barriers"
        case .crmCallNotesTrends: return "/crm/call-notes/trends"
        case .crmCallNotesPatterns: return "/crm/call-notes/patterns"

        // Notifications
        case .notifications: return "/notifications"
        case .notificationStats: return "/notifications/stats"
        case .markNotificationRead(let id): return "/notifications/\(id)/read"
        case .markAllNotificationsRead: return "/notifications/mark-all-read"

        // Push
        case .registerDeviceToken: return "/saas/device-token"

        // Billing
        case .billingSubscription: return "/saas/billing/subscription"
        case .billingHistory: return "/saas/billing/history"
        case .billingPlans: return "/saas/billing/plans"
        case .billingCustomerPortal: return "/saas/billing/customer-portal"

        // Token Usage
        case .usageSummary: return "/token-usage/summary"
        case .usageByEndpoint: return "/token-usage/by-endpoint"
        case .usageByModel: return "/token-usage/by-model"
        case .usageDailyTrend: return "/token-usage/daily-trend"
        case .usageAdminSummary: return "/token-usage/admin/summary"
        case .usageAdminByUser: return "/token-usage/admin/by-user"

        // SaaS Org Settings
        case .saasFeatures: return "/saas/features"
        case .saasOrgSettings: return "/saas/settings"
        case .saasUpdateOrgSettings: return "/saas/settings"
        case .saasBAAStatus: return "/saas/baa/status"
        case .saasBAAAccept: return "/saas/baa/accept"
        }
    }

    var queryItems: [URLQueryItem]? {
        var items: [URLQueryItem] = []

        func add(_ name: String, _ value: String?) {
            if let value { items.append(URLQueryItem(name: name, value: value)) }
        }
        func addInt(_ name: String, _ value: Int?) {
            if let value { items.append(URLQueryItem(name: name, value: String(value))) }
        }
        func addBool(_ name: String, _ value: Bool?) {
            if let value { items.append(URLQueryItem(name: name, value: value ? "true" : "false")) }
        }
        func addDouble(_ name: String, _ value: Double?) {
            if let value { items.append(URLQueryItem(name: name, value: String(value))) }
        }

        switch self {
        // SynthReport
        case .synthOverview(let s, let e):
            add("start_date", s); add("end_date", e)
        case .synthKPIs(let s, let e),
             .synthWeekly(let s, let e), .synthGoogleSummary(let s, let e),
             .synthMetaSummary(let s, let e), .synthMetaDemographics(let s, let e),
             .synthMetaCreatives(let s, let e), .synthGoogleKeywords(let s, let e):
            add("start_date", s); add("end_date", e)
        case .synthSFLeadsBatch(let s, let e, let owner, let stage, let sg),
             .synthSFOppsBatch(let s, let e, let owner, let stage, let sg):
            add("start_date", s); add("end_date", e)
            add("owner", owner); add("stage", stage); add("source_group", sg)
        case .synthCampaigns(let s, let e, let ch):
            add("start_date", s); add("end_date", e); add("channel", ch)
        case .synthLeads(let s, let e, let p, let ps):
            add("start_date", s); add("end_date", e); addInt("page", p); addInt("page_size", ps)
        case .synthTakeaways(let reportType):
            add("report_type", reportType)
        case .synthSFLeadsSourceGroupDetail(let gn, let s, let e),
             .synthSFOppsSourceGroupDetail(let gn, let s, let e):
            add("group_name", gn); add("start_date", s); add("end_date", e)
        case .synthListViews(let reportType):
            add("report_type", reportType)

        // CTM
        case .ctmKPIs(let d, let s, let e), .ctmVolumeTrend(let d, let s, let e),
             .ctmCallStatus(let d, let s, let e), .ctmOutcomes(let d, let s, let e),
             .ctmAgents(let d, let s, let e), .ctmGeo(let d, let s, let e),
             .ctmTopKeywords(let d, let s, let e), .ctmAll(let d, let s, let e),
             .ctmLikelihood(let d, let s, let e), .ctmFirstCall(let d, let s, let e):
            addInt("days", d); add("start_date", s); add("end_date", e)
        case .ctmAgentProfile(_, let d, let s, let e):
            addInt("days", d); add("start_date", s); add("end_date", e)
        case .ctmCalls(let d, let s, let e, let p, let ps, let cs, let an):
            addInt("days", d); add("start_date", s); add("end_date", e)
            addInt("page", p); addInt("page_size", ps)
            add("call_status", cs); add("agent_name", an)
        case .ctmTrackingSources(let d, let s, let e, let lim),
             .ctmTrackingNumbers(let d, let s, let e, let lim),
             .ctmAttribution(let d, let s, let e, let lim):
            addInt("days", d); add("start_date", s); add("end_date", e); addInt("limit", lim)

        // Analytics
        case .analyticsKPIs(let d, let c, let s, let e),
             .analyticsCampaigns(let d, let c, let s, let e),
             .analyticsTimeseries(let d, let c, let s, let e),
             .analyticsLandingPages(let d, let c, let s, let e):
            addInt("days", d); add("campaign_ids", c); add("start_date", s); add("end_date", e)
        case .analyticsCampaignDetails(_, let d):
            addInt("days", d)

        // CRM
        case .crmLeads(let p, let ps, let st, let q, let sb, let so, let df, let dt, let assignedTo, let vob, let admitted, let campId, let source, let includeDeleted):
            addInt("page", p); addInt("page_size", ps)
            add("status", st); add("search", q)
            add("sort_by", sb); add("sort_order", so)
            add("date_from", df); add("date_to", dt)
            addInt("assigned_to", assignedTo)
            addBool("vob_verified", vob); addBool("admitted", admitted)
            addInt("campaign_id", campId); add("lead_source", source)
            addBool("include_deleted", includeDeleted)
        case .crmCalls(let co, let df, let dt, let lim):
            add("call_outcome", co); add("date_from", df); add("date_to", dt); addInt("limit", lim)
        case .crmAnalyticsOverview(let df, let dt), .crmAnalyticsFunnel(let df, let dt),
             .crmAnalyticsCallAnalytics(let df, let dt), .crmAnalyticsGeographic(let df, let dt):
            add("date_from", df); add("date_to", dt)
        case .crmAnalyticsCampaigns(let d, let df, let dt):
            addInt("days", d); add("date_from", df); add("date_to", dt)
        case .crmResponseMetricsCTMFirstCalls(let d):
            addInt("days", d)

        // CRM Notes
        case .crmLeadNotes(_, let noteType, let pinnedOnly, let p, let ps):
            add("note_type", noteType); addBool("pinned_only", pinnedOnly)
            addInt("page", p); addInt("page_size", ps)

        // CRM Tasks
        case .crmLeadTasks(_, let status, let includeDone, let p, let ps):
            add("status", status); addBool("include_done", includeDone)
            addInt("page", p); addInt("page_size", ps)
        case .crmMyTasks(let status, let bucket, let overdueOnly, let p, let ps):
            add("status", status); add("bucket", bucket); addBool("overdue_only", overdueOnly)
            addInt("page", p); addInt("page_size", ps)

        // Meta Leads
        case .metaLeads(let p, let ps, let q, let ds, let st, let cid, let df, let dt):
            addInt("page", p); addInt("page_size", ps)
            add("search", q); add("dialer_status", ds); add("state", st)
            add("campaign_id", cid); add("date_from", df); add("date_to", dt)

        // Meta Ads
        case .metaKPIs(let s, let e, let acc, let camp),
             .metaFunnel(let s, let e, let acc, let camp),
             .metaTimeseries(let s, let e, let acc, let camp),
             .metaDemographicsAge(let s, let e, let acc, let camp),
             .metaDemographicsGender(let s, let e, let acc, let camp),
             .metaDemographicsStates(let s, let e, let acc, let camp),
             .metaDemographicsAgeGenderHeatmap(let s, let e, let acc, let camp),
             .metaDemographicsInterest(let s, let e, let acc, let camp),
             .metaDemographicsLocation(let s, let e, let acc, let camp),
             .metaDemographicsPlatform(let s, let e, let acc, let camp),
             .metaDemographicsCities(let s, let e, let acc, let camp),
             .metaDemographicsRadius(let s, let e, let acc, let camp),
             .metaDemographicsDMA(let s, let e, let acc, let camp),
             .metaCreativeCTA(let s, let e, let acc, let camp),
             .metaCreativeQuality(let s, let e, let acc, let camp),
             .metaCreativeDayOfWeek(let s, let e, let acc, let camp):
            add("start_date", s); add("end_date", e)
            add("account_id", acc); add("campaign_id", camp)
        case .metaCampaigns(let days, let status, let acc, let camp, let minSpend):
            addInt("days", days); add("status", status)
            add("account_id", acc); add("campaign_id", camp)
            addDouble("min_spend", minSpend)
        case .metaTopCampaigns(let days, let limit, let acc, let camp):
            addInt("days", days); addInt("limit", limit)
            add("account_id", acc); add("campaign_id", camp)
        case .metaCampaignsPacing(let acc):
            add("account_id", acc)
        case .metaTopAdsLeads(let limit, let s, let e, let acc, let camp),
             .metaTopAdsEfficiency(let limit, let s, let e, let acc, let camp):
            addInt("limit", limit); add("start_date", s); add("end_date", e)
            add("account_id", acc); add("campaign_id", camp)
        case .metaMediaGallery(_, let limit):
            addInt("limit", limit)
        case .metaImagePerformance(_, _, let s, let e):
            add("start_date", s); add("end_date", e)

        // Messaging
        case .dmMessages(_, let limit, let beforeId):
            addInt("limit", limit); addInt("before_id", beforeId)
        case .messagingUserSearch(let q):
            add("q", q)

        // SMS
        case .smsConversations(let q, let u, let s, let l):
            add("search", q); addBool("has_unread", u); addInt("skip", s); addInt("limit", l)
        case .smsMessages(_, let s, let l):
            addInt("skip", s); addInt("limit", l)

        // FB
        case .fbConversations(let q, let u, let s, let l):
            add("search", q); addBool("has_unread", u); addInt("skip", s); addInt("limit", l)
        case .fbMessages(_, let s, let l):
            addInt("skip", s); addInt("limit", l)

        // BEN
        case .benPatients(let s, let l):
            addInt("skip", s); addInt("limit", l)
        case .benEligibilityChecks(let s, let l, let st, let pid, let pn):
            addInt("skip", s); addInt("limit", l); add("status", st)
            add("patient_id", pid); add("payer_name", pn)
        case .benPayerSearch(let q, let l):
            add("query", q); addInt("limit", l)
        case .benAnalyticsDashboard(let d, let df, let dt):
            addInt("days", d); add("date_from", df); add("date_to", dt)

        // Call Notes Analytics
        case .crmCallNotesAnalytics(let d, let t):
            addInt("days", d); addBool("include_trends", t)
        case .crmCallNotesTimeseries(let d, let i):
            addInt("days", d); add("interval", i)
        case .crmCallNotesBarriers(let d):
            addInt("days", d)
        case .crmCallNotesPatterns(let d):
            addInt("days", d)

        // Data Sync
        case .syncJobs(let platform, let status, let limit):
            add("platform", platform); add("status", status); addInt("limit", limit)

        // CRM Export
        case .crmExportCSV(let status, let search, let df, let dt, let assignedTo, let vob, let admitted, let campaignId, let leadSource):
            add("status", status); add("search", search); add("date_from", df); add("date_to", dt)
            addInt("assigned_to", assignedTo)
            addBool("vob_verified", vob); addBool("admitted", admitted)
            addInt("campaign_id", campaignId); add("lead_source", leadSource)

        // Notifications
        case .notifications(let l, let u, let t):
            addInt("limit", l); addBool("unread_only", u); add("notification_type", t)

        // Token Usage
        case .usageSummary(let d), .usageByEndpoint(let d), .usageByModel(let d),
             .usageDailyTrend(let d), .usageAdminSummary(let d), .usageAdminByUser(let d):
            addInt("days", d)

        default:
            break
        }

        return items.isEmpty ? nil : items
    }

    var body: Data? {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase

        switch self {
        case .login(let email, let password), .saasLogin(let email, let password):
            return try? encoder.encode(["email": email, "password": password])
        case .register(let email, let password, let firstName, let lastName, let companyName, let baaAccepted):
            return try? encoder.encode(RegisterBody(email: email, password: password, firstName: firstName, lastName: lastName, companyName: companyName, baaAccepted: baaAccepted))
        case .refreshToken(let token):
            return try? encoder.encode(["refresh_token": token])
        case .logout(let token):
            if let token {
                return try? encoder.encode(["refresh_token": token])
            }
            return nil
        case .resendVerification(let email):
            return try? encoder.encode(["email": email])
        case .forgotPassword(let email):
            return try? encoder.encode(["email": email])
        case .resetPassword(let token, let newPassword):
            return try? encoder.encode(["token": token, "new_password": newPassword])
        case .changePassword(let current, let newPass):
            return try? encoder.encode(["current_password": current, "new_password": newPass])
        case .crmCreateLead(let body):
            return try? encoder.encode(body)
        case .crmUpdateLead(_, let body):
            return try? encoder.encode(body)
        case .crmBulkUpdate(let ids, let updates):
            return try? encoder.encode(BulkUpdateBody(leadIds: ids, updates: updates))
        case .crmBulkEdit(let ids, let body):
            return try? encoder.encode(BulkEditBody(leadIds: ids, updates: body))
        case .crmBulkDelete(let ids):
            return try? encoder.encode(["lead_ids": ids])
        case .crmCreateNote(_, let content, let noteType, let isPinned, let parentNoteId):
            return try? encoder.encode(NoteCreateBody(content: content, noteType: noteType ?? "comment", isPinned: isPinned ?? false, parentNoteId: parentNoteId))
        case .crmUpdateNote(_, _, let content, let isPinned):
            return try? encoder.encode(NoteUpdateBody(content: content, isPinned: isPinned))
        case .crmCreateTask(_, let body):
            return try? encoder.encode(body)
        case .crmUpdateTask(_, _, let body):
            return try? encoder.encode(body)
        case .crmSendSMS(_, let message, let toPhone):
            return try? encoder.encode(SMSLeadBody(message: message, toPhone: toPhone))
        case .crmRunVobCheck(_, let body):
            return try? encoder.encode(body)
        case .metaLeadUpdate(_, let body):
            return try? encoder.encode(body)
        case .metaLeadStatusUpdate(_, let status):
            return try? encoder.encode(["dialer_status": status])
        case .analystChatStream(let msg, let history, let convId):
            return try? encoder.encode(AnalystStreamBody(message: msg, conversationHistory: history, conversationId: convId))
        case .dmSend(_, let content):
            return try? encoder.encode(["content": content])
        case .chatRoomCreate(let name, let desc, let priv, let ids):
            return try? encoder.encode(ChatRoomCreateBody(name: name, description: desc, isPrivate: priv, memberIds: ids))
        case .chatRoomSend(_, let content):
            return try? encoder.encode(["content": content])
        case .smsSend(_, let content, let mediaUrl):
            return try? encoder.encode(SMSSendBody(content: content, mediaUrl: mediaUrl))
        case .fbSend(_, let content):
            return try? encoder.encode(["content": content])
        case .benCreatePatient(let body):
            return try? encoder.encode(body)
        case .benUpdatePatient(_, let body):
            return try? encoder.encode(body)
        case .benCreatePolicy(let body):
            return try? encoder.encode(body)
        case .benUpdatePolicy(_, let body):
            return try? encoder.encode(body)
        case .benEligibilityCheck(let body):
            return try? encoder.encode(body)
        case .benSmartVerify(let body):
            return try? encoder.encode(body)
        case .benAddCheckNote(_, let content):
            return try? encoder.encode(["content": content])
        case .registerDeviceToken(let token, let deviceId):
            return try? encoder.encode(["device_token": token, "device_id": deviceId, "platform": "ios"])
        case .teamInvite(let email, let role):
            return try? encoder.encode(["email": email, "role": role])
        case .teamUpdateRole(_, let role):
            return try? encoder.encode(["role": role])
        case .billingCustomerPortal(let returnUrl):
            return try? encoder.encode(["return_url": returnUrl])
        case .saasUpdateOrgSettings(let body):
            return try? encoder.encode(body)
        case .synthCreateView(let body):
            return try? encoder.encode(body)
        case .synthUpdateView(_, let body):
            return try? encoder.encode(body)
        default:
            return nil
        }
    }

    /// Build the URLRequest
    func asURLRequest() throws -> URLRequest {
        var components = URLComponents(url: Self.baseURL.appendingPathComponent(path), resolvingAgainstBaseURL: false)
        components?.queryItems = queryItems

        guard let url = components?.url else {
            throw APIError.invalidURL
        }

        var request = URLRequest(url: url)
        request.httpMethod = method.rawValue
        request.setValue("application/json", forHTTPHeaderField: "Accept")

        // CSRF protection — backend rejects POST/PUT/DELETE/PATCH without this header
        if method != .GET {
            request.setValue("XMLHttpRequest", forHTTPHeaderField: "X-Requested-With")
        }

        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }

        return request
    }
}

// MARK: - HTTP Method

enum HTTPMethod: String, Sendable {
    case GET, POST, PUT, PATCH, DELETE
}

// MARK: - Request Body Types

private struct RegisterBody: Encodable {
    let email: String
    let password: String
    let firstName: String
    let lastName: String
    let companyName: String
    let baaAccepted: Bool
}

private struct BulkUpdateBody: Encodable {
    let leadIds: [Int]
    let updates: [String: String]
}

/// Multi-type bulk edit — supports status, vob_verified, admitted, rate, add_note.
/// Only enabled (non-nil) fields are sent. Mirrors web BulkEditModal.
struct BulkEditRequest: Encodable, Sendable {
    var status: String?
    var vobVerified: Bool?
    var admitted: Bool?
    var rate: Double?
    var addNote: String?
}

private struct BulkEditBody: Encodable {
    let leadIds: [Int]
    let updates: BulkEditRequest
}

private struct AnalystStreamBody: Encodable {
    let message: String
    let conversationHistory: [[String: String]]?
    let conversationId: Int?
}

private struct ChatRoomCreateBody: Encodable {
    let name: String
    let description: String?
    let isPrivate: Bool
    let memberIds: [Int]
}

private struct SMSSendBody: Encodable {
    let content: String
    let mediaUrl: String?
}

private struct NoteCreateBody: Encodable {
    let content: String
    let noteType: String
    let isPinned: Bool
    let parentNoteId: String?
}

private struct NoteUpdateBody: Encodable {
    let content: String?
    let isPinned: Bool?
}

private struct SMSLeadBody: Encodable {
    let message: String
    let toPhone: String?
}

struct TaskCreateRequest: Codable, Sendable {
    var taskText: String
    var description: String?
    var dueDate: String?
    var priority: String?
    var assigneeId: Int?
    var bucket: String?
}

struct TaskUpdateRequest: Codable, Sendable {
    var taskText: String?
    var description: String?
    var status: String?
    var bucket: String?
    var dueDate: String?
    var priority: String?
    var assigneeId: Int?
}

struct MetaLeadUpdateRequest: Codable, Sendable {
    var dialerStatus: String?
    var fullName: String?
    var phoneNumber: String?
    var state: String?
    var notes: String?
    var callNote: String?
    var hotlistNote: String?
    var disposition: String?
    var rate: Double?
    var vobVerified: Bool?
    var admitted: Bool?

    // Patient info
    var callerIsPatient: Bool?
    var patientName: String?
    var patientEmail: String?
    var patientGender: String?
    var patientDob: String?
    var patientAge: Int?
    var substanceUsage: String?
    var priorTreatment: String?

    // Address
    var contactAddress: String?
    var contactCity: String?
    var contactState: String?
    var contactZip: String?

    // Insurance
    var insuranceName: String?
    var policyNumber: String?
    var groupId: String?
    var primarySubscriber: String?
    var subscriberDob: String?
    var subscriberEmployer: String?
    var deductible: Double?
    var deductibleMet: Double?
    var deductibleRemaining: Double?
    var outOfPocketMax: Double?
    var oopMet: Double?
    var oopRemaining: Double?
    var copay: Double?
    var coinsurancePercent: Double?

    // Clinical
    var medicalIssues: String?
    var psychIssues: String?
    var currentMedications: String?
    var currentLegalIssues: String?

    // Treatment / Admit Alert
    var firstNameLastInitial: String?
    var projectedDischargePlan: String?
    var discussedTreatmentPlan: String?
    var howPtRemainingInsured: String?
    var needsFmlaCobra: String?
    var specialNotes: String?

    // Financial
    var fundsCollected: Double?
    var financialNotes: String?

    // Emergency contacts
    var ec1Name: String?
    var ec1Phone: String?
    var ec1Email: String?
    var ec1Relationship: String?
    var ec2Name: String?
    var ec2Phone: String?
    var ec2Email: String?
    var ec2Relationship: String?

    // Per-facility VOB flags (15)
    var liveVobMapleMoon: Bool?
    var liveVobMomentous: Bool?
    var liveVobQuest2recovery: Bool?
    var liveVobSparkToRecovery: Bool?
    var liveVobSimonds: Bool?
    var liveVobQuestBh: Bool?
    var liveVobForwardRecovery: Bool?
    var liveVobNewBeginnings: Bool?
    var liveVobBrightMission: Bool?
    var liveVobGoldenRoad: Bool?
    var liveVobNectar: Bool?
    var liveVobPathways: Bool?
    var liveVobWellnessHaven: Bool?
    var liveVobFlagler: Bool?
    var liveVobPrism: Bool?

    // Per-facility Admit Alert flags (17)
    var admitAlertMapleMoon: Bool?
    var admitAlertMomentous: Bool?
    var admitAlertQuest2recovery: Bool?
    var admitAlertSparkToRecovery: Bool?
    var admitAlertSimonds: Bool?
    var admitAlertQuestBh: Bool?
    var admitAlertForwardRecovery: Bool?
    var admitAlertNewBeginnings: Bool?
    var admitAlertBrightMission: Bool?
    var admitAlertGoldenRoad: Bool?
    var admitAlertNectar: Bool?
    var admitAlertPathways: Bool?
    var admitAlertWellnessHaven: Bool?
    var admitAlertFlagler: Bool?
    var admitAlertPrism: Bool?
    var admitAlertWestHollywood: Bool?
    var admitAlertMindfree: Bool?

    /// Build a MetaLeadUpdateRequest with a single VOB facility flag set.
    static func vob(facilityKey: String, value: Bool) -> MetaLeadUpdateRequest {
        var req = MetaLeadUpdateRequest()
        switch facilityKey {
        case "maple_moon": req.liveVobMapleMoon = value
        case "momentous": req.liveVobMomentous = value
        case "quest2recovery": req.liveVobQuest2recovery = value
        case "spark_to_recovery": req.liveVobSparkToRecovery = value
        case "simonds": req.liveVobSimonds = value
        case "quest_bh": req.liveVobQuestBh = value
        case "forward_recovery": req.liveVobForwardRecovery = value
        case "new_beginnings": req.liveVobNewBeginnings = value
        case "bright_mission": req.liveVobBrightMission = value
        case "golden_road": req.liveVobGoldenRoad = value
        case "nectar": req.liveVobNectar = value
        case "pathways": req.liveVobPathways = value
        case "wellness_haven": req.liveVobWellnessHaven = value
        case "flagler": req.liveVobFlagler = value
        case "prism": req.liveVobPrism = value
        default: break
        }
        return req
    }

    /// Build a MetaLeadUpdateRequest with a single Admit Alert facility flag set.
    static func admitAlert(facilityKey: String, value: Bool) -> MetaLeadUpdateRequest {
        var req = MetaLeadUpdateRequest()
        switch facilityKey {
        case "maple_moon": req.admitAlertMapleMoon = value
        case "momentous": req.admitAlertMomentous = value
        case "quest2recovery": req.admitAlertQuest2recovery = value
        case "spark_to_recovery": req.admitAlertSparkToRecovery = value
        case "simonds": req.admitAlertSimonds = value
        case "quest_bh": req.admitAlertQuestBh = value
        case "forward_recovery": req.admitAlertForwardRecovery = value
        case "new_beginnings": req.admitAlertNewBeginnings = value
        case "bright_mission": req.admitAlertBrightMission = value
        case "golden_road": req.admitAlertGoldenRoad = value
        case "nectar": req.admitAlertNectar = value
        case "pathways": req.admitAlertPathways = value
        case "wellness_haven": req.admitAlertWellnessHaven = value
        case "flagler": req.admitAlertFlagler = value
        case "prism": req.admitAlertPrism = value
        case "west_hollywood": req.admitAlertWestHollywood = value
        case "mindfree": req.admitAlertMindfree = value
        default: break
        }
        return req
    }
}

struct LeadUpdateRequest: Codable, Sendable {
    var status: String?
    var vobVerified: Bool?
    var admitted: Bool?
    var contactName: String?
    var contactPhone: String?
    var contactEmail: String?
    var contactAddress: String?
    var city: String?
    var state: String?
    var zip: String?
    var notes: String?
    var facilityName: String?
    var isHotlist: Bool?
    var disposition: String?
    var leadStatusFlag: String?
    var rate: Double?
}

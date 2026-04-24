import SwiftUI

enum CTMTab: String, CaseIterable, Identifiable, Sendable {
    case overview, sourcesNumbers, keywords, agents, geo, callLog

    var id: String { rawValue }
    var title: String {
        switch self {
        case .overview: return "Overview"
        case .sourcesNumbers: return "Sources"
        case .keywords: return "Keywords"
        case .agents: return "Agents"
        case .geo: return "Geography"
        case .callLog: return "Call Log"
        }
    }
    var icon: String {
        switch self {
        case .overview: return "chart.pie"
        case .sourcesNumbers: return "antenna.radiowaves.left.and.right"
        case .keywords: return "key"
        case .agents: return "person.2"
        case .geo: return "map"
        case .callLog: return "phone.badge.waveform"
        }
    }
}

@Observable
final class CTMDashboardViewModel {
    // Overview bundle (served from /all)
    var kpis: CTMKPIs?
    var volumeTrend: [CTMVolumeTrendPoint] = []
    var callStatus: [CTMCallStatusBreakdown] = []
    var likelihood: [CTMLikelihoodBucket] = []
    var firstCall: CTMFirstCallAnalysis?

    // Cross-tab cached slices (also from /all, so no extra fetch needed)
    var trackingSources: [CTMTrackingSource] = []
    var trackingNumbers: [CTMTrackingNumber] = []
    var attribution: CTMAttributionResponse?
    var agents: [CTMAgentPerformance] = []
    var keywords: [CTMKeyword] = []
    var geo: [CTMGeoState] = []

    // Call Log (paginated)
    var calls: [CTMCallRecord] = []
    var callsTotal: Int = 0
    var callsPage: Int = 1
    var callsHasMore: Bool = false
    var callStatusFilter: String? = nil
    var isLoadingCalls = false
    var callsError: String?

    // Agent profiles cache (agent_name -> profile)
    var agentProfiles: [String: CTMAgentProfile] = [:]
    var loadingAgentProfiles: Set<String> = []
    var agentProfileErrors: [String: String] = [:]

    // Tab + filters
    var selectedTab: CTMTab = .overview
    var selectedPreset: DatePreset = .thirtyDays
    var customStart = Date.daysAgo(30)
    var customEnd = Date()

    var isLoading = false
    var errorMessage: String?

    private let apiClient: APIClient
    private let callsPageSize = 50

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    var dateRange: (start: String, end: String) {
        selectedPreset.dateRange(customStart: customStart, customEnd: customEnd)
    }

    // MARK: - KPI Cards (8 to match web)

    var kpiCards: [KPICardData] {
        guard let k = kpis else { return [] }
        return [
            KPICardData(title: "INBOUND CALLS", value: SynthFormat.int(k.totalCalls), icon: "phone.fill"),
            KPICardData(title: "ANSWERED",
                        value: SynthFormat.int(k.answeredCalls),
                        subtitle: "\(String(format: "%.0f%%", (k.answerRate ?? 0) * 100)) rate",
                        icon: "phone.arrow.up.right"),
            KPICardData(title: "MISSED",
                        value: SynthFormat.int(k.missedCalls),
                        subtitle: "\(String(format: "%.0f%%", (k.missRate ?? 0) * 100)) rate",
                        icon: "phone.down"),
            KPICardData(title: "QUALIFIED 2M+", value: SynthFormat.int(k.qualifiedCalls), icon: "checkmark.seal"),
            KPICardData(title: "UNIQUE CALLERS", value: SynthFormat.int(k.uniqueCallers), icon: "person.crop.circle"),
            KPICardData(title: "AVG DURATION", value: formatDuration(k.avgDurationSeconds), icon: "clock"),
            KPICardData(title: "AVG TALK", value: formatDuration(k.avgTalkTimeSeconds), icon: "waveform"),
            KPICardData(title: "AVG RING", value: formatDuration(k.avgRingTimeSeconds), icon: "bell"),
        ]
    }

    // MARK: - Primary load (Overview bundle)

    @MainActor
    func loadData() async {
        guard !isLoading else { return }
        isLoading = kpis == nil
        errorMessage = nil
        let range = selectedPreset.dateRange(customStart: customStart, customEnd: customEnd)

        do {
            let all: CTMAllResponse = try await apiClient.cachedRequest(
                .ctmAll(days: nil, startDate: range.start, endDate: range.end),
                ttl: CacheTTL.ctmDashboard,
                policy: .cacheFirst
            )
            self.kpis = all.kpis
            self.volumeTrend = all.volumeTrend ?? []
            self.callStatus = all.callStatus ?? []
            self.likelihood = all.likelihood ?? []
            self.firstCall = all.firstCall
            self.trackingSources = all.trackingSources ?? []
            self.trackingNumbers = all.trackingNumbers ?? []
            self.attribution = all.attribution
            self.agents = all.agents ?? []
            self.keywords = all.topKeywords ?? []
            self.geo = all.geo ?? []
        } catch {
            DebugLog.write("ctmAll FAILED: \(error)", tag: "CTM_DASHBOARD")
            if kpis == nil {
                errorMessage = (error as? APIError)?.errorDescription ?? "Failed to load CTM data."
            }
        }

        isLoading = false
    }

    @MainActor
    func refresh() async {
        switch selectedTab {
        case .callLog:
            await loadCalls(reset: true)
        default:
            await loadData()
        }
    }

    @MainActor
    func dateChanged() async {
        kpis = nil
        volumeTrend = []
        callStatus = []
        likelihood = []
        firstCall = nil
        trackingSources = []
        trackingNumbers = []
        attribution = nil
        agents = []
        keywords = []
        geo = []
        calls = []
        callsTotal = 0
        callsPage = 1
        callsHasMore = false
        agentProfiles.removeAll()
        agentProfileErrors.removeAll()
        await loadData()
        if selectedTab == .callLog {
            await loadCalls(reset: true)
        }
    }

    @MainActor
    func loadTabIfNeeded(_ tab: CTMTab) async {
        if kpis == nil { await loadData() }
        if tab == .callLog && calls.isEmpty && callsError == nil {
            await loadCalls(reset: true)
        }
    }

    // MARK: - Call Log pagination

    @MainActor
    func loadCalls(reset: Bool) async {
        guard !isLoadingCalls else { return }
        isLoadingCalls = true
        callsError = nil
        defer { isLoadingCalls = false }

        if reset {
            callsPage = 1
            calls = []
        }
        let range = dateRange

        do {
            let resp: CTMCallsResponse = try await apiClient.request(
                .ctmCalls(
                    days: nil,
                    startDate: range.start,
                    endDate: range.end,
                    page: callsPage,
                    pageSize: callsPageSize,
                    callStatus: callStatusFilter,
                    agentName: nil
                )
            )
            let newCalls = resp.calls ?? []
            if reset { calls = newCalls } else { calls.append(contentsOf: newCalls) }
            callsTotal = resp.total ?? calls.count
            let totalPages = resp.totalPages ?? 1
            callsHasMore = callsPage < totalPages
        } catch {
            DebugLog.write("ctmCalls FAILED: \(error)", tag: "CTM_DASHBOARD")
            callsError = (error as? APIError)?.errorDescription ?? "Failed to load calls."
        }
    }

    @MainActor
    func loadMoreCalls() async {
        guard callsHasMore, !isLoadingCalls else { return }
        callsPage += 1
        await loadCalls(reset: false)
    }

    @MainActor
    func setCallStatusFilter(_ status: String?) async {
        callStatusFilter = status
        await loadCalls(reset: true)
    }

    // MARK: - Agent Profile

    @MainActor
    func loadAgentProfile(_ agentName: String) async {
        guard !loadingAgentProfiles.contains(agentName) else { return }
        loadingAgentProfiles.insert(agentName)
        defer { loadingAgentProfiles.remove(agentName) }
        agentProfileErrors[agentName] = nil
        let range = dateRange

        do {
            let profile: CTMAgentProfile = try await apiClient.cachedRequest(
                .ctmAgentProfile(agentName: agentName, days: nil, startDate: range.start, endDate: range.end),
                ttl: CacheTTL.ctmDashboard,
                policy: .cacheFirst
            )
            agentProfiles[agentName] = profile
        } catch {
            DebugLog.write("ctmAgentProfile(\(agentName)) FAILED: \(error)", tag: "CTM_DASHBOARD")
            agentProfileErrors[agentName] = (error as? APIError)?.errorDescription ?? "Failed to load agent profile."
        }
    }

    // MARK: - Helpers

    func formatDuration(_ seconds: Double?) -> String {
        guard let s = seconds, s > 0 else { return "--" }
        let m = Int(s) / 60
        let sec = Int(s) % 60
        if m == 0 { return "\(sec)s" }
        return "\(m)m \(sec)s"
    }

    /// Color bands: ≥70 green, ≥40 amber, <40 red.
    static func likelihoodColor(_ score: Double?) -> Color {
        guard let s = score, s > 0 else { return .clTextTertiary }
        if s >= 70 { return .clSuccess }
        if s >= 40 { return .clWarning }
        return .clError
    }

    /// Status color map mirroring web STATUS_COLORS.
    static func statusColor(_ status: String?) -> Color {
        switch (status ?? "").lowercased() {
        case "answered": return .clSuccess
        case "no answer", "missed": return .clError
        case "hangup": return .orange
        case "busy": return .clWarning
        case "canceled", "cancelled": return .clTextTertiary
        default: return .clPrimary
        }
    }
}

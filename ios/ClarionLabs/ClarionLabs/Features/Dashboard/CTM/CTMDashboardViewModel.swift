import SwiftUI

@Observable
final class CTMDashboardViewModel {
    var kpis: CTMKPIs?
    var volumeTrend: [CTMVolumeTrendPoint] = []
    var agents: [CTMAgentPerformance] = []
    var callStatus: [CTMCallStatusBreakdown] = []
    var geo: [CTMGeoState] = []
    var keywords: [CTMKeyword] = []

    var selectedPreset: DatePreset = .thirtyDays
    var customStart = Date.daysAgo(30)
    var customEnd = Date()
    var selectedTab: CTMTab = .overview

    var isLoading = false
    var errorMessage: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    var kpiCards: [KPICardData] {
        guard let k = kpis else { return [] }
        return [
            KPICardData(title: "Total Calls", value: "\(k.totalCalls ?? 0)", icon: "phone.fill"),
            KPICardData(title: "Answered", value: "\(k.answeredCalls ?? 0)",
                        subtitle: "\(String(format: "%.0f%%", (k.answerRate ?? 0) * 100)) rate",
                        icon: "phone.arrow.up.right"),
            KPICardData(title: "Missed", value: "\(k.missedCalls ?? 0)", icon: "phone.down"),
            KPICardData(title: "Avg Duration", value: formatDuration(k.avgDurationSeconds), icon: "clock"),
        ]
    }

    @MainActor
    func loadData() async {
        guard !isLoading else { return }
        isLoading = kpis == nil
        errorMessage = nil

        let range = selectedPreset.dateRange(customStart: customStart, customEnd: customEnd)

        do {
            let allData: CTMAllResponse = try await apiClient.cachedRequest(
                .ctmAll(days: nil, startDate: range.start, endDate: range.end),
                ttl: CacheTTL.ctmDashboard,
                policy: .cacheFirst
            )
            self.kpis = allData.kpis
            self.volumeTrend = allData.volumeTrend ?? []
            self.agents = allData.agents ?? []
            self.callStatus = allData.callStatus ?? []
            self.geo = allData.geo ?? []
            self.keywords = allData.topKeywords ?? []
        } catch {
            DebugLog.write("ctmAll FAILED: \(error)", tag: "CTM_DASHBOARD")
            if kpis == nil {
                errorMessage = (error as? APIError)?.errorDescription ?? "Failed to load CTM data."
            }
        }

        isLoading = false
    }

    private func formatDuration(_ seconds: Double?) -> String {
        guard let s = seconds else { return "--" }
        let m = Int(s) / 60
        let sec = Int(s) % 60
        return "\(m):\(String(format: "%02d", sec))"
    }
}

enum CTMTab: String, CaseIterable, Sendable {
    case overview = "Overview"
    case agents = "Agents"
    case keywords = "Keywords"
    case geo = "Geography"
}

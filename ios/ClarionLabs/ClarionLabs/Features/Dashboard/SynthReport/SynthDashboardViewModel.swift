import SwiftUI

@Observable
final class SynthDashboardViewModel {
    var overview: SynthOverviewResponse?
    var campaigns: [SynthCampaignRow] = []

    var selectedPreset: DatePreset = .thirtyDays
    var customStart = Date.daysAgo(30)
    var customEnd = Date()

    var isLoading = false
    var isRefreshing = false
    var errorMessage: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    // MARK: - Computed KPIs (matching web app exactly)

    var kpiCards: [KPICardData] {
        guard let o = overview else { return [] }
        let spend = o.spendSummary?.totalSpend
        let leads = o.leadSummary?.totalLeads
        let admitRate = o.leadSummary?.admitRate
        let admitted = o.leadSummary?.admittedCount
        let cpl = o.efficiency?.overallCpl
        let cpa = o.efficiency?.costPerAdmit
        let pipeline = o.oppSummary?.pipelineValue
        let winRate = o.oppSummary?.winRate

        return [
            KPICardData(title: "TOTAL SPEND", value: formatCurrencyFull(spend), icon: "dollarsign.circle.fill"),
            KPICardData(title: "TOTAL LEADS", value: formatInt(leads), icon: "person.2.fill"),
            KPICardData(title: "ADMIT RATE", value: formatPercent(admitRate), icon: "percent"),
            KPICardData(title: "ADMITTED", value: formatInt(admitted), icon: "checkmark.circle.fill"),
            KPICardData(title: "COST / LEAD", value: formatCurrencyFull(cpl), icon: "arrow.right.circle"),
            KPICardData(title: "COST / ADMIT", value: formatCurrencyFull(cpa), icon: "target"),
            KPICardData(title: "PIPELINE", value: pipeline == 0 ? "N/A" : formatCurrencyFull(pipeline), icon: "chart.bar.doc.horizontal"),
            KPICardData(title: "WIN RATE", value: formatPercent(winRate), icon: "trophy"),
        ]
    }

    var funnel: [OverviewFunnelStage] { overview?.leadSummary?.funnel ?? [] }
    var dailySpend: [DailySpendPoint] { overview?.spendSummary?.dailySpend ?? [] }
    var googleSpend: Double { overview?.spendSummary?.googleSpend ?? 0 }
    var metaSpend: Double { overview?.spendSummary?.metaSpend ?? 0 }

    // MARK: - Data Fetching

    @MainActor
    func loadData() async {
        guard !isLoading else { return }
        isLoading = overview == nil
        errorMessage = nil

        let range = selectedPreset.dateRange(customStart: customStart, customEnd: customEnd)
        let client = apiClient

        do {
            let ov: SynthOverviewResponse = try await client.request(
                .synthOverview(startDate: range.start, endDate: range.end)
            )
            self.overview = ov
        } catch {
            DebugLog.write("synthOverview FAILED: \(error)", tag: "SYNTH_DASHBOARD")
            if overview == nil {
                errorMessage = (error as? APIError)?.errorDescription ?? "Failed to load dashboard data."
            }
        }

        isLoading = false
        isRefreshing = false
    }

    @MainActor
    func refresh() async {
        isRefreshing = true
        await loadData()
    }

    // MARK: - Formatters

    private func formatCurrencyFull(_ value: Double?) -> String {
        guard let v = value else { return "$0" }
        let formatter = NumberFormatter()
        formatter.numberStyle = .currency
        formatter.maximumFractionDigits = 2
        formatter.minimumFractionDigits = 2
        return formatter.string(from: NSNumber(value: v)) ?? "$0"
    }

    private func formatInt(_ value: Int?) -> String {
        guard let v = value else { return "0" }
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        return formatter.string(from: NSNumber(value: v)) ?? "0"
    }

    private func formatPercent(_ value: Double?) -> String {
        guard let v = value else { return "0%" }
        return String(format: "%.1f%%", v)
    }
}

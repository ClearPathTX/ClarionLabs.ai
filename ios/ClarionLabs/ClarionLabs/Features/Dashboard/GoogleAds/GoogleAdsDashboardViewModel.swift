import SwiftUI

@Observable
final class GoogleAdsDashboardViewModel {
    var kpis: AnalyticsKPIResponse?
    var campaigns: [AnalyticsCampaign] = []
    var timeseries: [AnalyticsTimeSeriesPoint] = []
    var landingPages: [AnalyticsLandingPage] = []

    var selectedPreset: DatePreset = .thirtyDays
    var customStart = Date.daysAgo(30)
    var customEnd = Date()

    var isLoading = false
    var errorMessage: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    var kpiCards: [KPICardData] {
        guard let k = kpis else { return [] }
        return [
            KPICardData(title: "Conversions", value: formatNum(k.conversions?.value),
                        trend: k.conversions?.delta, icon: "arrow.up.circle"),
            KPICardData(title: "Clicks", value: formatNum(k.clicks?.value),
                        trend: k.clicks?.delta, icon: "cursorarrow.click.2"),
            KPICardData(title: "CTR", value: formatPct(k.ctr?.value),
                        trend: k.ctr?.delta, icon: "percent"),
            KPICardData(title: "CPA", value: formatCurrency(k.costPerConversion?.value),
                        trend: k.costPerConversion?.delta, icon: "dollarsign.circle"),
        ]
    }

    @MainActor
    func loadData() async {
        guard !isLoading else { return }
        isLoading = kpis == nil
        errorMessage = nil

        let client = apiClient
        let days = selectedPreset.days

        do {
            let k: AnalyticsKPIResponse = try await client.request(
                .analyticsKPIs(days: days, campaignIds: nil, startDate: nil, endDate: nil)
            )
            self.kpis = k
        } catch {
            DebugLog.write("analyticsKPIs FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
            if kpis == nil {
                errorMessage = (error as? APIError)?.errorDescription ?? "Failed to load analytics."
            }
        }

        do {
            self.campaigns = try await client.request(
                .analyticsCampaigns(days: days, campaignIds: nil, startDate: nil, endDate: nil)
            )
        } catch {
            DebugLog.write("analyticsCampaigns FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }

        do {
            self.timeseries = try await client.request(
                .analyticsTimeseries(days: days, campaignIds: nil, startDate: nil, endDate: nil)
            )
        } catch {
            DebugLog.write("analyticsTimeseries FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }

        do {
            self.landingPages = try await client.request(
                .analyticsLandingPages(days: days, campaignIds: nil, startDate: nil, endDate: nil)
            )
        } catch {
            DebugLog.write("analyticsLandingPages FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }

        isLoading = false
    }

    private func formatNum(_ v: Double?) -> String {
        guard let v else { return "0" }
        if v >= 1000 { return String(format: "%.1fK", v / 1000) }
        return String(format: "%.0f", v)
    }

    private func formatCurrency(_ v: Double?) -> String {
        guard let v else { return "$0" }
        return "$\(String(format: "%.0f", v))"
    }

    private func formatPct(_ v: Double?) -> String {
        guard let v else { return "0%" }
        return String(format: "%.2f%%", v * 100)
    }
}

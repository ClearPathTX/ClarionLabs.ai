import SwiftUI

@Observable
final class GoogleAdsDashboardViewModel {
    var kpis: AnalyticsKPIResponse?
    var campaigns: [AnalyticsCampaign] = []
    var timeseries: [AnalyticsTimeSeriesPoint] = []
    var landingPages: [AnalyticsLandingPage] = []
    var facilities: [AnalyticsFacility] = []

    var selectedPreset: DatePreset = .thirtyDays
    var customStart = Date.daysAgo(30)
    var customEnd = Date()

    /// nil = all facilities. Otherwise explicit campaign IDs to filter by.
    var selectedFacilityNames: Set<String> = []

    // Table sort state
    var campaignSort: CampaignSortKey = .cost
    var campaignSortDescending: Bool = true
    var landingSort: LandingSortKey = .totalCalls
    var landingSortDescending: Bool = true

    var isLoading = false
    var errorMessage: String?

    // Takeaways
    var takeaways: SynthTakeaways?
    var isLoadingTakeaways = false
    private var hasRequestedTakeaways = false

    private let apiClient: APIClient

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    // MARK: - Derived

    private var campaignIdsParam: String? {
        guard !selectedFacilityNames.isEmpty else { return nil }
        let ids = facilities
            .filter { selectedFacilityNames.contains($0.name) }
            .flatMap { $0.campaignIds }
        return ids.isEmpty ? nil : ids.map(String.init).joined(separator: ",")
    }

    private var dateParams: (days: Int?, start: String?, end: String?) {
        if selectedPreset == .custom {
            return (nil, customStart.apiDateString, customEnd.apiDateString)
        }
        return (selectedPreset.days + 1, nil, nil) // +1 because DatePreset.days is zero-indexed
    }

    var kpiCards: [SparklineKPIData] {
        guard let k = kpis else { return [] }
        return [
            SparklineKPIData(title: "Conversions", value: SynthFormat.decimal(k.conversions?.value),
                             trend: k.conversions?.delta, spark: k.conversions?.trend, icon: "arrow.up.circle"),
            SparklineKPIData(title: "Impressions", value: SynthFormat.int(k.impressions?.value.map(Int.init)),
                             trend: k.impressions?.delta, spark: k.impressions?.trend, icon: "eye"),
            SparklineKPIData(title: "Clicks", value: SynthFormat.int(k.clicks?.value.map(Int.init)),
                             trend: k.clicks?.delta, spark: k.clicks?.trend, icon: "cursorarrow.click.2"),
            SparklineKPIData(title: "CTR", value: fmtPct(k.ctr?.value),
                             trend: k.ctr?.delta, spark: k.ctr?.trend, icon: "percent"),
            SparklineKPIData(title: "Cost/Conv", value: SynthFormat.currency(k.costPerConversion?.value),
                             trend: k.costPerConversion?.delta, spark: k.costPerConversion?.trend, icon: "dollarsign.circle"),
            SparklineKPIData(title: "ROAS", value: String(format: "%.2f", k.roas?.value ?? 0),
                             trend: k.roas?.delta, spark: k.roas?.trend, icon: "chart.line.uptrend.xyaxis"),
        ]
    }

    var sortedCampaigns: [AnalyticsCampaign] {
        campaigns.sorted { a, b in
            let av = campaignSort.extract(a)
            let bv = campaignSort.extract(b)
            return campaignSortDescending ? av > bv : av < bv
        }
    }

    var sortedLandingPages: [AnalyticsLandingPage] {
        landingPages.sorted { a, b in
            let av = landingSort.extract(a)
            let bv = landingSort.extract(b)
            return landingSortDescending ? av > bv : av < bv
        }
    }

    // MARK: - Loading

    @MainActor
    func loadData() async {
        guard !isLoading else { return }
        isLoading = kpis == nil
        errorMessage = nil

        let client = apiClient
        let (days, start, end) = dateParams
        let camp = campaignIdsParam

        // Facilities (load once)
        if facilities.isEmpty {
            do {
                self.facilities = try await client.request(.analyticsFacilities)
            } catch {
                DebugLog.write("analyticsFacilities FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
            }
        }

        do {
            let k: AnalyticsKPIResponse = try await client.request(
                .analyticsKPIs(days: days, campaignIds: camp, startDate: start, endDate: end)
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
                .analyticsCampaigns(days: days, campaignIds: camp, startDate: start, endDate: end)
            )
        } catch {
            DebugLog.write("analyticsCampaigns FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }

        do {
            self.timeseries = try await client.request(
                .analyticsTimeseries(days: days, campaignIds: camp, startDate: start, endDate: end)
            )
        } catch {
            DebugLog.write("analyticsTimeseries FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }

        do {
            self.landingPages = try await client.request(
                .analyticsLandingPages(days: days, campaignIds: camp, startDate: start, endDate: end)
            )
        } catch {
            DebugLog.write("analyticsLandingPages FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }

        isLoading = false
    }

    @MainActor
    func loadTakeaways() async {
        guard !isLoadingTakeaways else { return }
        isLoadingTakeaways = true
        defer { isLoadingTakeaways = false }
        do {
            let resp: SynthTakeawaysResponse = try await apiClient.request(
                .synthTakeaways(reportType: "google_ads")
            )
            self.takeaways = resp.takeaways
        } catch {
            DebugLog.write("synthTakeaways google_ads FAILED: \(error)", tag: "GOOGLE_DASHBOARD")
        }
    }

    @MainActor
    func ensureTakeawaysRequested() async {
        guard !hasRequestedTakeaways else { return }
        hasRequestedTakeaways = true
        await loadTakeaways()
    }

    // MARK: - Formatting helpers

    private func fmtPct(_ v: Double?) -> String {
        guard let v else { return "0%" }
        return String(format: "%.2f%%", v * 100)
    }
}

// MARK: - Sort Keys

enum CampaignSortKey: String, CaseIterable, Identifiable {
    case name, status, impressions, clicks, ctr, cost, conversions, roas

    var id: String { rawValue }

    var label: String {
        switch self {
        case .name: return "Campaign"
        case .status: return "Status"
        case .impressions: return "Impr"
        case .clicks: return "Clicks"
        case .ctr: return "CTR"
        case .cost: return "Cost"
        case .conversions: return "Conv"
        case .roas: return "ROAS"
        }
    }

    func extract(_ c: AnalyticsCampaign) -> Double {
        switch self {
        case .name: return Double(c.campaignName?.hashValue ?? 0)
        case .status: return c.isEnabled ? 1 : 0
        case .impressions: return Double(c.impressions ?? 0)
        case .clicks: return Double(c.clicks ?? 0)
        case .ctr: return c.ctr ?? 0
        case .cost: return c.cost ?? 0
        case .conversions: return c.conversions ?? 0
        case .roas: return c.roas ?? 0
        }
    }
}

enum LandingSortKey: String, CaseIterable, Identifiable {
    case url, totalCalls, totalLeads, vob, admits, callToLead, leadToVob, vobToAdmit, talkTime, estCost

    var id: String { rawValue }

    var label: String {
        switch self {
        case .url: return "URL"
        case .totalCalls: return "Calls"
        case .totalLeads: return "Leads"
        case .vob: return "VOB"
        case .admits: return "Admits"
        case .callToLead: return "C→L"
        case .leadToVob: return "L→V"
        case .vobToAdmit: return "V→A"
        case .talkTime: return "Talk"
        case .estCost: return "Est $"
        }
    }

    func extract(_ p: AnalyticsLandingPage) -> Double {
        switch self {
        case .url: return Double(p.landingPageUrl?.hashValue ?? 0)
        case .totalCalls: return Double(p.totalCalls ?? 0)
        case .totalLeads: return Double(p.totalLeads ?? 0)
        case .vob: return Double(p.vobCount ?? 0)
        case .admits: return Double(p.admissionsCount ?? 0)
        case .callToLead: return p.callToLeadRate ?? 0
        case .leadToVob: return p.leadToVobRate ?? 0
        case .vobToAdmit: return p.vobToAdmissionRate ?? 0
        case .talkTime: return p.avgTalkTimeSeconds ?? 0
        case .estCost: return p.estCost ?? 0
        }
    }
}

// MARK: - KPI data with sparkline

struct SparklineKPIData: Identifiable {
    let id = UUID()
    let title: String
    let value: String
    let trend: Double?
    let spark: [Double]?
    let icon: String?
}


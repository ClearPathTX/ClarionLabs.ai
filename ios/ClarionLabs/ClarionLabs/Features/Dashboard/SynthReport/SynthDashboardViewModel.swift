import SwiftUI

enum SynthTab: String, CaseIterable, Identifiable, Sendable {
    case overview, google, meta, sfLeads, sfOpps

    var id: String { rawValue }
    var title: String {
        switch self {
        case .overview: return "Overview"
        case .google: return "Google Ads"
        case .meta: return "Meta Ads"
        case .sfLeads: return "SF Leads"
        case .sfOpps: return "SF Opps"
        }
    }
    var icon: String {
        switch self {
        case .overview: return "chart.pie"
        case .google: return "magnifyingglass"
        case .meta: return "f.cursive.circle"
        case .sfLeads: return "person.crop.rectangle.stack"
        case .sfOpps: return "briefcase"
        }
    }
}

@Observable
final class SynthDashboardViewModel {
    // Overview
    var overview: SynthOverviewResponse?
    var campaigns: [SynthCampaignRow] = []

    // Google tab
    var googleSummary: SynthGoogleSummaryResponse?
    var googleKeywords: [SynthKeyword] = []
    var isLoadingGoogle = false
    var googleError: String?

    // Meta tab
    var metaSummary: SynthMetaSummaryResponse?
    var metaDemographics: SynthMetaDemographicsResponse?
    var metaCreatives: [SynthMetaCreative] = []
    var isLoadingMeta = false
    var metaError: String?

    // SF Leads tab
    var sfLeads: SynthSFLeadsBatchResponse?
    var isLoadingSFLeads = false
    var sfLeadsError: String?
    /// Click-to-filter state. nil = no filter. Mirrors web owner/stage drill-down pattern.
    var sfLeadsOwnerFilter: String?
    var sfLeadsStageFilter: String?
    var sfLeadsSourceGroupFilter: String?

    // SF Opps tab
    var sfOpps: SynthSFOppsBatchResponse?
    var isLoadingSFOpps = false
    var sfOppsError: String?
    var sfOppsOwnerFilter: String?
    var sfOppsStageFilter: String?
    var sfOppsSourceGroupFilter: String?

    // Takeaways (per report_type)
    var takeawaysByType: [String: SynthTakeaways] = [:]
    var loadingTakeawaysTypes: Set<String> = []

    // Saved views (per report_type)
    var savedViewsByType: [String: [SynthSavedView]] = [:]
    var loadingSavedViewsTypes: Set<String> = []

    // Tab selection
    var selectedTab: SynthTab = .overview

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

    var dateRange: (start: String, end: String) {
        selectedPreset.dateRange(customStart: customStart, customEnd: customEnd)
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
        // Refresh whichever tab is currently visible.
        switch selectedTab {
        case .overview:
            await loadData()
        case .google:
            googleSummary = nil
            googleKeywords = []
            await loadGoogle()
        case .meta:
            metaSummary = nil
            metaDemographics = nil
            metaCreatives = []
            await loadMeta()
        case .sfLeads:
            sfLeads = nil
            await loadSFLeads()
        case .sfOpps:
            sfOpps = nil
            await loadSFOpps()
        }
        isRefreshing = false
    }

    /// When the user changes date range, invalidate every tab so stale data
    /// can't bleed through when they switch tabs.
    @MainActor
    func dateChanged() async {
        overview = nil
        googleSummary = nil
        googleKeywords = []
        metaSummary = nil
        metaDemographics = nil
        metaCreatives = []
        sfLeads = nil
        sfOpps = nil
        switch selectedTab {
        case .overview: await loadData()
        case .google: await loadGoogle()
        case .meta: await loadMeta()
        case .sfLeads: await loadSFLeads()
        case .sfOpps: await loadSFOpps()
        }
    }

    /// Lazy load when user taps a tab the first time.
    @MainActor
    func loadTabIfNeeded(_ tab: SynthTab) async {
        switch tab {
        case .overview:
            if overview == nil { await loadData() }
        case .google:
            if googleSummary == nil { await loadGoogle() }
        case .meta:
            if metaSummary == nil { await loadMeta() }
        case .sfLeads:
            if sfLeads == nil { await loadSFLeads() }
        case .sfOpps:
            if sfOpps == nil { await loadSFOpps() }
        }
    }

    // MARK: - Google Tab

    @MainActor
    func loadGoogle() async {
        guard !isLoadingGoogle else { return }
        isLoadingGoogle = true
        googleError = nil
        let range = dateRange

        do {
            let summary: SynthGoogleSummaryResponse = try await apiClient.request(
                .synthGoogleSummary(startDate: range.start, endDate: range.end)
            )
            self.googleSummary = summary
        } catch {
            DebugLog.write("synthGoogleSummary FAILED: \(error)", tag: "SYNTH_DASHBOARD")
            googleError = (error as? APIError)?.errorDescription ?? "Failed to load Google Ads."
        }

        // Keywords are best-effort; surface in the section, not the whole tab.
        do {
            let kw: SynthGoogleKeywordsResponse = try await apiClient.request(
                .synthGoogleKeywords(startDate: range.start, endDate: range.end)
            )
            self.googleKeywords = kw.keywords ?? []
        } catch {
            DebugLog.write("synthGoogleKeywords FAILED: \(error)", tag: "SYNTH_DASHBOARD")
        }

        isLoadingGoogle = false
    }

    // MARK: - Meta Tab

    @MainActor
    func loadMeta() async {
        guard !isLoadingMeta else { return }
        isLoadingMeta = true
        metaError = nil
        let range = dateRange

        do {
            let summary: SynthMetaSummaryResponse = try await apiClient.request(
                .synthMetaSummary(startDate: range.start, endDate: range.end)
            )
            self.metaSummary = summary
        } catch {
            DebugLog.write("synthMetaSummary FAILED: \(error)", tag: "SYNTH_DASHBOARD")
            metaError = (error as? APIError)?.errorDescription ?? "Failed to load Meta Ads."
        }

        do {
            let demo: SynthMetaDemographicsResponse = try await apiClient.request(
                .synthMetaDemographics(startDate: range.start, endDate: range.end)
            )
            self.metaDemographics = demo
        } catch {
            DebugLog.write("synthMetaDemographics FAILED: \(error)", tag: "SYNTH_DASHBOARD")
        }

        do {
            let creatives: SynthMetaCreativesResponse = try await apiClient.request(
                .synthMetaCreatives(startDate: range.start, endDate: range.end)
            )
            self.metaCreatives = creatives.creatives ?? []
        } catch {
            DebugLog.write("synthMetaCreatives FAILED: \(error)", tag: "SYNTH_DASHBOARD")
        }

        isLoadingMeta = false
    }

    // MARK: - SF Leads Tab

    @MainActor
    func loadSFLeads() async {
        guard !isLoadingSFLeads else { return }
        isLoadingSFLeads = true
        sfLeadsError = nil
        let range = dateRange

        do {
            let resp: SynthSFLeadsBatchResponse = try await apiClient.request(
                .synthSFLeadsBatch(
                    startDate: range.start,
                    endDate: range.end,
                    owner: sfLeadsOwnerFilter,
                    stage: sfLeadsStageFilter,
                    sourceGroup: sfLeadsSourceGroupFilter
                )
            )
            self.sfLeads = resp
        } catch {
            DebugLog.write("synthSFLeadsBatch FAILED: \(error)", tag: "SYNTH_DASHBOARD")
            sfLeadsError = (error as? APIError)?.errorDescription ?? "Failed to load Salesforce leads."
        }

        isLoadingSFLeads = false
    }

    @MainActor
    func setSFLeadsFilter(owner: String? = nil, stage: String? = nil, sourceGroup: String? = nil) async {
        sfLeadsOwnerFilter = owner
        sfLeadsStageFilter = stage
        sfLeadsSourceGroupFilter = sourceGroup
        sfLeads = nil
        await loadSFLeads()
    }

    @MainActor
    func clearSFLeadsFilters() async {
        await setSFLeadsFilter(owner: nil, stage: nil, sourceGroup: nil)
    }

    // MARK: - SF Opps Tab

    @MainActor
    func loadSFOpps() async {
        guard !isLoadingSFOpps else { return }
        isLoadingSFOpps = true
        sfOppsError = nil
        let range = dateRange

        do {
            let resp: SynthSFOppsBatchResponse = try await apiClient.request(
                .synthSFOppsBatch(
                    startDate: range.start,
                    endDate: range.end,
                    owner: sfOppsOwnerFilter,
                    stage: sfOppsStageFilter,
                    sourceGroup: sfOppsSourceGroupFilter
                )
            )
            self.sfOpps = resp
        } catch {
            DebugLog.write("synthSFOppsBatch FAILED: \(error)", tag: "SYNTH_DASHBOARD")
            sfOppsError = (error as? APIError)?.errorDescription ?? "Failed to load Salesforce opportunities."
        }

        isLoadingSFOpps = false
    }

    @MainActor
    func setSFOppsFilter(owner: String? = nil, stage: String? = nil, sourceGroup: String? = nil) async {
        sfOppsOwnerFilter = owner
        sfOppsStageFilter = stage
        sfOppsSourceGroupFilter = sourceGroup
        sfOpps = nil
        await loadSFOpps()
    }

    @MainActor
    func clearSFOppsFilters() async {
        await setSFOppsFilter(owner: nil, stage: nil, sourceGroup: nil)
    }

    // MARK: - Takeaways

    /// Backend stores pre-generated weekly takeaways per report_type.
    /// Valid types: "combined", "google_ads", "meta_ads", "sf_leads", "sf_opps".
    @MainActor
    func loadTakeaways(for reportType: String) async {
        guard !loadingTakeawaysTypes.contains(reportType) else { return }
        loadingTakeawaysTypes.insert(reportType)
        defer { loadingTakeawaysTypes.remove(reportType) }

        do {
            let resp: SynthTakeawaysResponse = try await apiClient.request(
                .synthTakeaways(reportType: reportType)
            )
            if let t = resp.takeaways {
                takeawaysByType[reportType] = t
            }
        } catch {
            DebugLog.write("synthTakeaways(\(reportType)) FAILED: \(error)", tag: "SYNTH_DASHBOARD")
        }
    }

    /// Maps a SynthTab to the report_type string the backend expects for takeaways.
    func reportType(for tab: SynthTab) -> String {
        switch tab {
        case .overview: return "combined"
        case .google: return "google_ads"
        case .meta: return "meta_ads"
        case .sfLeads: return "sf_leads"
        case .sfOpps: return "sf_opps"
        }
    }

    /// Maps a SynthTab to the report_type string the saved-views endpoint accepts.
    /// Backend whitelist: google_ads, meta_ads, sf_leads, sf_opportunities.
    /// Returns nil for tabs that don't support saved views (Overview).
    func savedViewReportType(for tab: SynthTab) -> String? {
        switch tab {
        case .overview: return nil
        case .google: return "google_ads"
        case .meta: return "meta_ads"
        case .sfLeads: return "sf_leads"
        case .sfOpps: return "sf_opportunities"
        }
    }

    // MARK: - Saved Views

    @MainActor
    func loadSavedViews(for reportType: String) async {
        guard !loadingSavedViewsTypes.contains(reportType) else { return }
        loadingSavedViewsTypes.insert(reportType)
        defer { loadingSavedViewsTypes.remove(reportType) }

        do {
            let views: [SynthSavedView] = try await apiClient.request(.synthListViews(reportType: reportType))
            savedViewsByType[reportType] = views
        } catch {
            DebugLog.write("synthListViews(\(reportType)) FAILED: \(error)", tag: "SYNTH_DASHBOARD")
        }
    }

    @MainActor
    func createSavedView(reportType: String, name: String, isDefault: Bool = false) async throws {
        let body = SynthSavedViewCreate(
            reportType: reportType,
            name: name,
            filters: currentFilters(),
            isDefault: isDefault
        )
        let _: SynthSavedView = try await apiClient.request(.synthCreateView(body: body))
        await loadSavedViews(for: reportType)
    }

    @MainActor
    func updateSavedView(_ view: SynthSavedView, name: String? = nil, isDefault: Bool? = nil, updateFilters: Bool = false) async throws {
        let update = SynthSavedViewUpdate(
            name: name,
            filters: updateFilters ? currentFilters() : nil,
            isDefault: isDefault
        )
        let _: SynthSavedView = try await apiClient.request(.synthUpdateView(viewId: view.id, body: update))
        await loadSavedViews(for: view.reportType)
    }

    @MainActor
    func deleteSavedView(_ view: SynthSavedView) async throws {
        try await apiClient.requestVoid(.synthDeleteView(viewId: view.id))
        await loadSavedViews(for: view.reportType)
    }

    /// Snapshot of filters that apply to the currently-active tab.
    /// Used when creating a saved view, so the user captures what they're looking at.
    func currentFilters() -> SynthSavedFilters {
        var f = SynthSavedFilters(
            preset: selectedPreset.rawValue,
            startDate: selectedPreset == .custom ? dateRange.start : nil,
            endDate: selectedPreset == .custom ? dateRange.end : nil,
            owner: nil,
            stage: nil,
            sourceGroup: nil
        )
        switch selectedTab {
        case .sfLeads:
            f.owner = sfLeadsOwnerFilter
            f.stage = sfLeadsStageFilter
            f.sourceGroup = sfLeadsSourceGroupFilter
        case .sfOpps:
            f.owner = sfOppsOwnerFilter
            f.stage = sfOppsStageFilter
            f.sourceGroup = sfOppsSourceGroupFilter
        default: break
        }
        return f
    }

    /// Apply a saved view to the active tab.
    @MainActor
    func applySavedView(_ view: SynthSavedView) async {
        let filters = view.filters ?? SynthSavedFilters()

        // Date range — try preset first, fall back to custom dates.
        if let presetRaw = filters.preset, let preset = DatePreset(rawValue: presetRaw) {
            selectedPreset = preset
            if preset == .custom, let s = filters.startDate, let e = filters.endDate {
                let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; f.timeZone = TimeZone(identifier: "UTC")
                if let sd = f.date(from: s) { customStart = sd }
                if let ed = f.date(from: e) { customEnd = ed }
            }
        }

        // Drill-down filters — apply to whatever tab this view targets.
        switch view.reportType {
        case "sf_leads":
            sfLeadsOwnerFilter = filters.owner
            sfLeadsStageFilter = filters.stage
            sfLeadsSourceGroupFilter = filters.sourceGroup
            selectedTab = .sfLeads
        case "sf_opportunities":
            sfOppsOwnerFilter = filters.owner
            sfOppsStageFilter = filters.stage
            sfOppsSourceGroupFilter = filters.sourceGroup
            selectedTab = .sfOpps
        case "google_ads":
            selectedTab = .google
        case "meta_ads":
            selectedTab = .meta
        default: break
        }

        await dateChanged()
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

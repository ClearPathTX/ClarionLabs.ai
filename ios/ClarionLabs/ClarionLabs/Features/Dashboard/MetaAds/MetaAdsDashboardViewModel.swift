import SwiftUI

enum MetaAdsTab: String, CaseIterable, Identifiable {
    case summary, campaigns, audience, creative, leads

    var id: String { rawValue }
    var label: String {
        switch self {
        case .summary: return "Summary"
        case .campaigns: return "Campaigns"
        case .audience: return "Audience"
        case .creative: return "Creative"
        case .leads: return "Leads"
        }
    }
    var icon: String {
        switch self {
        case .summary: return "chart.bar"
        case .campaigns: return "megaphone"
        case .audience: return "person.3"
        case .creative: return "photo.on.rectangle"
        case .leads: return "person.crop.rectangle"
        }
    }
}

@MainActor @Observable
final class MetaAdsDashboardViewModel {
    // Filters
    var selectedPreset: DatePreset = .thirtyDays
    var customStart = Date.daysAgo(30)
    var customEnd = Date()
    var accounts: [MetaAccount] = []
    var selectedAccountId: String? = nil  // nil = all accounts

    // Summary tab
    var kpis: MetaAdsKPIs?
    var funnel: MetaAdsFunnel?
    var timeseries: [MetaTimeSeriesPoint] = []
    var topCampaigns: [MetaCampaign] = []

    // Campaigns tab
    var allCampaigns: [MetaCampaign] = []
    var pacingData: [MetaCampaignPacing] = []
    var topAdsLeads: [MetaAd] = []
    var topAdsEfficiency: [MetaAd] = []

    // Audience tab
    var ageBreakdown: [MetaDemographic] = []
    var genderBreakdown: [MetaDemographic] = []
    var ageGenderHeatmap: [MetaAgeGenderHeatmapEntry] = []
    var platformBreakdown: [MetaDemographic] = []
    var interestBreakdown: [MetaDemographic] = []
    var locationBreakdown: [MetaDemographic] = []
    var states: [MetaStatePerformance] = []
    var cities: [MetaCityPerformance] = []
    var radiusBands: [MetaRadiusBand] = []
    var dmaMarkets: [MetaDMA] = []

    // Creative tab
    var ctaPerformance: [MetaCTAPerformance] = []
    var qualityRankings: [MetaQualityRanking] = []
    var dayOfWeekHeatmap: [MetaDayOfWeekHeatmap] = []
    var mediaGallery: MetaMediaGalleryResponse?
    // Tracks which account the current gallery was loaded from (for label + refresh).
    var galleryAccountId: String?

    // Leads tab
    var leads: [MetaLead] = []
    var leadsStats: MetaLeadStats?
    var leadsTotal: Int = 0
    var leadsTotalPages: Int = 1
    var leadsPage: Int = 1
    var leadStatusFilter: String? = nil
    var leadSearchText: String = ""
    var isLoadingLeads = false
    var isLoadingMoreLeads = false

    // Status
    var isLoadingSummary = false
    var isLoadingCampaigns = false
    var isLoadingAudience = false
    var isLoadingCreative = false
    var errorMessage: String?

    // One-time tab load gates
    private var summaryLoaded = false
    private var campaignsLoaded = false
    private var audienceLoaded = false
    private var creativeLoaded = false

    private let apiClient: APIClient

    // Coalesces concurrent gallery refresh calls (many AsyncImage cells can fail at once when
    // S3 presigned URLs expire — we only want one refetch).
    private var galleryRefreshTask: Task<MetaMediaGalleryResponse?, Never>?

    init(apiClient: APIClient) { self.apiClient = apiClient }

    // MARK: - Derived params

    private var dateRange: (start: String?, end: String?, days: Int?) {
        if selectedPreset == .custom {
            return (customStart.apiDateString, customEnd.apiDateString, nil)
        }
        let days = selectedPreset.days + 1
        let end = Date()
        let start = Calendar.current.date(byAdding: .day, value: -days, to: end) ?? end
        return (start.apiDateString, end.apiDateString, days)
    }

    // MARK: - Loading

    func loadAccounts() async {
        guard accounts.isEmpty else { return }
        do {
            self.accounts = try await apiClient.request(.metaAccounts)
        } catch {
            DebugLog.write("metaAccounts FAILED: \(error)", tag: "META_DASHBOARD")
        }
    }

    func onFiltersChanged() async {
        summaryLoaded = false
        campaignsLoaded = false
        audienceLoaded = false
        creativeLoaded = false
        mediaGallery = nil
        await loadSummary()
    }

    func onLeadFiltersChanged() async {
        await loadLeads(reset: true)
    }

    func loadCreative() async {
        guard !isLoadingCreative, !creativeLoaded else { return }
        isLoadingCreative = true
        defer { isLoadingCreative = false }

        let range = dateRange
        let acc = selectedAccountId

        do { self.ctaPerformance = try await apiClient.request(
            .metaCreativeCTA(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaCreativeCTA FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.qualityRankings = try await apiClient.request(
            .metaCreativeQuality(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaCreativeQuality FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.dayOfWeekHeatmap = try await apiClient.request(
            .metaCreativeDayOfWeek(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaCreativeDayOfWeek FAILED: \(error)", tag: "META_DASHBOARD") }

        // Media gallery is a per-account endpoint (can't aggregate). When "All Accounts" is
        // selected, fall back to the first account so images still load — the card labels
        // which account's gallery is shown.
        self.galleryAccountId = acc ?? accounts.first?.accountId
        if let accountId = galleryAccountId {
            do {
                self.mediaGallery = try await apiClient.request(
                    .metaMediaGallery(accountId: accountId, limit: 50))
            } catch { DebugLog.write("metaMediaGallery FAILED: \(error)", tag: "META_DASHBOARD") }
        } else {
            self.mediaGallery = nil
        }

        creativeLoaded = true
    }

    // MARK: - Leads

    func loadLeadsStats() async {
        do {
            self.leadsStats = try await apiClient.request(.metaLeadStats)
        } catch {
            DebugLog.write("metaLeadStats FAILED: \(error)", tag: "META_DASHBOARD")
        }
    }

    func loadLeads(reset: Bool = true) async {
        if reset {
            guard !isLoadingLeads else { return }
            isLoadingLeads = true
            leadsPage = 1
            leads = []
        } else {
            guard !isLoadingMoreLeads, leadsPage <= leadsTotalPages else { return }
            isLoadingMoreLeads = true
        }
        defer {
            if reset { isLoadingLeads = false } else { isLoadingMoreLeads = false }
        }

        let range = dateRange
        do {
            let resp: MetaLeadsListResponse = try await apiClient.request(
                .metaLeads(
                    page: leadsPage,
                    pageSize: 25,
                    search: leadSearchText.isEmpty ? nil : leadSearchText,
                    dialerStatus: leadStatusFilter,
                    state: nil,
                    campaignId: nil,
                    dateFrom: range.start,
                    dateTo: range.end
                )
            )
            if reset {
                self.leads = resp.allLeads
            } else {
                self.leads.append(contentsOf: resp.allLeads)
            }
            self.leadsTotal = resp.total
            self.leadsTotalPages = resp.totalPages ?? 1
        } catch {
            DebugLog.write("metaLeads FAILED: \(error)", tag: "META_DASHBOARD")
        }
    }

    func loadMoreLeads() async {
        leadsPage += 1
        await loadLeads(reset: false)
    }

    /// Re-fetches the media gallery to get a fresh presigned URL for the given image hash.
    /// Concurrent callers share a single in-flight request. Uses `galleryAccountId` so it
    /// works whether the user is on "All Accounts" (first account) or a specific account.
    func refreshGalleryImageURL(imageHash: String) async -> String? {
        guard let accountId = galleryAccountId ?? selectedAccountId ?? accounts.first?.accountId else { return nil }

        if galleryRefreshTask == nil {
            let client = apiClient
            galleryRefreshTask = Task { [weak self] in
                defer { Task { @MainActor [weak self] in self?.galleryRefreshTask = nil } }
                do {
                    let fresh: MetaMediaGalleryResponse = try await client.request(
                        .metaMediaGallery(accountId: accountId, limit: 50))
                    await MainActor.run { self?.mediaGallery = fresh }
                    return fresh
                } catch {
                    DebugLog.write("metaMediaGallery refresh FAILED: \(error)", tag: "META_DASHBOARD")
                    return nil
                }
            }
        }
        let fresh = await galleryRefreshTask?.value
        return fresh?.images.first { $0.imageHash == imageHash }?.url
    }

    func loadImagePerformance(imageHash: String) async -> MetaImagePerformance? {
        let range = dateRange
        guard let accountId = galleryAccountId ?? selectedAccountId ?? accounts.first?.accountId else { return nil }
        do {
            let perf: MetaImagePerformance = try await apiClient.request(
                .metaImagePerformance(accountId: accountId, imageHash: imageHash, startDate: range.start, endDate: range.end))
            return perf
        } catch {
            DebugLog.write("metaImagePerformance FAILED: \(error)", tag: "META_DASHBOARD")
            return nil
        }
    }

    func loadAudience() async {
        guard !isLoadingAudience, !audienceLoaded else { return }
        isLoadingAudience = true
        defer { isLoadingAudience = false }

        let range = dateRange
        let acc = selectedAccountId

        do { self.ageBreakdown = try await apiClient.request(
            .metaDemographicsAge(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsAge FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.genderBreakdown = try await apiClient.request(
            .metaDemographicsGender(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsGender FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.ageGenderHeatmap = try await apiClient.request(
            .metaDemographicsAgeGenderHeatmap(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsAgeGenderHeatmap FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.platformBreakdown = try await apiClient.request(
            .metaDemographicsPlatform(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsPlatform FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.interestBreakdown = try await apiClient.request(
            .metaDemographicsInterest(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsInterest FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.locationBreakdown = try await apiClient.request(
            .metaDemographicsLocation(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsLocation FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.states = try await apiClient.request(
            .metaDemographicsStates(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsStates FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.cities = try await apiClient.request(
            .metaDemographicsCities(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsCities FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.radiusBands = try await apiClient.request(
            .metaDemographicsRadius(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsRadius FAILED: \(error)", tag: "META_DASHBOARD") }

        do { self.dmaMarkets = try await apiClient.request(
            .metaDemographicsDMA(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil))
        } catch { DebugLog.write("metaDemographicsDMA FAILED: \(error)", tag: "META_DASHBOARD") }

        audienceLoaded = true
    }

    func loadSummary() async {
        guard !isLoadingSummary else { return }
        isLoadingSummary = true
        defer { isLoadingSummary = false }
        errorMessage = nil

        let range = dateRange
        let acc = selectedAccountId

        do {
            self.kpis = try await apiClient.request(
                .metaKPIs(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil)
            )
        } catch {
            DebugLog.write("metaKPIs FAILED: \(error)", tag: "META_DASHBOARD")
            if kpis == nil {
                errorMessage = (error as? APIError)?.errorDescription ?? "Failed to load Meta Ads data."
            }
        }
        do {
            self.funnel = try await apiClient.request(
                .metaFunnel(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil)
            )
        } catch { DebugLog.write("metaFunnel FAILED: \(error)", tag: "META_DASHBOARD") }

        do {
            self.timeseries = try await apiClient.request(
                .metaTimeseries(startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil)
            )
        } catch { DebugLog.write("metaTimeseries FAILED: \(error)", tag: "META_DASHBOARD") }

        do {
            self.topCampaigns = try await apiClient.request(
                .metaTopCampaigns(days: range.days, limit: 5, accountId: acc, campaignId: nil)
            )
        } catch { DebugLog.write("metaTopCampaigns FAILED: \(error)", tag: "META_DASHBOARD") }

        summaryLoaded = true
    }

    func loadCampaigns() async {
        guard !isLoadingCampaigns, !campaignsLoaded else { return }
        isLoadingCampaigns = true
        defer { isLoadingCampaigns = false }

        let range = dateRange
        let acc = selectedAccountId

        do {
            self.allCampaigns = try await apiClient.request(
                .metaCampaigns(days: range.days, status: nil, accountId: acc, campaignId: nil, minSpend: nil)
            )
        } catch { DebugLog.write("metaCampaigns FAILED: \(error)", tag: "META_DASHBOARD") }

        do {
            self.pacingData = try await apiClient.request(
                .metaCampaignsPacing(accountId: acc)
            )
        } catch { DebugLog.write("metaCampaignsPacing FAILED: \(error)", tag: "META_DASHBOARD") }

        do {
            self.topAdsLeads = try await apiClient.request(
                .metaTopAdsLeads(limit: 10, startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil)
            )
        } catch { DebugLog.write("metaTopAdsLeads FAILED: \(error)", tag: "META_DASHBOARD") }

        do {
            self.topAdsEfficiency = try await apiClient.request(
                .metaTopAdsEfficiency(limit: 10, startDate: range.start, endDate: range.end, accountId: acc, campaignId: nil)
            )
        } catch { DebugLog.write("metaTopAdsEfficiency FAILED: \(error)", tag: "META_DASHBOARD") }

        campaignsLoaded = true
    }

    var selectedAccountLabel: String {
        if let acc = selectedAccountId, let m = accounts.first(where: { $0.accountId == acc }) {
            return m.name
        }
        return accounts.isEmpty ? "All Accounts" : "All Accounts (\(accounts.count))"
    }

    // MARK: - KPI formatting

    var kpiCards: [SparklineKPIData] {
        guard let k = kpis else { return [] }
        return [
            SparklineKPIData(title: "Spend", value: SynthFormat.currency(k.spend?.value),
                             trend: k.spend?.delta, spark: k.spend?.trend, icon: "dollarsign.circle"),
            SparklineKPIData(title: "Leads", value: SynthFormat.int(k.leads?.value.map(Int.init)),
                             trend: k.leads?.delta, spark: k.leads?.trend, icon: "person.fill"),
            SparklineKPIData(title: "CPL", value: SynthFormat.currency(k.cpl?.value),
                             trend: k.cpl?.delta.map { -$0 }, spark: k.cpl?.trend, icon: "arrow.down.circle"),
            SparklineKPIData(title: "Impressions", value: SynthFormat.int(k.impressions?.value.map(Int.init)),
                             trend: k.impressions?.delta, spark: k.impressions?.trend, icon: "eye"),
            SparklineKPIData(title: "Clicks", value: SynthFormat.int(k.clicks?.value.map(Int.init)),
                             trend: k.clicks?.delta, spark: k.clicks?.trend, icon: "cursorarrow.click.2"),
            SparklineKPIData(title: "CTR", value: fmtPct(k.ctr?.value),
                             trend: k.ctr?.delta, spark: k.ctr?.trend, icon: "percent"),
            SparklineKPIData(title: "Reach", value: SynthFormat.int(k.reach?.value.map(Int.init)),
                             trend: k.reach?.delta, spark: k.reach?.trend, icon: "antenna.radiowaves.left.and.right"),
            SparklineKPIData(title: "Frequency", value: String(format: "%.2f", k.frequency?.value ?? 0),
                             trend: k.frequency?.delta, spark: k.frequency?.trend, icon: "repeat"),
        ]
    }

    private func fmtPct(_ v: Double?) -> String {
        guard let v else { return "0%" }
        // Meta /kpis returns CTR as percentage (e.g., 1.23 = 1.23%), not a fraction
        return String(format: "%.2f%%", v)
    }
}

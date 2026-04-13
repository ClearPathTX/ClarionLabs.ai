import SwiftUI
import Charts

@MainActor @Observable
final class MetaAdsDashboardViewModel {
    var kpis: MetaAdsKPIs?
    var campaigns: [MetaCampaign] = []
    var topAds: [MetaAd] = []
    var timeseries: [MetaTimeSeriesPoint] = []
    var funnel: MetaAdsFunnel?
    var isLoading = false
    var error: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) { self.apiClient = apiClient }

    func load(startDate: String?, endDate: String?) async {
        isLoading = true
        error = nil

        // Sequential awaits — async let crashes in Swift 6 strict concurrency.
        // Per-call do/catch so one failure doesn't kill siblings; errors are logged
        // and the kpis failure surfaces to the UI (primary metric).
        do {
            kpis = try await apiClient.cachedRequest(
                .metaKPIs(startDate: startDate, endDate: endDate),
                ttl: CacheTTL.dashboard, policy: .cacheFirst
            )
        } catch {
            DebugLog.write("metaKPIs FAILED: \(error)", tag: "META_DASHBOARD")
            if kpis == nil {
                self.error = (error as? APIError)?.errorDescription ?? "Failed to load Meta Ads data."
            }
        }

        do {
            campaigns = try await apiClient.cachedRequest(
                .metaCampaigns(status: "active", limit: 10, sortBy: "leads", startDate: startDate, endDate: endDate),
                ttl: CacheTTL.dashboard, policy: .cacheFirst
            )
        } catch {
            DebugLog.write("metaCampaigns FAILED: \(error)", tag: "META_DASHBOARD")
        }

        do {
            topAds = try await apiClient.cachedRequest(
                .metaTopAdsLeads(limit: 5, startDate: startDate, endDate: endDate),
                ttl: CacheTTL.dashboard, policy: .cacheFirst
            )
        } catch {
            DebugLog.write("metaTopAdsLeads FAILED: \(error)", tag: "META_DASHBOARD")
        }

        do {
            timeseries = try await apiClient.cachedRequest(
                .metaTimeseries(startDate: startDate, endDate: endDate),
                ttl: CacheTTL.dashboard, policy: .cacheFirst
            )
        } catch {
            DebugLog.write("metaTimeseries FAILED: \(error)", tag: "META_DASHBOARD")
        }

        do {
            funnel = try await apiClient.cachedRequest(
                .metaFunnel(startDate: startDate, endDate: endDate),
                ttl: CacheTTL.dashboard, policy: .cacheFirst
            )
        } catch {
            DebugLog.write("metaFunnel FAILED: \(error)", tag: "META_DASHBOARD")
        }

        isLoading = false
    }
}

struct MetaAdsDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: MetaAdsDashboardViewModel?
    @State private var startDate: String?
    @State private var endDate: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                if vm.isLoading && vm.kpis == nil {
                    DashboardSkeleton()
                } else {
                    content(vm)
                }
            } else {
                ProgressView().tint(Color.clCyan)
            }
        }
        .task {
            if viewModel == nil {
                let dates = defaultDates()
                startDate = dates.start
                endDate = dates.end
                let vm = MetaAdsDashboardViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.load(startDate: dates.start, endDate: dates.end)
            }
        }
    }

    @ViewBuilder
    private func content(_ vm: MetaAdsDashboardViewModel) -> some View {
        ScrollView {
            VStack(spacing: 16) {
                // KPIs
                if let kpis = vm.kpis {
                    kpiSection(kpis)
                }

                // Funnel
                if let funnel = vm.funnel {
                    funnelSection(funnel)
                }

                // Time Series Chart
                if !vm.timeseries.isEmpty {
                    timeSeriesChart(vm.timeseries)
                }

                // Campaigns
                if !vm.campaigns.isEmpty {
                    campaignSection(vm.campaigns)
                }

                // Top Ads
                if !vm.topAds.isEmpty {
                    topAdsSection(vm.topAds)
                }
            }
            .padding(16)
        }
        .refreshable {
            await vm.load(startDate: startDate, endDate: endDate)
        }
    }

    // MARK: - KPIs

    @ViewBuilder
    private func kpiSection(_ kpis: MetaAdsKPIs) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 10) {
                kpiCard("Spend", formatCurrency(kpis.spend?.value), delta: kpis.spend?.delta)
                kpiCard("Leads", formatInt(kpis.leads?.value), delta: kpis.leads?.delta)
                kpiCard("CPL", formatCurrency(kpis.cpl?.value), delta: kpis.cpl?.delta, invertDelta: true)
                kpiCard("CTR", formatPercent(kpis.ctr?.value), delta: kpis.ctr?.delta)
                kpiCard("Clicks", formatInt(kpis.clicks?.value), delta: kpis.clicks?.delta)
                kpiCard("Reach", formatInt(kpis.reach?.value), delta: kpis.reach?.delta)
            }
        }
    }

    @ViewBuilder
    private func kpiCard(_ title: String, _ value: String, delta: Double? = nil, invertDelta: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
            Text(value)
                .font(.headline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
            if let delta {
                let isPositive = invertDelta ? delta <= 0 : delta >= 0
                HStack(spacing: 2) {
                    Image(systemName: delta >= 0 ? "arrow.up.right" : "arrow.down.right")
                    Text(String(format: "%+.1f%%", delta))
                }
                .font(.caption2)
                .foregroundStyle(isPositive ? Color.clGreen : Color.clError)
            }
        }
        .frame(minWidth: 100)
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Funnel

    @ViewBuilder
    private func funnelSection(_ funnel: MetaAdsFunnel) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Funnel")
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clCyan)

            let stages: [(String, Int)] = [
                ("Impressions", funnel.impressions ?? 0),
                ("Clicks", funnel.clicks ?? 0),
                ("Landing Page", funnel.landingPageViews ?? 0),
                ("Leads", funnel.leads ?? 0),
                ("VOB Verified", funnel.vobVerified ?? 0),
                ("Admitted", funnel.admitted ?? 0)
            ]
            let maxVal = Double(stages.map(\.1).max() ?? 1)

            ForEach(stages, id: \.0) { stage in
                HStack {
                    Text(stage.0)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .frame(width: 90, alignment: .leading)

                    GeometryReader { geo in
                        let w = maxVal > 0 ? (Double(stage.1) / maxVal) * geo.size.width : 0
                        RoundedRectangle(cornerRadius: 3)
                            .fill(LinearGradient.clPrimaryGradient)
                            .frame(width: max(w, 2), height: 14)
                    }
                    .frame(height: 14)

                    Text("\(stage.1)")
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(Color.clTextPrimary)
                        .frame(width: 60, alignment: .trailing)
                }
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - Time Series

    @ViewBuilder
    private func timeSeriesChart(_ data: [MetaTimeSeriesPoint]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Daily Spend & Leads")
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clCyan)

            Chart {
                ForEach(data) { point in
                    if let date = point.date, let spend = point.spend {
                        LineMark(
                            x: .value("Date", date),
                            y: .value("Spend", spend),
                            series: .value("Metric", "Spend")
                        )
                        .foregroundStyle(Color.clPrimary)
                    }
                }
            }
            .frame(height: 180)
            .chartXAxis { AxisMarks(values: .automatic(desiredCount: 5)) }
            .chartYAxis {
                AxisMarks { value in
                    AxisValueLabel {
                        if let v = value.as(Double.self) {
                            Text("$\(Int(v))")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                }
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - Campaigns

    @ViewBuilder
    private func campaignSection(_ campaigns: [MetaCampaign]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Campaigns")
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clCyan)

            ForEach(campaigns) { campaign in
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(campaign.campaignName ?? "Unknown")
                            .font(.subheadline)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .lineLimit(1)
                        Spacer()
                        if let status = campaign.status {
                            Text(status.capitalized)
                                .font(.caption2)
                                .foregroundStyle(status == "ACTIVE" ? Color.clGreen : Color.clTextTertiary)
                        }
                    }

                    HStack(spacing: 16) {
                        metricLabel("Spend", formatCurrency(campaign.spend))
                        metricLabel("Leads", "\(campaign.leads ?? 0)")
                        metricLabel("CPL", formatCurrency(campaign.cpl))
                        metricLabel("CTR", formatPercent(campaign.ctr))
                    }
                }
                .padding(10)
                .background(Color.clBackground)
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - Top Ads

    @ViewBuilder
    private func topAdsSection(_ ads: [MetaAd]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Top Ads by Leads")
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clCyan)

            ForEach(ads) { ad in
                HStack(spacing: 10) {
                    if let thumb = ad.thumbnailUrl, let url = URL(string: thumb) {
                        AsyncImage(url: url) { image in
                            image.resizable().scaledToFill()
                        } placeholder: {
                            Color.clBorder
                        }
                        .frame(width: 48, height: 48)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                    }

                    VStack(alignment: .leading, spacing: 2) {
                        Text(ad.adName ?? "Unknown")
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .lineLimit(1)
                        Text(ad.campaignName ?? "")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                            .lineLimit(1)
                    }

                    Spacer()

                    VStack(alignment: .trailing, spacing: 2) {
                        Text("\(ad.leads ?? 0) leads")
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clCyan)
                        Text(formatCurrency(ad.cpl) + " CPL")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextSecondary)
                    }
                }
                .padding(8)
                .background(Color.clBackground)
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - Helpers

    @ViewBuilder
    private func metricLabel(_ title: String, _ value: String) -> some View {
        VStack(spacing: 1) {
            Text(value)
                .font(.caption)
                .fontWeight(.medium)
                .foregroundStyle(Color.clTextPrimary)
            Text(title)
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)
        }
    }

    private func formatCurrency(_ value: Double?) -> String {
        guard let v = value else { return "--" }
        return String(format: "$%.2f", v)
    }

    private func formatInt(_ value: Double?) -> String {
        guard let v = value else { return "--" }
        return "\(Int(v))"
    }

    private func formatPercent(_ value: Double?) -> String {
        guard let v = value else { return "--" }
        return String(format: "%.2f%%", v)
    }

    private func defaultDates() -> (start: String?, end: String?) {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withFullDate]
        let now = Date()
        return (formatter.string(from: Calendar.current.date(byAdding: .day, value: -30, to: now)!), formatter.string(from: now))
    }
}

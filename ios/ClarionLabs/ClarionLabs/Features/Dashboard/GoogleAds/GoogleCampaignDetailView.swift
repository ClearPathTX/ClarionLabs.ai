import SwiftUI
import Charts

struct GoogleCampaignDetailView: View {
    let campaignId: Int
    let campaignName: String
    let days: Int

    @Environment(APIClient.self) private var apiClient
    @State private var detail: CampaignDetailResponse?
    @State private var isLoading = false
    @State private var errorMessage: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if isLoading && detail == nil {
                ProgressView().tint(Color.clCyan)
            } else if let error = errorMessage, detail == nil {
                VStack(spacing: 12) {
                    Text(error).foregroundStyle(Color.clTextSecondary).multilineTextAlignment(.center)
                    Button("Retry") { Task { await load() } }
                        .buttonStyle(.borderedProminent).tint(Color.clPrimary)
                }
                .padding()
            } else if let d = detail {
                content(d)
            }
        }
        .navigationTitle(campaignName)
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
    }

    @ViewBuilder
    private func content(_ d: CampaignDetailResponse) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 20) {
                infoCard(d.campaignInfo)
                kpisGrid(d.kpis)

                if let funnel = d.leadFunnel {
                    funnelCard(funnel)
                }

                if let ts = d.timeSeries, !ts.isEmpty {
                    timeSeriesCard(ts)
                }

                if let kw = d.keywords, !kw.topPerformers.isEmpty {
                    keywordsCard(title: "Top Keywords", keywords: kw.topPerformers, positive: true)
                }

                if let kw = d.keywords, !kw.lowQualityKeywords.isEmpty {
                    keywordsCard(title: "Low Quality Keywords", keywords: kw.lowQualityKeywords, positive: false)
                }

                if let ag = d.adGroups, !ag.topPerformers.isEmpty {
                    adGroupsCard(ag)
                }

                if let recs = d.recommendations, !recs.isEmpty {
                    recommendationsCard(recs)
                }

                Spacer().frame(height: 24)
            }
            .padding(.horizontal, 16)
            .padding(.top, 12)
        }
        .refreshable { await load() }
    }

    // MARK: - Info

    @ViewBuilder
    private func infoCard(_ info: CampaignDetailInfo) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(info.campaignName)
                    .font(.headline)
                    .foregroundStyle(Color.clTextPrimary)
                    .lineLimit(2)
                Spacer()
                statusBadge(info.status)
            }
            HStack(spacing: 10) {
                if let type = info.advertisingChannelType ?? info.campaignType {
                    infoPill("Type", type)
                }
                if let budget = info.budgetAmount {
                    infoPill("Budget", SynthFormat.currency(budget))
                }
                if let roas = info.targetRoas {
                    infoPill("Target ROAS", String(format: "%.2f", roas))
                }
                Spacer()
            }
            if let strategy = info.bidStrategyType {
                Text("Bid strategy: \(strategy)")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }
        }
        .padding(16)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(
            RoundedRectangle(cornerRadius: 16)
                .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
        )
    }

    private func statusBadge(_ status: String) -> some View {
        let active = status.uppercased() == "ENABLED" || status.uppercased() == "ACTIVE"
        return Text(status.uppercased())
            .font(.system(size: 9, weight: .bold))
            .padding(.horizontal, 6).padding(.vertical, 3)
            .background((active ? Color.clSuccess : Color.clTextTertiary).opacity(0.18))
            .foregroundStyle(active ? Color.clSuccess : Color.clTextTertiary)
            .clipShape(Capsule())
    }

    private func infoPill(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label.uppercased())
                .font(.system(size: 9, weight: .semibold))
                .foregroundStyle(Color.clTextTertiary)
            Text(value)
                .font(.caption)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clTextPrimary)
        }
    }

    // MARK: - KPIs

    @ViewBuilder
    private func kpisGrid(_ k: CampaignDetailKPIs) -> some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
            DashboardKPICard(data: KPICardData(title: "Spend", value: SynthFormat.currency(k.totalSpend), icon: "dollarsign.circle"))
            DashboardKPICard(data: KPICardData(title: "Conversions", value: String(format: "%.1f", k.totalConversions), icon: "checkmark.circle"))
            DashboardKPICard(data: KPICardData(title: "Clicks", value: SynthFormat.int(k.totalClicks), icon: "cursorarrow.click.2"))
            DashboardKPICard(data: KPICardData(title: "Impressions", value: SynthFormat.int(k.totalImpressions), icon: "eye"))
            DashboardKPICard(data: KPICardData(title: "CTR", value: String(format: "%.2f%%", k.avgCtr * 100), icon: "percent"))
            DashboardKPICard(data: KPICardData(title: "CPA", value: SynthFormat.currency(k.costPerConversion), icon: "chart.line.downtrend.xyaxis"))
            DashboardKPICard(data: KPICardData(title: "ROAS", value: String(format: "%.2f", k.roas), icon: "chart.line.uptrend.xyaxis"))
            DashboardKPICard(data: KPICardData(title: "Admit Rate", value: String(format: "%.1f%%", k.admissionRate * 100), icon: "person.fill.checkmark"))
        }
    }

    // MARK: - Funnel

    @ViewBuilder
    private func funnelCard(_ f: CampaignLeadFunnel) -> some View {
        DashboardCard(title: "Lead Funnel", icon: "arrow.down.right.circle") {
            VStack(spacing: 8) {
                funnelRow("Impressions", value: f.impressions, total: f.impressions)
                funnelRow("Clicks", value: f.clicks, total: f.impressions, rate: f.impressionToClickRate)
                funnelRow("Leads", value: f.leads, total: f.clicks, rate: f.clickToLeadRate)
                funnelRow("VOB Verified", value: f.vobVerified, total: f.leads, rate: f.leadToVobRate)
                funnelRow("Admissions", value: f.admissions, total: f.vobVerified, rate: f.vobToAdmissionRate)
            }
        }
    }

    private func funnelRow(_ label: String, value: Int, total: Int, rate: Double? = nil) -> some View {
        let widthFraction: Double = total > 0 ? min(1.0, Double(value) / Double(total)) : 0
        return HStack(spacing: 10) {
            Text(label)
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
                .frame(width: 110, alignment: .leading)
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    RoundedRectangle(cornerRadius: 4)
                        .fill(Color.clNavy500.opacity(0.3))
                    RoundedRectangle(cornerRadius: 4)
                        .fill(LinearGradient.clPrimaryGradient)
                        .frame(width: geo.size.width * widthFraction)
                }
            }
            .frame(height: 16)
            VStack(alignment: .trailing, spacing: 0) {
                Text(SynthFormat.int(value))
                    .font(.caption2)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)
                if let rate {
                    Text(String(format: "%.1f%%", rate * 100))
                        .font(.system(size: 9))
                        .foregroundStyle(Color.clCyan)
                }
            }
            .frame(width: 58, alignment: .trailing)
        }
    }

    // MARK: - Time series

    @ViewBuilder
    private func timeSeriesCard(_ ts: [CampaignDetailTimePoint]) -> some View {
        DashboardCard(title: "Performance Over Time", icon: "chart.xyaxis.line") {
            Chart(ts) { p in
                if let date = p.parsedDate {
                    LineMark(x: .value("Date", date), y: .value("Clicks", p.clicks))
                        .foregroundStyle(by: .value("Metric", "Clicks"))
                        .interpolationMethod(.catmullRom)
                    LineMark(x: .value("Date", date), y: .value("Conversions", Int(p.conversions)))
                        .foregroundStyle(by: .value("Metric", "Conversions"))
                        .interpolationMethod(.catmullRom)
                }
            }
            .chartForegroundStyleScale(["Clicks": Color.clPrimary, "Conversions": Color.clCyan])
            .chartLegend(position: .bottom, alignment: .leading)
            .chartXAxis {
                AxisMarks(values: .automatic(desiredCount: 5)) { _ in
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .chartYAxis {
                AxisMarks(position: .leading) { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .frame(height: 200)
        }
    }

    // MARK: - Keywords

    @ViewBuilder
    private func keywordsCard(title: String, keywords: [CampaignKeywordDetail], positive: Bool) -> some View {
        DashboardCard(title: title, icon: positive ? "star.fill" : "exclamationmark.triangle") {
            VStack(spacing: 0) {
                ForEach(keywords.prefix(10)) { kw in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(kw.keywordText)
                                .font(.caption)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Spacer()
                            Text(kw.matchType.uppercased())
                                .font(.system(size: 8, weight: .bold))
                                .padding(.horizontal, 5).padding(.vertical, 2)
                                .background(Color.clPrimary.opacity(0.15))
                                .foregroundStyle(Color.clPrimary)
                                .clipShape(Capsule())
                            if let qs = kw.qualityScore {
                                Text("QS \(qs)")
                                    .font(.system(size: 9, weight: .semibold))
                                    .foregroundStyle(qs >= 7 ? Color.clSuccess : (qs >= 4 ? Color.clWarning : Color.clError))
                            }
                        }
                        HStack(spacing: 10) {
                            MetricPill(label: "Clicks", value: SynthFormat.int(kw.clicks))
                            MetricPill(label: "CTR", value: String(format: "%.2f%%", kw.ctr * 100))
                            MetricPill(label: "Conv", value: String(format: "%.0f", kw.conversions))
                            MetricPill(label: "CPA", value: SynthFormat.currency(kw.costPerConversion))
                        }
                    }
                    .padding(.vertical, 8)
                    if kw.id != keywords.prefix(10).last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    // MARK: - Ad groups

    @ViewBuilder
    private func adGroupsCard(_ ag: CampaignAdGroupAnalysis) -> some View {
        DashboardCard(title: "Ad Groups (\(ag.totalAdGroups))", icon: "rectangle.3.group") {
            VStack(spacing: 0) {
                ForEach(ag.topPerformers.prefix(10)) { g in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(g.adGroupName)
                                .font(.caption)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Text("\(SynthFormat.int(g.clicks)) clicks · \(SynthFormat.currency(g.cost))")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(String(format: "%.1f", g.conversions))
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("conv")
                                .font(.system(size: 9))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    .padding(.vertical, 8)
                    if g.id != ag.topPerformers.prefix(10).last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    // MARK: - Recommendations

    @ViewBuilder
    private func recommendationsCard(_ recs: [CampaignRecommendation]) -> some View {
        DashboardCard(title: "Recommendations", icon: "lightbulb") {
            VStack(alignment: .leading, spacing: 14) {
                ForEach(recs) { r in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(r.priority.uppercased())
                                .font(.system(size: 9, weight: .bold))
                                .padding(.horizontal, 6).padding(.vertical, 2)
                                .background(priorityColor(r.priority).opacity(0.18))
                                .foregroundStyle(priorityColor(r.priority))
                                .clipShape(Capsule())
                            Text(r.category.uppercased())
                                .font(.system(size: 9, weight: .semibold))
                                .foregroundStyle(Color.clTextTertiary)
                            Spacer()
                        }
                        Text(r.title)
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                        Text(r.description)
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        if !r.expectedImpact.isEmpty {
                            Label(r.expectedImpact, systemImage: "arrow.up.right")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clCyan)
                        }
                        if !r.actionItems.isEmpty {
                            VStack(alignment: .leading, spacing: 3) {
                                ForEach(Array(r.actionItems.enumerated()), id: \.offset) { _, item in
                                    HStack(alignment: .top, spacing: 6) {
                                        Text("•").font(.caption).foregroundStyle(Color.clCyan)
                                        Text(item).font(.caption).foregroundStyle(Color.clTextSecondary)
                                    }
                                }
                            }
                            .padding(.top, 2)
                        }
                    }
                }
            }
        }
    }

    private func priorityColor(_ p: String) -> Color {
        switch p.lowercased() {
        case "high", "critical": return .clError
        case "medium": return .clWarning
        default: return .clCyan
        }
    }

    // MARK: - Loading

    @MainActor
    private func load() async {
        guard !isLoading else { return }
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }
        do {
            self.detail = try await apiClient.request(
                .analyticsCampaignDetails(campaignId: campaignId, days: days)
            )
        } catch {
            DebugLog.write("analyticsCampaignDetails FAILED: \(error)", tag: "GOOGLE_CAMPAIGN_DETAIL")
            if detail == nil {
                errorMessage = (error as? APIError)?.errorDescription ?? "Failed to load campaign details."
            }
        }
    }
}

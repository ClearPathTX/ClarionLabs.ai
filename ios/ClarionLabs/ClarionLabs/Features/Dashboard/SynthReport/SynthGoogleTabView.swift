import SwiftUI
import Charts

/// Google Ads tab. Mirrors web SynthReport Google tab — summary KPIs,
/// daily spend trend, campaign list, top keywords with quality scores.
struct SynthGoogleTabView: View {
    let vm: SynthDashboardViewModel

    var body: some View {
        Group {
            if vm.isLoadingGoogle && vm.googleSummary == nil {
                DashboardSkeleton()
            } else if let error = vm.googleError, vm.googleSummary == nil {
                errorState(error)
            } else if vm.googleSummary == nil {
                EmptyView()
            } else {
                content
            }
        }
    }

    private var content: some View {
        VStack(spacing: 20) {
            SynthTakeawaysCard(vm: vm, reportType: "google_ads")
            kpiRow

            if let trend = vm.googleSummary?.dailyTrend, !trend.isEmpty {
                dailyTrendChart(trend)
            }

            if let goals = vm.googleSummary?.conversionGoals, !goals.isEmpty {
                conversionGoals(goals)
            }

            if let camps = vm.googleSummary?.campaigns, !camps.isEmpty {
                campaignsTable(camps)
            }

            if !vm.googleKeywords.isEmpty {
                keywordsTable(vm.googleKeywords)
            }

            Spacer().frame(height: 20)
        }
    }

    // MARK: - KPIs

    private var kpiRow: some View {
        let s = vm.googleSummary?.summary
        let cards: [KPICardData] = [
            KPICardData(title: "SPEND", value: SynthFormat.currency(s?.spend), icon: "dollarsign.circle.fill"),
            KPICardData(title: "IMPRESSIONS", value: SynthFormat.int(s?.impressions), icon: "eye"),
            KPICardData(title: "CLICKS", value: SynthFormat.int(s?.clicks), icon: "cursorarrow.click"),
            KPICardData(title: "CTR", value: SynthFormat.percent(s?.ctr), icon: "percent"),
            KPICardData(title: "CPC", value: SynthFormat.currency(s?.cpc), icon: "arrow.right.circle"),
            KPICardData(title: "CONVERSIONS", value: SynthFormat.decimal(s?.conversions), icon: "checkmark.circle.fill"),
            KPICardData(title: "ROAS", value: SynthFormat.decimal(s?.roas), icon: "trophy"),
        ]

        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(cards) { OverviewKPICard(data: $0) }
            }
        }
    }

    // MARK: - Daily trend

    private func dailyTrendChart(_ points: [SynthChannelDailyPoint]) -> some View {
        DashboardCard(title: "DAILY SPEND", icon: "chart.xyaxis.line") {
            Chart {
                ForEach(points) { p in
                    if let date = p.parsedDate {
                        LineMark(
                            x: .value("Date", date),
                            y: .value("Spend", p.spend ?? 0)
                        )
                        .foregroundStyle(Color.clPrimary)
                        .interpolationMethod(.catmullRom)
                        .lineStyle(StrokeStyle(lineWidth: 2))

                        AreaMark(
                            x: .value("Date", date),
                            y: .value("Spend", p.spend ?? 0)
                        )
                        .foregroundStyle(
                            LinearGradient(colors: [Color.clPrimary.opacity(0.25), Color.clear],
                                           startPoint: .top, endPoint: .bottom)
                        )
                        .interpolationMethod(.catmullRom)
                    }
                }
            }
            .chartXAxis {
                AxisMarks(values: .automatic(desiredCount: 5)) { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4]))
                        .foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .chartYAxis {
                AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { value in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4]))
                        .foregroundStyle(Color.clBorder)
                    AxisValueLabel {
                        if let v = value.as(Double.self) {
                            Text("$\(Int(v / 1000))k")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                }
            }
            .frame(height: 200)
        }
    }

    // MARK: - Conversion goals

    private func conversionGoals(_ goals: [SynthConversionGoal]) -> some View {
        DashboardCard(title: "CONVERSION GOALS", icon: "target") {
            VStack(spacing: 8) {
                ForEach(goals) { g in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(g.name ?? "—")
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Text((g.category ?? "").uppercased())
                                .font(.system(size: 9, weight: .medium))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        Spacer()
                        Text(SynthFormat.decimal(g.conversions))
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clCyan)
                    }
                    .padding(.vertical, 4)
                }
            }
        }
    }

    // MARK: - Campaigns

    private func campaignsTable(_ camps: [SynthGoogleCampaign]) -> some View {
        DashboardCard(title: "CAMPAIGNS", icon: "megaphone") {
            VStack(spacing: 0) {
                ForEach(camps.prefix(15)) { c in
                    HStack(alignment: .top, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(c.campaignName ?? "Unknown")
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(2)
                            HStack(spacing: 6) {
                                statusBadge(c.status)
                                Text("\(SynthFormat.int(c.clicks)) clicks • \(SynthFormat.percent(c.ctr)) CTR")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(SynthFormat.currency(c.spend))
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("\(SynthFormat.decimal(c.conversions)) conv")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clCyan)
                        }
                    }
                    .padding(.vertical, 8)
                    if c.id != camps.prefix(15).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    // MARK: - Keywords

    private func keywordsTable(_ kws: [SynthKeyword]) -> some View {
        DashboardCard(title: "TOP KEYWORDS BY SPEND", icon: "key") {
            VStack(spacing: 0) {
                ForEach(kws.prefix(20)) { k in
                    HStack(alignment: .top, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(k.keyword ?? "—")
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            HStack(spacing: 6) {
                                Text(k.matchType ?? "")
                                    .font(.system(size: 9, weight: .medium))
                                    .foregroundStyle(Color.clTextTertiary)
                                if let qs = k.qualityScore {
                                    Text("• QS \(String(format: "%.1f", qs))")
                                        .font(.system(size: 9))
                                        .foregroundStyle(qualityColor(qs))
                                }
                            }
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(SynthFormat.currency(k.cost))
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("\(SynthFormat.decimal(k.conversions)) conv")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clCyan)
                        }
                    }
                    .padding(.vertical, 8)
                    if k.id != kws.prefix(20).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func statusBadge(_ status: String?) -> some View {
        Text((status ?? "—").capitalized)
            .font(.system(size: 9, weight: .medium))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(statusColor(status).opacity(0.15))
            .foregroundStyle(statusColor(status))
            .clipShape(Capsule())
    }

    private func statusColor(_ status: String?) -> Color {
        switch (status ?? "").uppercased() {
        case "ENABLED", "ACTIVE": return .clSuccess
        case "PAUSED": return .clWarning
        case "REMOVED", "DELETED": return .clTextTertiary
        default: return .clTextSecondary
        }
    }

    private func qualityColor(_ q: Double) -> Color {
        if q >= 7 { return .clSuccess }
        if q >= 5 { return .clWarning }
        return .clError
    }

    private func errorState(_ msg: String) -> some View {
        VStack(spacing: 12) {
            Image(systemName: "exclamationmark.triangle")
                .font(.system(size: 36))
                .foregroundStyle(Color.clWarning)
            Text(msg)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
                .multilineTextAlignment(.center)
            Button("Retry") { Task { await vm.loadGoogle() } }
                .buttonStyle(.borderedProminent)
                .tint(Color.clPrimary)
        }
        .padding()
    }
}

// MARK: - Shared formatting helpers

enum SynthFormat {
    static func currency(_ value: Double?) -> String {
        guard let v = value else { return "$0" }
        let f = NumberFormatter()
        f.numberStyle = .currency
        f.maximumFractionDigits = 2
        f.minimumFractionDigits = 2
        return f.string(from: NSNumber(value: v)) ?? "$0"
    }

    static func int(_ value: Int?) -> String {
        guard let v = value else { return "0" }
        let f = NumberFormatter()
        f.numberStyle = .decimal
        return f.string(from: NSNumber(value: v)) ?? "0"
    }

    static func decimal(_ value: Double?) -> String {
        guard let v = value else { return "0" }
        let f = NumberFormatter()
        f.numberStyle = .decimal
        f.maximumFractionDigits = 2
        return f.string(from: NSNumber(value: v)) ?? "0"
    }

    static func percent(_ value: Double?) -> String {
        guard let v = value else { return "0%" }
        return String(format: "%.1f%%", v)
    }
}

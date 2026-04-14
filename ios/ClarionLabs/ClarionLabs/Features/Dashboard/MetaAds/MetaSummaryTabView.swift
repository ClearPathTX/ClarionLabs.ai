import SwiftUI
import Charts

struct MetaSummaryTabView: View {
    @Environment(MetaAdsDashboardViewModel.self) private var vm

    var body: some View {
        VStack(spacing: 20) {
            if vm.isLoadingSummary && vm.kpis == nil {
                DashboardSkeleton()
            } else {
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
                    ForEach(vm.kpiCards) { card in
                        GoogleSparklineKPICard(data: card)
                    }
                }

                if let f = vm.funnel {
                    funnelCard(f)
                }

                if !vm.timeseries.isEmpty {
                    timeseriesCard
                }

                if !vm.topCampaigns.isEmpty {
                    topCampaignsCard
                }
            }
        }
        .task { await vm.loadSummary() }
    }

    // MARK: - Funnel

    private func funnelCard(_ f: MetaAdsFunnel) -> some View {
        DashboardCard(title: "Conversion Funnel", icon: "arrow.down.right.circle") {
            let stages: [(String, Int)] = [
                ("Impressions", f.impressions ?? 0),
                ("Clicks", f.clicks ?? 0),
                ("Landing Page", f.landingPageViews ?? 0),
                ("Leads", f.leads ?? 0),
                ("VOB Verified", f.vobVerified ?? 0),
                ("Admitted", f.admitted ?? 0),
            ]
            let maxVal = Double(stages.map(\.1).max() ?? 1)

            VStack(spacing: 8) {
                ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
                    HStack(spacing: 10) {
                        Text(stage.0)
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                            .frame(width: 100, alignment: .leading)
                        GeometryReader { geo in
                            let w = maxVal > 0 ? (Double(stage.1) / maxVal) * geo.size.width : 0
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 4)
                                    .fill(Color.clNavy500.opacity(0.3))
                                RoundedRectangle(cornerRadius: 4)
                                    .fill(LinearGradient.clPrimaryGradient)
                                    .frame(width: max(w, 2))
                            }
                        }
                        .frame(height: 16)
                        Text(SynthFormat.int(stage.1))
                            .font(.caption2)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                            .frame(width: 58, alignment: .trailing)
                    }
                }
            }
        }
    }

    // MARK: - Dual-axis timeseries

    private var timeseriesCard: some View {
        DashboardCard(title: "Daily Leads & CPL", icon: "chart.xyaxis.line") {
            let points = vm.timeseries.compactMap { p -> (Date, Int, Double)? in
                guard let ds = p.date, let date = parseDate(ds) else { return nil }
                return (date, p.leads ?? 0, p.cpl ?? 0)
            }
            let maxLeads = Double(points.map(\.1).max() ?? 1)
            let maxCPL = points.map(\.2).max() ?? 1

            Chart {
                ForEach(Array(points.enumerated()), id: \.offset) { _, p in
                    BarMark(
                        x: .value("Date", p.0, unit: .day),
                        y: .value("Leads", p.1)
                    )
                    .foregroundStyle(Color.clCyan.opacity(0.75))
                    .cornerRadius(2)

                    if maxCPL > 0, maxLeads > 0 {
                        LineMark(
                            x: .value("Date", p.0, unit: .day),
                            y: .value("Leads (CPL scaled)", p.2 * maxLeads / maxCPL)
                        )
                        .foregroundStyle(Color.clPrimary)
                        .interpolationMethod(.catmullRom)
                        .symbol(Circle())
                        .symbolSize(20)
                    }
                }
            }
            .frame(height: 200)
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
            HStack(spacing: 16) {
                legendDot(color: .clCyan, label: "Leads")
                legendDot(color: .clPrimary, label: "CPL trend")
                Spacer()
            }
            .padding(.top, 4)
        }
    }

    private func legendDot(color: Color, label: String) -> some View {
        HStack(spacing: 5) {
            Circle().fill(color).frame(width: 8, height: 8)
            Text(label).font(.caption2).foregroundStyle(Color.clTextSecondary)
        }
    }

    private func parseDate(_ s: String) -> Date? {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.locale = Locale(identifier: "en_US_POSIX")
        return f.date(from: s)
    }

    // MARK: - Top campaigns

    private var topCampaignsCard: some View {
        DashboardCard(title: "Top Campaigns", icon: "star") {
            VStack(spacing: 0) {
                ForEach(vm.topCampaigns) { c in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(c.campaignName ?? "Unknown")
                                .font(.subheadline)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Spacer()
                            if let s = c.status {
                                Text(s.uppercased())
                                    .font(.system(size: 9, weight: .bold))
                                    .padding(.horizontal, 5).padding(.vertical, 2)
                                    .background((s.uppercased() == "ACTIVE" ? Color.clSuccess : Color.clTextTertiary).opacity(0.18))
                                    .foregroundStyle(s.uppercased() == "ACTIVE" ? Color.clSuccess : Color.clTextTertiary)
                                    .clipShape(Capsule())
                            }
                        }
                        HStack(spacing: 14) {
                            MetricPill(label: "Spend", value: SynthFormat.currency(c.spend))
                            MetricPill(label: "Leads", value: "\(c.leads ?? 0)")
                            MetricPill(label: "CPL", value: SynthFormat.currency(c.cpl))
                            MetricPill(label: "CTR", value: String(format: "%.2f%%", c.ctr ?? 0))
                        }
                    }
                    .padding(.vertical, 10)
                    if c.id != vm.topCampaigns.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }
}

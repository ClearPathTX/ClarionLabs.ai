import SwiftUI
import Charts

/// Meta Ads tab. Mirrors web SynthReport Meta tab — summary KPIs,
/// daily spend, age + gender breakdowns, top creatives.
struct SynthMetaTabView: View {
    let vm: SynthDashboardViewModel

    var body: some View {
        Group {
            if vm.isLoadingMeta && vm.metaSummary == nil {
                DashboardSkeleton()
            } else if let error = vm.metaError, vm.metaSummary == nil {
                errorState(error)
            } else if vm.metaSummary == nil {
                EmptyView()
            } else {
                content
            }
        }
    }

    private var content: some View {
        VStack(spacing: 20) {
            SynthTakeawaysCard(vm: vm, reportType: "meta_ads")
            kpiRow

            if let trend = vm.metaSummary?.dailyTrend, !trend.isEmpty {
                dailyTrendChart(trend)
            }

            if let demo = vm.metaDemographics {
                demographicsSection(demo)
            }

            if let camps = vm.metaSummary?.campaigns, !camps.isEmpty {
                campaignsTable(camps)
            }

            if !vm.metaCreatives.isEmpty {
                creativesList(vm.metaCreatives)
            }

            Spacer().frame(height: 20)
        }
    }

    // MARK: - KPIs

    private var kpiRow: some View {
        let s = vm.metaSummary?.summary
        let cards: [KPICardData] = [
            KPICardData(title: "SPEND", value: SynthFormat.currency(s?.spend), icon: "dollarsign.circle.fill"),
            KPICardData(title: "LEADS", value: SynthFormat.int(s?.leads), icon: "person.2.fill"),
            KPICardData(title: "CPL", value: SynthFormat.currency(s?.cpl), icon: "arrow.right.circle"),
            KPICardData(title: "IMPRESSIONS", value: SynthFormat.int(s?.impressions), icon: "eye"),
            KPICardData(title: "REACH", value: SynthFormat.int(s?.reach), icon: "person.3"),
            KPICardData(title: "CLICKS", value: SynthFormat.int(s?.clicks), icon: "cursorarrow.click"),
            KPICardData(title: "CTR", value: SynthFormat.percent(s?.ctr), icon: "percent"),
            KPICardData(title: "CPM", value: SynthFormat.currency(s?.cpm), icon: "rectangle.stack"),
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
                        .foregroundStyle(Color.purple.opacity(0.85))
                        .interpolationMethod(.catmullRom)
                        .lineStyle(StrokeStyle(lineWidth: 2))

                        AreaMark(
                            x: .value("Date", date),
                            y: .value("Spend", p.spend ?? 0)
                        )
                        .foregroundStyle(
                            LinearGradient(colors: [Color.purple.opacity(0.25), Color.clear],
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

    // MARK: - Demographics

    private func demographicsSection(_ demo: SynthMetaDemographicsResponse) -> some View {
        VStack(spacing: 16) {
            if let ages = demo.ageBreakdown, !ages.isEmpty {
                DashboardCard(title: "AGE BREAKDOWN", icon: "person.crop.circle") {
                    breakdownBars(buckets: ages, colorBuilder: { _ in Color.clCyan })
                }
            }
            if let genders = demo.genderBreakdown, !genders.isEmpty {
                DashboardCard(title: "GENDER BREAKDOWN", icon: "person.2.circle") {
                    breakdownBars(buckets: genders, colorBuilder: { bucket in
                        switch (bucket.gender ?? "").lowercased() {
                        case "male": return Color.blue
                        case "female": return Color.pink
                        default: return Color.gray
                        }
                    })
                }
            }
        }
    }

    private func breakdownBars(buckets: [SynthDemoBucket], colorBuilder: @escaping (SynthDemoBucket) -> Color) -> some View {
        let maxSpend = buckets.map { $0.spend ?? 0 }.max() ?? 1
        return VStack(spacing: 8) {
            ForEach(buckets) { b in
                HStack(spacing: 8) {
                    Text(b.label.capitalized)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .frame(width: 60, alignment: .leading)
                    GeometryReader { geo in
                        let width = maxSpend > 0 ? CGFloat((b.spend ?? 0) / maxSpend) : 0
                        ZStack(alignment: .leading) {
                            RoundedRectangle(cornerRadius: 4)
                                .fill(Color.clNavy700)
                                .frame(height: 22)
                            RoundedRectangle(cornerRadius: 4)
                                .fill(colorBuilder(b))
                                .frame(width: max(geo.size.width * width, 30), height: 22)
                        }
                    }
                    .frame(height: 22)
                    Text(SynthFormat.currency(b.spend))
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clTextPrimary)
                        .frame(width: 70, alignment: .trailing)
                }
            }
        }
    }

    // MARK: - Campaigns

    private func campaignsTable(_ camps: [SynthMetaCampaign]) -> some View {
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
                                Text("\(SynthFormat.int(c.leads)) leads • \(SynthFormat.currency(c.cpl)) CPL")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                        }
                        Spacer()
                        Text(SynthFormat.currency(c.spend))
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                    .padding(.vertical, 8)
                    if c.id != camps.prefix(15).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    // MARK: - Creatives

    private func creativesList(_ creatives: [SynthMetaCreative]) -> some View {
        DashboardCard(title: "TOP CREATIVES BY SPEND", icon: "photo") {
            VStack(spacing: 12) {
                ForEach(creatives.prefix(10)) { c in
                    HStack(alignment: .top, spacing: 10) {
                        if let urlString = c.thumbnailUrl, let url = URL(string: urlString) {
                            AsyncImage(url: url) { phase in
                                switch phase {
                                case .empty:
                                    RoundedRectangle(cornerRadius: 6).fill(Color.clNavy700)
                                case .success(let image):
                                    image.resizable().aspectRatio(contentMode: .fill)
                                case .failure(let error):
                                    RoundedRectangle(cornerRadius: 6)
                                        .fill(Color.clNavy700)
                                        .overlay(Image(systemName: "photo").foregroundStyle(Color.clTextTertiary))
                                        .task { DebugLog.write("Synth creative thumbnail FAILED (\(urlString)): \(error)", tag: "SYNTH_META") }
                                @unknown default:
                                    EmptyView()
                                }
                            }
                            .frame(width: 56, height: 56)
                            .clipShape(RoundedRectangle(cornerRadius: 6))
                        } else {
                            RoundedRectangle(cornerRadius: 6)
                                .fill(Color.clNavy700)
                                .frame(width: 56, height: 56)
                                .overlay(Image(systemName: "photo").foregroundStyle(Color.clTextTertiary))
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            Text(c.headline ?? c.adName ?? "—")
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            if let body = c.body {
                                Text(body)
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                                    .lineLimit(2)
                            }
                            HStack(spacing: 6) {
                                Text("\(SynthFormat.int(c.leads)) leads")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clCyan)
                                Text("• \(SynthFormat.currency(c.cpl)) CPL")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                        }
                        Spacer()
                        Text(SynthFormat.currency(c.spend))
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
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
        case "ACTIVE": return .clSuccess
        case "PAUSED": return .clWarning
        default: return .clTextSecondary
        }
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
            Button("Retry") { Task { await vm.loadMeta() } }
                .buttonStyle(.borderedProminent)
                .tint(Color.clPrimary)
        }
        .padding()
    }
}

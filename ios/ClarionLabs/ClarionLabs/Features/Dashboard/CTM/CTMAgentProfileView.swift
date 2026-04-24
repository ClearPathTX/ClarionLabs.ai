import SwiftUI
import Charts

/// Agent profile drill-down. Loads /ctm-dashboard/agents/{name} and renders
/// the full per-agent view: KPIs, daily trend, status pie, hourly distribution,
/// 7×24 activity heatmap, likelihood, top keywords/sources, geo, recent calls.
struct CTMAgentProfileView: View {
    let agentName: String
    @Environment(APIClient.self) private var apiClient
    @Environment(CTMDashboardViewModel.self) private var vm

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            content
        }
        .navigationTitle(agentName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .task {
            if vm.agentProfiles[agentName] == nil {
                await vm.loadAgentProfile(agentName)
            }
        }
    }

    @ViewBuilder
    private var content: some View {
        let profile = vm.agentProfiles[agentName]
        let loading = vm.loadingAgentProfiles.contains(agentName)
        let error = vm.agentProfileErrors[agentName]

        if loading && profile == nil {
            DashboardSkeleton()
        } else if let error = error, profile == nil {
            VStack(spacing: 12) {
                Image(systemName: "exclamationmark.triangle")
                    .font(.system(size: 40)).foregroundStyle(Color.clWarning)
                Text(error).foregroundStyle(Color.clTextSecondary)
                    .multilineTextAlignment(.center)
                Button("Retry") { Task { await vm.loadAgentProfile(agentName) } }
                    .buttonStyle(.borderedProminent).tint(Color.clPrimary)
            }.padding()
        } else if let profile {
            ScrollView(showsIndicators: false) {
                VStack(spacing: 16) {
                    if let k = profile.kpis { kpiRowReal(k) }
                    if let trend = profile.dailyTrend, !trend.isEmpty {
                        dailyTrend(trend)
                    }
                    if let statuses = profile.statusBreakdown, !statuses.isEmpty {
                        statusBreakdown(statuses)
                    }
                    if let hourly = profile.hourlyDistribution, !hourly.isEmpty {
                        hourlyDistribution(hourly)
                    }
                    if let heatmap = profile.hourlyHeatmap, !heatmap.isEmpty {
                        activityHeatmap(heatmap)
                    }
                    if let likelihood = profile.likelihoodDistribution, !likelihood.isEmpty {
                        likelihoodDistribution(likelihood)
                    }
                    if let kws = profile.topKeywords, !kws.isEmpty {
                        topKeywords(kws)
                    }
                    if let sources = profile.topSources, !sources.isEmpty {
                        topSources(sources)
                    }
                    if let geo = profile.geo, !geo.isEmpty {
                        geoSection(geo)
                    }
                    if let recent = profile.recentCalls, !recent.isEmpty {
                        recentCalls(recent)
                    }
                    Spacer().frame(height: 24)
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
            }
        }
    }

}

// MARK: - Sub-sections (extension to keep main body focused)

extension CTMAgentProfileView {
    fileprivate func kpiRowReal(_ k: CTMAgentProfileKPIs) -> some View {
        let cards: [KPICardData] = [
            KPICardData(title: "TOTAL CALLS", value: SynthFormat.int(k.totalCalls), icon: "phone.fill"),
            KPICardData(title: "ANSWERED",
                        value: SynthFormat.int(k.answeredCalls),
                        subtitle: "\(String(format: "%.0f%%", (k.answerRate ?? 0) * 100)) rate",
                        icon: "phone.arrow.up.right"),
            KPICardData(title: "MISSED", value: SynthFormat.int(k.missedCalls), icon: "phone.down"),
            KPICardData(title: "QUALIFIED", value: SynthFormat.int(k.qualifiedCalls),
                        subtitle: "\(String(format: "%.0f%%", (k.qualificationRate ?? 0) * 100))",
                        icon: "checkmark.seal"),
            KPICardData(title: "1ST CALLS", value: SynthFormat.int(k.firstCalls), icon: "1.circle"),
            KPICardData(title: "UNIQUE", value: SynthFormat.int(k.uniqueCallers), icon: "person.crop.circle"),
            KPICardData(title: "AVG DUR", value: formatDuration(k.avgDurationSeconds), icon: "clock"),
            KPICardData(title: "AVG TALK", value: formatDuration(k.avgTalkTimeSeconds), icon: "waveform"),
            KPICardData(title: "AVG RING", value: formatDuration(k.avgRingTimeSeconds), icon: "bell"),
            KPICardData(title: "LIKELIHOOD", value: String(format: "%.0f", k.avgLikelihood ?? 0), icon: "target"),
        ]
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(cards) { OverviewKPICard(data: $0) }
            }
        }
    }

    fileprivate func dailyTrend(_ points: [CTMVolumeTrendPoint]) -> some View {
        DashboardCard(title: "DAILY CALL VOLUME", icon: "chart.xyaxis.line") {
            Chart {
                ForEach(points) { p in
                    if let date = p.parsedDate {
                        AreaMark(x: .value("Date", date), y: .value("Answered", p.answered ?? 0))
                            .foregroundStyle(Color.clSuccess.opacity(0.35))
                        LineMark(x: .value("Date", date), y: .value("Answered", p.answered ?? 0))
                            .foregroundStyle(Color.clSuccess)
                            .interpolationMethod(.catmullRom)
                        LineMark(x: .value("Date", date), y: .value("Missed", p.missed ?? 0))
                            .foregroundStyle(Color.clError.opacity(0.8))
                            .interpolationMethod(.catmullRom)
                    }
                }
            }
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
            .frame(height: 180)
        }
    }

    fileprivate func statusBreakdown(_ rows: [CTMCallStatusBreakdown]) -> some View {
        DashboardCard(title: "CALL STATUS", icon: "phone.circle") {
            Chart(rows) { row in
                SectorMark(
                    angle: .value("Count", row.count ?? 0),
                    innerRadius: .ratio(0.6),
                    angularInset: 1.5
                )
                .foregroundStyle(CTMDashboardViewModel.statusColor(row.status))
            }
            .frame(height: 150)
            VStack(spacing: 4) {
                ForEach(rows) { row in
                    HStack {
                        Circle().fill(CTMDashboardViewModel.statusColor(row.status))
                            .frame(width: 8, height: 8)
                        Text((row.status ?? "—").capitalized)
                            .font(.caption).foregroundStyle(Color.clTextSecondary)
                        Spacer()
                        Text("\(row.count ?? 0)")
                            .font(.caption).fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                }
            }
        }
    }

    fileprivate func hourlyDistribution(_ buckets: [CTMHourlyBucket]) -> some View {
        DashboardCard(title: "CALLS BY HOUR (ET)", icon: "clock") {
            Chart(buckets) { b in
                BarMark(
                    x: .value("Hour", b.hour ?? 0),
                    y: .value("Calls", b.count ?? 0)
                )
                .foregroundStyle(Color.clCyan)
            }
            .chartXAxis {
                AxisMarks(values: [0, 6, 12, 18, 23]) { v in
                    AxisValueLabel {
                        if let h = v.as(Int.self) {
                            Text("\(h)h").font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                }
            }
            .chartYAxis {
                AxisMarks(position: .leading) { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .frame(height: 140)
        }
    }

    fileprivate func activityHeatmap(_ cells: [CTMHeatmapCell]) -> some View {
        // Build lookup: (day, hour) -> count
        var lookup: [Int: [Int: Int]] = [:]
        var maxCount = 0
        for c in cells {
            let d = c.dow ?? 0, h = c.hour ?? 0, n = c.count ?? 0
            lookup[d, default: [:]][h] = n
            if n > maxCount { maxCount = n }
        }
        let days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

        return DashboardCard(title: "ACTIVITY HEATMAP", icon: "square.grid.3x3") {
            VStack(alignment: .leading, spacing: 3) {
                // Hour header
                HStack(spacing: 2) {
                    Text("").frame(width: 28)
                    ForEach(0..<24, id: \.self) { h in
                        Text(h % 6 == 0 ? "\(h)" : "")
                            .font(.system(size: 7))
                            .foregroundStyle(Color.clTextTertiary)
                            .frame(maxWidth: .infinity)
                    }
                }
                ForEach(0..<7, id: \.self) { d in
                    HStack(spacing: 2) {
                        Text(days[d])
                            .font(.system(size: 9))
                            .foregroundStyle(Color.clTextSecondary)
                            .frame(width: 28, alignment: .leading)
                        ForEach(0..<24, id: \.self) { h in
                            let count = lookup[d]?[h] ?? 0
                            let intensity = maxCount > 0 ? Double(count) / Double(maxCount) : 0
                            RoundedRectangle(cornerRadius: 2)
                                .fill(Color.clCyan.opacity(intensity == 0 ? 0.05 : (0.2 + intensity * 0.8)))
                                .aspectRatio(1, contentMode: .fit)
                                .frame(maxWidth: .infinity)
                        }
                    }
                }
            }
        }
    }

    fileprivate func likelihoodDistribution(_ buckets: [CTMLikelihoodBucket]) -> some View {
        DashboardCard(title: "LIKELIHOOD DISTRIBUTION", icon: "chart.bar.xaxis") {
            Chart(buckets) { b in
                BarMark(
                    x: .value("Range", b.range ?? "?"),
                    y: .value("Count", b.count ?? 0)
                )
                .foregroundStyle(Color.clPrimary)
            }
            .chartYAxis {
                AxisMarks(position: .leading) { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .chartXAxis {
                AxisMarks { _ in AxisValueLabel().foregroundStyle(Color.clTextTertiary) }
            }
            .frame(height: 140)
        }
    }

    fileprivate func topKeywords(_ kws: [CTMKeyword]) -> some View {
        DashboardCard(title: "TOP KEYWORDS", icon: "key") {
            Chart(kws.prefix(10).map { $0 }) { kw in
                BarMark(
                    x: .value("Calls", kw.callCount ?? 0),
                    y: .value("Keyword", kw.keyword ?? "—")
                )
                .foregroundStyle(Color.clCyan)
            }
            .chartXAxis {
                AxisMarks { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .chartYAxis {
                AxisMarks(position: .leading) { _ in
                    AxisValueLabel().font(.system(size: 9)).foregroundStyle(Color.clTextTertiary)
                }
            }
            .frame(height: CGFloat(min(kws.count, 10)) * 26 + 40)
        }
    }

    fileprivate func topSources(_ rows: [CTMTrackingSource]) -> some View {
        DashboardCard(title: "TOP SOURCES", icon: "antenna.radiowaves.left.and.right") {
            VStack(spacing: 0) {
                ForEach(rows.prefix(10).map { $0 }) { r in
                    HStack {
                        Text(r.trackingSource ?? "—")
                            .font(.caption).foregroundStyle(Color.clTextPrimary)
                            .lineLimit(1)
                        Spacer()
                        Text(SynthFormat.int(r.totalCalls))
                            .font(.caption).fontWeight(.semibold)
                            .foregroundStyle(Color.clCyan)
                    }
                    .padding(.vertical, 5)
                    if r.id != rows.prefix(10).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    fileprivate func geoSection(_ rows: [CTMGeoState]) -> some View {
        DashboardCard(title: "GEOGRAPHY", icon: "map") {
            VStack(spacing: 0) {
                ForEach(rows.prefix(10).map { $0 }) { s in
                    HStack {
                        Text(s.state ?? "??")
                            .font(.caption).fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .frame(width: 40, alignment: .leading)
                        Spacer()
                        Text("\(s.callCount ?? 0)")
                            .font(.caption).foregroundStyle(Color.clTextSecondary)
                        if let p = s.percentage {
                            Text(String(format: "%.0f%%", p))
                                .font(.caption).fontWeight(.semibold)
                                .foregroundStyle(Color.clCyan)
                                .frame(width: 44, alignment: .trailing)
                        }
                    }
                    .padding(.vertical, 5)
                    if s.id != rows.prefix(10).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    fileprivate func recentCalls(_ calls: [CTMCallRecord]) -> some View {
        DashboardCard(title: "RECENT CALLS", icon: "phone") {
            VStack(spacing: 0) {
                ForEach(calls.prefix(20).map { $0 }) { call in
                    HStack {
                        Text(call.callStatus?.capitalized ?? "—")
                            .font(.system(size: 10, weight: .medium))
                            .padding(.horizontal, 5).padding(.vertical, 1)
                            .background(CTMDashboardViewModel.statusColor(call.callStatus).opacity(0.18))
                            .foregroundStyle(CTMDashboardViewModel.statusColor(call.callStatus))
                            .clipShape(Capsule())
                        Text(shortDate(call.callDatetime))
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextTertiary)
                        Spacer()
                        Text(call.formattedDuration)
                            .font(.caption).fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                        if let score = call.likelihood, score > 0 {
                            Text(String(format: "%.0f", score))
                                .font(.system(size: 10, weight: .semibold))
                                .foregroundStyle(CTMDashboardViewModel.likelihoodColor(score))
                        }
                    }
                    .padding(.vertical, 5)
                    if call.id != calls.prefix(20).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    fileprivate func formatDuration(_ seconds: Double?) -> String {
        guard let s = seconds, s > 0 else { return "--" }
        let m = Int(s) / 60, sec = Int(s) % 60
        if m == 0 { return "\(sec)s" }
        return "\(m)m \(sec)s"
    }

    fileprivate func shortDate(_ iso: String?) -> String {
        guard let s = iso else { return "—" }
        let f1 = ISO8601DateFormatter()
        f1.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let date = f1.date(from: s) ?? ISO8601DateFormatter().date(from: s)
        guard let d = date else { return String(s.prefix(16)) }
        let out = DateFormatter()
        out.dateFormat = "MMM d, h:mma"
        return out.string(from: d)
    }
}

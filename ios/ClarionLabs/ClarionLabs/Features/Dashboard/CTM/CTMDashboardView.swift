import SwiftUI
import Charts

struct CTMDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: CTMDashboardViewModel?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                if vm.isLoading && vm.kpis == nil {
                    DashboardSkeleton()
                } else if let error = vm.errorMessage, vm.kpis == nil {
                    VStack(spacing: 12) {
                        Image(systemName: "exclamationmark.triangle")
                            .font(.system(size: 40)).foregroundStyle(Color.clWarning)
                        Text(error).foregroundStyle(Color.clTextSecondary)
                            .multilineTextAlignment(.center)
                        Button("Retry") { Task { await vm.loadData() } }
                            .buttonStyle(.borderedProminent).tint(Color.clPrimary)
                    }.padding()
                } else {
                    content(vm)
                }
            }
        }
        .task {
            if viewModel == nil { viewModel = CTMDashboardViewModel(apiClient: apiClient) }
            await viewModel?.loadData()
        }
    }

    // MARK: - Shell

    private func content(_ vm: CTMDashboardViewModel) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 16) {
                DateRangePicker(
                    selectedPreset: Binding(get: { vm.selectedPreset }, set: { vm.selectedPreset = $0; Task { await vm.dateChanged() } }),
                    customStart: Binding(get: { vm.customStart }, set: { vm.customStart = $0 }),
                    customEnd: Binding(get: { vm.customEnd }, set: { vm.customEnd = $0 })
                )
                .padding(.horizontal, 16)

                tabPicker(vm)

                Group {
                    switch vm.selectedTab {
                    case .overview: overviewTab(vm)
                    case .sourcesNumbers: sourcesTab(vm)
                    case .keywords: keywordsTab(vm)
                    case .agents: agentsTab(vm)
                    case .geo: geoTab(vm)
                    case .callLog: callLogTab(vm)
                    }
                }
                .padding(.horizontal, 16)

                Spacer().frame(height: 24)
            }
            .padding(.top, 4)
        }
        .refreshable { await vm.refresh() }
    }

    private func tabPicker(_ vm: CTMDashboardViewModel) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(CTMTab.allCases) { tab in
                    Button {
                        Haptics.selection()
                        withAnimation(.easeInOut(duration: 0.2)) { vm.selectedTab = tab }
                        Task { await vm.loadTabIfNeeded(tab) }
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: tab.icon).font(.caption2)
                            Text(tab.title)
                                .font(.caption)
                                .fontWeight(vm.selectedTab == tab ? .semibold : .regular)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(vm.selectedTab == tab ? AnyShapeStyle(Color.clPrimary) : AnyShapeStyle(Color.clSurface))
                        .foregroundStyle(vm.selectedTab == tab ? .white : Color.clTextSecondary)
                        .clipShape(Capsule())
                        .overlay(Capsule().stroke(vm.selectedTab == tab ? Color.clear : Color.clBorder, lineWidth: 1))
                    }
                }
            }
            .padding(.horizontal, 16)
        }
    }

    // MARK: - Overview Tab

    @ViewBuilder
    private func overviewTab(_ vm: CTMDashboardViewModel) -> some View {
        VStack(spacing: 16) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 12) {
                    ForEach(vm.kpiCards) { OverviewKPICard(data: $0) }
                }
            }

            if !vm.volumeTrend.isEmpty {
                volumeTrendChart(vm.volumeTrend)
            }

            if !vm.callStatus.isEmpty {
                statusPie(vm.callStatus)
            }

            if !vm.likelihood.isEmpty {
                likelihoodChart(vm.likelihood)
            }
        }
    }

    private func volumeTrendChart(_ points: [CTMVolumeTrendPoint]) -> some View {
        DashboardCard(title: "CALL VOLUME", icon: "chart.bar") {
            Chart {
                ForEach(points) { p in
                    if let date = p.parsedDate {
                        BarMark(x: .value("Date", date), y: .value("Answered", p.answered ?? 0))
                            .foregroundStyle(Color.clSuccess)
                        BarMark(x: .value("Date", date), y: .value("Missed", p.missed ?? 0))
                            .foregroundStyle(Color.clError.opacity(0.75))
                    }
                }
            }
            .chartForegroundStyleScale(["Answered": Color.clSuccess, "Missed": Color.clError.opacity(0.75)])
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

    private func statusPie(_ rows: [CTMCallStatusBreakdown]) -> some View {
        let total = max(rows.reduce(0) { $0 + ($1.count ?? 0) }, 1)
        return DashboardCard(title: "CALL STATUS", icon: "phone.circle") {
            Chart(rows) { row in
                SectorMark(
                    angle: .value("Count", row.count ?? 0),
                    innerRadius: .ratio(0.6),
                    angularInset: 1.5
                )
                .foregroundStyle(CTMDashboardViewModel.statusColor(row.status))
                .annotation(position: .overlay) {
                    let pct = Double(row.count ?? 0) / Double(total) * 100
                    if pct >= 8 {
                        Text("\(Int(pct))%")
                            .font(.system(size: 10, weight: .bold))
                            .foregroundStyle(.white)
                    }
                }
            }
            .frame(height: 180)

            VStack(spacing: 6) {
                ForEach(rows) { row in
                    HStack {
                        Circle().fill(CTMDashboardViewModel.statusColor(row.status))
                            .frame(width: 10, height: 10)
                        Text((row.status ?? "Unknown").capitalized)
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

    private func likelihoodChart(_ buckets: [CTMLikelihoodBucket]) -> some View {
        DashboardCard(title: "LIKELIHOOD DISTRIBUTION", icon: "chart.bar.xaxis") {
            Chart(buckets) { b in
                BarMark(
                    x: .value("Range", b.range ?? "?"),
                    y: .value("Count", b.count ?? 0)
                )
                .foregroundStyle(Color.clCyan)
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
            .frame(height: 160)
        }
    }

    // MARK: - Sources & Numbers Tab

    @ViewBuilder
    private func sourcesTab(_ vm: CTMDashboardViewModel) -> some View {
        VStack(spacing: 16) {
            if !vm.trackingSources.isEmpty {
                sourcesList(vm.trackingSources)
            }
            if !vm.trackingNumbers.isEmpty {
                numbersList(vm.trackingNumbers)
            }
            if let utm = vm.attribution?.utm, !utm.isEmpty {
                utmList(utm)
            }
        }
    }

    private func sourcesList(_ rows: [CTMTrackingSource]) -> some View {
        let maxCalls = max(rows.map { $0.totalCalls ?? 0 }.max() ?? 1, 1)
        return DashboardCard(title: "TRACKING SOURCES", icon: "antenna.radiowaves.left.and.right") {
            VStack(spacing: 0) {
                ForEach(rows) { r in
                    VStack(spacing: 6) {
                        HStack(alignment: .top) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(r.trackingSource ?? "—")
                                    .font(.caption).foregroundStyle(Color.clTextPrimary)
                                    .lineLimit(1)
                                Text("\(SynthFormat.int(r.uniqueCallers)) unique • avg \(formatDur(r.avgDuration))")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                            Spacer()
                            Text(SynthFormat.int(r.totalCalls))
                                .font(.caption).fontWeight(.semibold)
                                .foregroundStyle(Color.clCyan)
                        }
                        progressBar(Double(r.totalCalls ?? 0) / Double(maxCalls))
                    }
                    .padding(.vertical, 6)
                    if r.id != rows.last?.id { Divider().background(Color.clBorder.opacity(0.3)) }
                }
            }
        }
    }

    private func numbersList(_ rows: [CTMTrackingNumber]) -> some View {
        DashboardCard(title: "TRACKING NUMBERS", icon: "number") {
            VStack(spacing: 0) {
                ForEach(rows) { r in
                    HStack(alignment: .top) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(r.trackingNumber ?? "—")
                                .font(.caption).foregroundStyle(Color.clTextPrimary)
                            Text(r.trackingSource ?? "")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(SynthFormat.int(r.totalCalls))
                                .font(.caption).fontWeight(.semibold)
                                .foregroundStyle(Color.clCyan)
                            Text("avg \(formatDur(r.avgDuration))")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    .padding(.vertical, 6)
                    if r.id != rows.last?.id { Divider().background(Color.clBorder.opacity(0.3)) }
                }
            }
        }
    }

    private func utmList(_ rows: [CTMAttributionRow]) -> some View {
        DashboardCard(title: "UTM ATTRIBUTION", icon: "link") {
            VStack(spacing: 0) {
                ForEach(rows) { r in
                    HStack(alignment: .top) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(r.source ?? "—")
                                .font(.caption).fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("\(r.medium ?? "—") • \(r.campaign ?? "—")")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                                .lineLimit(1)
                        }
                        Spacer()
                        Text(SynthFormat.int(r.callCount))
                            .font(.caption).fontWeight(.semibold)
                            .foregroundStyle(Color.clCyan)
                    }
                    .padding(.vertical, 6)
                    if r.id != rows.last?.id { Divider().background(Color.clBorder.opacity(0.3)) }
                }
            }
        }
    }

    // MARK: - Keywords Tab

    @ViewBuilder
    private func keywordsTab(_ vm: CTMDashboardViewModel) -> some View {
        VStack(spacing: 16) {
            if !vm.keywords.isEmpty {
                let maxCalls = max(vm.keywords.map { $0.callCount ?? 0 }.max() ?? 1, 1)
                DashboardCard(title: "TOP KEYWORDS", icon: "text.magnifyingglass") {
                    VStack(spacing: 0) {
                        ForEach(vm.keywords) { kw in
                            VStack(spacing: 6) {
                                HStack {
                                    Text(kw.keyword ?? "—")
                                        .font(.caption)
                                        .foregroundStyle(Color.clTextPrimary)
                                        .lineLimit(1)
                                    Spacer()
                                    Text("avg \(formatDur(kw.avgDuration))")
                                        .font(.system(size: 10))
                                        .foregroundStyle(Color.clTextTertiary)
                                    Text(SynthFormat.int(kw.callCount))
                                        .font(.caption).fontWeight(.semibold)
                                        .foregroundStyle(Color.clCyan)
                                        .frame(minWidth: 36, alignment: .trailing)
                                }
                                progressBar(Double(kw.callCount ?? 0) / Double(maxCalls))
                            }
                            .padding(.vertical, 6)
                            if kw.id != vm.keywords.last?.id {
                                Divider().background(Color.clBorder.opacity(0.3))
                            }
                        }
                    }
                }

                let top10 = Array(vm.keywords.prefix(10))
                DashboardCard(title: "TOP 10 VISUAL", icon: "chart.bar") {
                    Chart(top10) { kw in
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
                            AxisValueLabel()
                                .font(.system(size: 9))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    .frame(height: CGFloat(top10.count) * 28 + 40)
                }
            }
        }
    }

    // MARK: - Agents Tab

    @ViewBuilder
    private func agentsTab(_ vm: CTMDashboardViewModel) -> some View {
        VStack(spacing: 16) {
            if !vm.agents.isEmpty {
                DashboardCard(title: "AGENT PERFORMANCE", icon: "person.2") {
                    VStack(spacing: 0) {
                        ForEach(Array(vm.agents.enumerated()), id: \.element.id) { idx, agent in
                            NavigationLink {
                                CTMAgentProfileView(agentName: agent.agentName ?? "")
                                    .environment(apiClient)
                                    .environment(vm)
                            } label: {
                                agentRow(agent, isTop: idx == 0)
                            }
                            .buttonStyle(.plain)
                            if agent.id != vm.agents.last?.id {
                                Divider().background(Color.clBorder.opacity(0.3))
                            }
                        }
                    }
                }

                DashboardCard(title: "CALLS BY AGENT", icon: "chart.bar") {
                    Chart(vm.agents) { a in
                        BarMark(
                            x: .value("Calls", a.totalCalls ?? 0),
                            y: .value("Agent", a.agentName ?? "—")
                        )
                        .foregroundStyle(Color.clPrimary)
                    }
                    .chartXAxis {
                        AxisMarks { _ in
                            AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                            AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    .chartYAxis {
                        AxisMarks(position: .leading) { _ in
                            AxisValueLabel()
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    .frame(height: max(CGFloat(vm.agents.count) * 32 + 40, 160))
                }
            }
        }
    }

    private func agentRow(_ agent: CTMAgentPerformance, isTop: Bool) -> some View {
        HStack(spacing: 10) {
            ZStack {
                Circle().fill(
                    LinearGradient(colors: [Color.clPrimary, Color.clCyan], startPoint: .topLeading, endPoint: .bottomTrailing)
                ).frame(width: 32, height: 32)
                Text(String((agent.agentName ?? "?").prefix(1)).uppercased())
                    .font(.caption).fontWeight(.bold)
                    .foregroundStyle(.white)
            }
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 4) {
                    Text(agent.agentName ?? "Unknown")
                        .font(.subheadline).fontWeight(.medium)
                        .foregroundStyle(Color.clTextPrimary)
                        .lineLimit(1)
                    if isTop {
                        Image(systemName: "star.fill")
                            .font(.system(size: 9))
                            .foregroundStyle(.yellow)
                    }
                }
                Text("\(agent.totalCalls ?? 0) calls • avg talk \(formatDur(agent.avgTalkTime))")
                    .font(.system(size: 10))
                    .foregroundStyle(Color.clTextTertiary)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(String(format: "%.0f", agent.avgLikelihood ?? 0))
                    .font(.caption).fontWeight(.semibold)
                    .foregroundStyle(CTMDashboardViewModel.likelihoodColor(agent.avgLikelihood))
                Text("likelihood")
                    .font(.system(size: 9))
                    .foregroundStyle(Color.clTextTertiary)
            }
            Image(systemName: "chevron.right")
                .font(.system(size: 11))
                .foregroundStyle(Color.clTextTertiary)
        }
        .padding(.vertical, 8)
        .contentShape(Rectangle())
    }

    // MARK: - Geo Tab

    @ViewBuilder
    private func geoTab(_ vm: CTMDashboardViewModel) -> some View {
        if !vm.geo.isEmpty {
            let top = Array(vm.geo.prefix(15))
            let maxCalls = max(top.map { $0.callCount ?? 0 }.max() ?? 1, 1)
            DashboardCard(title: "GEOGRAPHIC DISTRIBUTION", icon: "map") {
                VStack(spacing: 0) {
                    ForEach(top) { s in
                        VStack(spacing: 6) {
                            HStack {
                                Text(s.state ?? "??")
                                    .font(.subheadline).fontWeight(.medium)
                                    .foregroundStyle(Color.clTextPrimary)
                                    .frame(width: 44, alignment: .leading)
                                Spacer()
                                Text("\(s.callCount ?? 0)")
                                    .font(.caption).foregroundStyle(Color.clTextSecondary)
                                if let pct = s.percentage {
                                    Text(String(format: "%.0f%%", pct))
                                        .font(.caption).fontWeight(.semibold)
                                        .foregroundStyle(Color.clCyan)
                                        .frame(width: 44, alignment: .trailing)
                                }
                            }
                            progressBar(Double(s.callCount ?? 0) / Double(maxCalls))
                        }
                        .padding(.vertical, 6)
                        if s.id != top.last?.id { Divider().background(Color.clBorder.opacity(0.3)) }
                    }
                }
            }
        }
    }

    // MARK: - Call Log Tab

    @ViewBuilder
    private func callLogTab(_ vm: CTMDashboardViewModel) -> some View {
        VStack(spacing: 12) {
            HStack(spacing: 10) {
                Menu {
                    ForEach(callStatusOptions, id: \.self) { opt in
                        Button(opt.label) {
                            Task { await vm.setCallStatusFilter(opt.value) }
                        }
                    }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "line.3.horizontal.decrease.circle")
                        Text(filterLabel(vm.callStatusFilter))
                        Image(systemName: "chevron.down").font(.system(size: 10))
                    }
                    .font(.caption)
                    .foregroundStyle(Color.clTextPrimary)
                    .padding(.horizontal, 12).padding(.vertical, 8)
                    .background(Color.clSurface)
                    .clipShape(Capsule())
                    .overlay(Capsule().stroke(Color.clBorder, lineWidth: 1))
                }
                Spacer()
                Text("\(vm.calls.count) of \(vm.callsTotal)")
                    .font(.caption)
                    .foregroundStyle(Color.clTextTertiary)
            }

            if let err = vm.callsError, vm.calls.isEmpty {
                VStack(spacing: 8) {
                    Text(err).font(.caption).foregroundStyle(Color.clTextSecondary)
                    Button("Retry") { Task { await vm.loadCalls(reset: true) } }
                        .buttonStyle(.bordered).tint(Color.clPrimary)
                }
                .padding()
            } else if vm.isLoadingCalls && vm.calls.isEmpty {
                ProgressView().tint(Color.clCyan).padding()
            } else if vm.calls.isEmpty {
                Text("No calls in this range.")
                    .font(.caption).foregroundStyle(Color.clTextSecondary).padding()
            } else {
                DashboardCard(title: "CALLS", icon: "phone") {
                    VStack(spacing: 0) {
                        ForEach(vm.calls) { call in
                            CTMCallRow(call: call)
                            if call.id != vm.calls.last?.id {
                                Divider().background(Color.clBorder.opacity(0.3))
                            }
                        }
                    }
                }

                if vm.callsHasMore {
                    Button {
                        Haptics.selection()
                        Task { await vm.loadMoreCalls() }
                    } label: {
                        HStack {
                            if vm.isLoadingCalls { ProgressView().tint(.white) }
                            else { Text("Load more") }
                        }
                        .font(.caption).fontWeight(.semibold)
                        .foregroundStyle(.white)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                        .background(Color.clPrimary)
                        .clipShape(Capsule())
                    }
                    .disabled(vm.isLoadingCalls)
                }
            }
        }
    }

    private struct StatusOption: Hashable {
        let label: String
        let value: String?
    }

    private var callStatusOptions: [StatusOption] {
        [
            .init(label: "All statuses", value: nil),
            .init(label: "Answered", value: "answered"),
            .init(label: "No Answer", value: "no answer"),
            .init(label: "Hangup", value: "hangup"),
            .init(label: "Busy", value: "busy"),
            .init(label: "Canceled", value: "canceled"),
        ]
    }

    private func filterLabel(_ value: String?) -> String {
        guard let v = value else { return "All statuses" }
        return v.capitalized
    }

    // MARK: - Shared helpers

    private func progressBar(_ fraction: Double) -> some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: 3).fill(Color.clNavy700).frame(height: 6)
                RoundedRectangle(cornerRadius: 3).fill(Color.clCyan)
                    .frame(width: max(geo.size.width * max(min(fraction, 1), 0), 2), height: 6)
            }
        }
        .frame(height: 6)
    }

    private func formatDur(_ seconds: Double?) -> String {
        guard let s = seconds, s > 0 else { return "--" }
        let m = Int(s) / 60
        let sec = Int(s) % 60
        if m == 0 { return "\(sec)s" }
        return "\(m)m \(sec)s"
    }
}

// MARK: - Call row

private struct CTMCallRow: View {
    let call: CTMCallRecord
    @Environment(\.openURL) private var openURL

    var body: some View {
        HStack(alignment: .top, spacing: 8) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(formattedDate)
                        .font(.caption).fontWeight(.medium)
                        .foregroundStyle(Color.clTextPrimary)
                    statusBadge
                    if call.isFirstCall == true {
                        Text("1st")
                            .font(.system(size: 9, weight: .bold))
                            .padding(.horizontal, 5).padding(.vertical, 1)
                            .background(Color.clCyan.opacity(0.18))
                            .foregroundStyle(Color.clCyan)
                            .clipShape(Capsule())
                    }
                }
                HStack(spacing: 8) {
                    if let agent = call.agentName, !agent.isEmpty {
                        Label(agent, systemImage: "person")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextSecondary)
                    }
                    if let state = call.state {
                        Text("• \(state)")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
                if let kw = call.keyword, !kw.isEmpty {
                    Text(kw)
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clTextTertiary)
                        .lineLimit(1)
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 3) {
                Text(call.formattedDuration)
                    .font(.caption).fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)
                if let score = call.likelihood, score > 0 {
                    Text(String(format: "%.0f", score))
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundStyle(CTMDashboardViewModel.likelihoodColor(score))
                }
                if let urlStr = call.recordingUrl, let url = URL(string: urlStr) {
                    Button {
                        openURL(url)
                    } label: {
                        Image(systemName: "play.circle.fill")
                            .font(.system(size: 18))
                            .foregroundStyle(Color.clCyan)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(.vertical, 8)
    }

    private var formattedDate: String {
        guard let s = call.callDatetime else { return "—" }
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let date = iso.date(from: s) ?? ISO8601DateFormatter().date(from: s)
        guard let d = date else { return String(s.prefix(16)) }
        let f = DateFormatter()
        f.dateFormat = "MMM d, h:mma"
        return f.string(from: d)
    }

    private var statusBadge: some View {
        let color = CTMDashboardViewModel.statusColor(call.callStatus)
        return Text((call.callStatus ?? "—").capitalized)
            .font(.system(size: 9, weight: .medium))
            .padding(.horizontal, 6).padding(.vertical, 2)
            .background(color.opacity(0.18))
            .foregroundStyle(color)
            .clipShape(Capsule())
    }
}

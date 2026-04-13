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
                        Text(error).foregroundStyle(Color.clTextSecondary)
                        Button("Retry") { Task { await vm.loadData() } }
                            .buttonStyle(.borderedProminent).tint(Color.clPrimary)
                    }
                } else {
                    ctmContent(vm)
                }
            }
        }
        .task {
            if viewModel == nil { viewModel = CTMDashboardViewModel(apiClient: apiClient) }
            await viewModel?.loadData()
        }
    }

    private func ctmContent(_ vm: CTMDashboardViewModel) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 20) {
                // Date picker
                DateRangePicker(
                    selectedPreset: Binding(get: { vm.selectedPreset }, set: { vm.selectedPreset = $0; Task { await vm.loadData() } }),
                    customStart: Binding(get: { vm.customStart }, set: { vm.customStart = $0 }),
                    customEnd: Binding(get: { vm.customEnd }, set: { vm.customEnd = $0 })
                )

                // KPI Cards
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
                    ForEach(vm.kpiCards) { card in DashboardKPICard(data: card) }
                }

                // Tab selector
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(CTMTab.allCases, id: \.self) { tab in
                            Button {
                                Haptics.selection()
                                vm.selectedTab = tab
                            } label: {
                                Text(tab.rawValue)
                                    .font(.caption)
                                    .fontWeight(vm.selectedTab == tab ? .semibold : .regular)
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 7)
                                    .background(vm.selectedTab == tab ? Color.clPrimary : Color.clSurface)
                                    .foregroundStyle(vm.selectedTab == tab ? .white : Color.clTextSecondary)
                                    .clipShape(Capsule())
                                    .overlay(Capsule().stroke(vm.selectedTab == tab ? Color.clear : Color.clBorder, lineWidth: 1))
                            }
                        }
                    }
                }

                // Tab content
                switch vm.selectedTab {
                case .overview:
                    overviewTab(vm)
                case .agents:
                    agentsTab(vm)
                case .keywords:
                    keywordsTab(vm)
                case .geo:
                    geoTab(vm)
                }

                Spacer().frame(height: 20)
            }
            .padding(.horizontal, 16)
        }
        .refreshable { await vm.loadData() }
    }

    // MARK: - Overview Tab

    private func overviewTab(_ vm: CTMDashboardViewModel) -> some View {
        VStack(spacing: 16) {
            // Volume trend chart
            if !vm.volumeTrend.isEmpty {
                DashboardCard(title: "Call Volume", icon: "chart.bar") {
                    Chart(vm.volumeTrend) { point in
                        if let date = point.parsedDate {
                            BarMark(x: .value("Date", date), y: .value("Answered", point.answered ?? 0))
                                .foregroundStyle(Color.clCyan)
                            BarMark(x: .value("Date", date), y: .value("Missed", point.missed ?? 0))
                                .foregroundStyle(Color.clError.opacity(0.6))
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
                    .chartForegroundStyleScale(["Answered": Color.clCyan, "Missed": Color.clError.opacity(0.6)])
                    .frame(height: 200)
                }
            }

            // Call status breakdown
            if !vm.callStatus.isEmpty {
                DashboardCard(title: "Call Status", icon: "phone.circle") {
                    ForEach(vm.callStatus) { status in
                        HStack {
                            Text(status.status ?? "Unknown")
                                .font(.subheadline)
                                .foregroundStyle(Color.clTextPrimary)
                            Spacer()
                            Text("\(status.count ?? 0)")
                                .font(.subheadline)
                                .fontWeight(.bold)
                                .foregroundStyle(Color.clCyan)
                        }
                        .padding(.vertical, 4)
                    }
                }
            }
        }
    }

    // MARK: - Agents Tab

    private func agentsTab(_ vm: CTMDashboardViewModel) -> some View {
        DashboardCard(title: "Agent Performance", icon: "person.2") {
            VStack(spacing: 0) {
                ForEach(vm.agents) { agent in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(agent.agentName ?? "Unknown")
                                .font(.subheadline)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("\(agent.totalCalls ?? 0) calls")
                                .font(.caption)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            let dur = agent.avgDuration ?? 0
                            Text("\(Int(dur) / 60):\(String(format: "%02d", Int(dur) % 60))")
                                .font(.subheadline)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clCyan)
                            Text("avg duration")
                                .font(.system(size: 9))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    .padding(.vertical, 8)
                    if agent.id != vm.agents.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    // MARK: - Keywords Tab

    private func keywordsTab(_ vm: CTMDashboardViewModel) -> some View {
        DashboardCard(title: "Top Keywords", icon: "text.magnifyingglass") {
            VStack(spacing: 0) {
                ForEach(vm.keywords) { kw in
                    HStack {
                        Text(kw.keyword ?? "Unknown")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextPrimary)
                            .lineLimit(1)
                        Spacer()
                        Text("\(kw.callCount ?? 0)")
                            .font(.subheadline)
                            .fontWeight(.bold)
                            .foregroundStyle(Color.clCyan)
                    }
                    .padding(.vertical, 6)
                    if kw.id != vm.keywords.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    // MARK: - Geo Tab

    private func geoTab(_ vm: CTMDashboardViewModel) -> some View {
        DashboardCard(title: "Call Geography", icon: "map") {
            VStack(spacing: 0) {
                ForEach(vm.geo.prefix(15)) { state in
                    HStack {
                        Text(state.state ?? "??")
                            .font(.subheadline)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                        Spacer()
                        Text("\(state.callCount ?? 0) calls")
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                        if let pct = state.percentage {
                            Text(String(format: "%.0f%%", pct))
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clCyan)
                                .frame(width: 40, alignment: .trailing)
                        }
                    }
                    .padding(.vertical, 6)
                    if state.id != vm.geo.prefix(15).last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }
}

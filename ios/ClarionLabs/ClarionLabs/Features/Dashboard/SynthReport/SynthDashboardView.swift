import SwiftUI
import Charts

struct SynthDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: SynthDashboardViewModel?
    @State private var exportURL: URL?
    @State private var isExporting = false
    @State private var showSavedViewsReportType: IdentifiedString?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                if vm.isLoading && vm.overview == nil {
                    DashboardSkeleton()
                } else if let error = vm.errorMessage, vm.overview == nil {
                    VStack(spacing: 12) {
                        Image(systemName: "exclamationmark.triangle").font(.system(size: 40)).foregroundStyle(Color.clWarning)
                        Text(error).font(.subheadline).foregroundStyle(Color.clTextSecondary).multilineTextAlignment(.center)
                        Button("Retry") { Task { await vm.loadData() } }
                            .buttonStyle(.borderedProminent).tint(Color.clPrimary)
                    }.padding()
                } else {
                    dashboardContent(vm)
                }
            }
        }
        .toolbar {
            if let vm = viewModel {
                ToolbarItem(placement: .topBarTrailing) {
                    HStack(spacing: 14) {
                        if let rt = vm.savedViewReportType(for: vm.selectedTab) {
                            Button {
                                showSavedViewsReportType = IdentifiedString(value: rt)
                            } label: {
                                Image(systemName: "bookmark")
                                    .foregroundStyle(Color.clCyan)
                            }
                        }
                        Button {
                            Task { await exportCurrentTab(vm) }
                        } label: {
                            if isExporting {
                                ProgressView().tint(Color.clCyan)
                            } else {
                                Image(systemName: "square.and.arrow.up")
                                    .foregroundStyle(Color.clCyan)
                            }
                        }
                        .disabled(isExporting)
                    }
                }
            }
        }
        .sheet(item: $exportURL) { url in
            SynthShareSheet(items: [url])
                .ignoresSafeArea()
        }
        .sheet(item: $showSavedViewsReportType) { wrapper in
            if let vm = viewModel {
                SynthSavedViewsSheet(vm: vm, reportType: wrapper.value)
            }
        }
        .task {
            if viewModel == nil { viewModel = SynthDashboardViewModel(apiClient: apiClient) }
            await viewModel?.loadData()
        }
    }

    // MARK: - PDF Export

    @MainActor
    private func exportCurrentTab(_ vm: SynthDashboardViewModel) async {
        isExporting = true
        defer { isExporting = false }

        // Off-screen content to rasterize. We strip horizontal padding because
        // the exporter supplies its own margin.
        let exportContent = VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("SynthReport")
                    .font(.title2).fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
                Text(vm.selectedTab.title)
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
            }
            .padding(.bottom, 8)

            Group {
                switch vm.selectedTab {
                case .overview:
                    overviewContent(vm)
                case .google:
                    SynthGoogleTabView(vm: vm)
                case .meta:
                    SynthMetaTabView(vm: vm)
                case .sfLeads:
                    SynthSFLeadsTabView(vm: vm)
                case .sfOpps:
                    SynthSFOppsTabView(vm: vm)
                }
            }
        }
        .environment(apiClient)

        let filename = "synth-report-\(vm.selectedTab.rawValue)"
        if let url = SynthPDFExporter.export(view: exportContent, filename: filename) {
            exportURL = url
        }
    }

    // MARK: - Dashboard Content

    private func dashboardContent(_ vm: SynthDashboardViewModel) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 16) {
                // Date range picker — applies to all tabs.
                DateRangePicker(
                    selectedPreset: Binding(
                        get: { vm.selectedPreset },
                        set: { vm.selectedPreset = $0; Task { await vm.dateChanged() } }
                    ),
                    customStart: Binding(get: { vm.customStart }, set: { vm.customStart = $0 }),
                    customEnd: Binding(get: { vm.customEnd }, set: { vm.customEnd = $0 })
                )

                // Tab picker — Overview / Google / Meta. Mirrors web SynthReport tabs.
                tabPicker(vm)

                // Tab content
                Group {
                    switch vm.selectedTab {
                    case .overview:
                        overviewContent(vm)
                    case .google:
                        SynthGoogleTabView(vm: vm)
                    case .meta:
                        SynthMetaTabView(vm: vm)
                    case .sfLeads:
                        SynthSFLeadsTabView(vm: vm)
                    case .sfOpps:
                        SynthSFOppsTabView(vm: vm)
                    }
                }
                .padding(.horizontal, 16)
            }
            .padding(.top, 4)
        }
        .refreshable { await vm.refresh() }
    }

    private func tabPicker(_ vm: SynthDashboardViewModel) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(SynthTab.allCases) { tab in
                    Button {
                        Haptics.selection()
                        withAnimation(.easeInOut(duration: 0.2)) {
                            vm.selectedTab = tab
                        }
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
                        .background(
                            vm.selectedTab == tab
                            ? AnyShapeStyle(LinearGradient.clPrimaryGradient)
                            : AnyShapeStyle(Color.clSurface)
                        )
                        .foregroundStyle(vm.selectedTab == tab ? .white : Color.clTextSecondary)
                        .clipShape(Capsule())
                        .overlay(
                            Capsule().stroke(
                                vm.selectedTab == tab ? Color.clear : Color.clBorder,
                                lineWidth: 1
                            )
                        )
                    }
                }
            }
            .padding(.horizontal, 16)
        }
    }

    @ViewBuilder
    private func overviewContent(_ vm: SynthDashboardViewModel) -> some View {
        VStack(spacing: 20) {
            SynthTakeawaysCard(vm: vm, reportType: "combined")
            kpiScrollRow(vm)
            if !vm.dailySpend.isEmpty {
                dailySpendChart(vm)
            }
            if !vm.funnel.isEmpty {
                leadFunnel(vm)
            }
            Spacer().frame(height: 20)
        }
    }

    // MARK: - KPI Scroll Row (horizontal, matching web's 7-card layout)

    private func kpiScrollRow(_ vm: SynthDashboardViewModel) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(vm.kpiCards) { card in
                    OverviewKPICard(data: card)
                }
            }
        }
    }

    // MARK: - Daily Ad Spend Chart (Google + Meta lines like web)

    private func dailySpendChart(_ vm: SynthDashboardViewModel) -> some View {
        DashboardCard(title: "DAILY AD SPEND", icon: "chart.xyaxis.line") {
            Chart {
                ForEach(vm.dailySpend) { point in
                    if let date = point.parsedDate {
                        LineMark(
                            x: .value("Date", date),
                            y: .value("Google", point.google ?? 0),
                            series: .value("Channel", "Google Ads")
                        )
                        .foregroundStyle(Color.clPrimary)
                        .interpolationMethod(.catmullRom)
                        .lineStyle(StrokeStyle(lineWidth: 2))

                        AreaMark(
                            x: .value("Date", date),
                            y: .value("Google", point.google ?? 0),
                            series: .value("Channel", "Google Ads")
                        )
                        .foregroundStyle(
                            LinearGradient(colors: [Color.clPrimary.opacity(0.2), Color.clear], startPoint: .top, endPoint: .bottom)
                        )
                        .interpolationMethod(.catmullRom)

                        LineMark(
                            x: .value("Date", date),
                            y: .value("Meta", point.meta ?? 0),
                            series: .value("Channel", "Meta Ads")
                        )
                        .foregroundStyle(Color.purple.opacity(0.8))
                        .interpolationMethod(.catmullRom)
                        .lineStyle(StrokeStyle(lineWidth: 2))
                    }
                }
            }
            .chartXAxis {
                AxisMarks(values: .automatic(desiredCount: 6)) { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .chartYAxis {
                AxisMarks(position: .leading, values: .automatic(desiredCount: 5)) { value in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4])).foregroundStyle(Color.clBorder)
                    AxisValueLabel {
                        if let v = value.as(Double.self) {
                            Text("$\(Int(v / 1000))k")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                }
            }
            .chartLegend(position: .bottom, spacing: 12) {
                HStack(spacing: 16) {
                    HStack(spacing: 4) {
                        Circle().fill(Color.clPrimary).frame(width: 8, height: 8)
                        Text("Google Ads — $\(formatCompact(vm.googleSpend))")
                            .font(.caption2).foregroundStyle(Color.clTextSecondary)
                    }
                    HStack(spacing: 4) {
                        Circle().fill(Color.purple.opacity(0.8)).frame(width: 8, height: 8)
                        Text("Meta Ads — $\(formatCompact(vm.metaSpend))")
                            .font(.caption2).foregroundStyle(Color.clTextSecondary)
                    }
                }
            }
            .frame(height: 220)
        }
    }

    // MARK: - Lead Funnel (horizontal bars matching web)

    private func leadFunnel(_ vm: SynthDashboardViewModel) -> some View {
        DashboardCard(title: "LEAD FUNNEL", icon: "arrow.down.circle") {
            VStack(spacing: 12) {
                ForEach(vm.funnel) { stage in
                    let maxCount = vm.funnel.first?.count ?? 1
                    HStack(spacing: 12) {
                        Text(stage.displayName)
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                            .frame(width: 80, alignment: .trailing)

                        GeometryReader { geo in
                            let width = maxCount > 0 ? CGFloat(stage.count ?? 0) / CGFloat(maxCount) : 0
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 4)
                                    .fill(Color.clNavy700)
                                    .frame(height: 28)

                                RoundedRectangle(cornerRadius: 4)
                                    .fill(funnelColor(stage.stage))
                                    .frame(width: max(geo.size.width * width, 40), height: 28)
                                    .overlay(
                                        Text(formatInt(stage.count))
                                            .font(.caption)
                                            .fontWeight(.bold)
                                            .foregroundStyle(.white)
                                            .padding(.horizontal, 8),
                                        alignment: .leading
                                    )
                            }
                        }
                        .frame(height: 28)

                        Text(String(format: "%.1f%%", stage.rate ?? 0))
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                            .frame(width: 45, alignment: .trailing)
                    }
                }
            }
        }
    }

    // MARK: - Helpers

    private func funnelColor(_ stage: String) -> Color {
        switch stage {
        case "new": return Color.clPrimary
        case "pending_vob": return Color.orange
        case "referred_out": return Color.red.opacity(0.7)
        case "viable_vob": return Color.purple
        case "pitched": return Color.clCyan
        case "admitted": return Color.clSuccess
        default: return Color.clNavy400
        }
    }

    private func formatCompact(_ value: Double) -> String {
        String(format: "%.2f", value)
    }

    private func formatInt(_ value: Int?) -> String {
        guard let v = value else { return "0" }
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        return formatter.string(from: NSNumber(value: v)) ?? "0"
    }
}

// MARK: - Overview KPI Card (compact, horizontal scroll)

struct OverviewKPICard: View {
    let data: KPICardData

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(data.title)
                    .font(.system(size: 10, weight: .medium))
                    .foregroundStyle(Color.clTextTertiary)
                    .lineLimit(1)

                if let icon = data.icon {
                    Image(systemName: icon)
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clCyan)
                }
            }

            Text(data.value)
                .font(.system(size: 18, weight: .bold))
                .foregroundStyle(Color.clTextPrimary)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .frame(minWidth: 130)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .overlay(
            RoundedRectangle(cornerRadius: 12)
                .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
        )
    }
}

/// Wrapper so `.sheet(item:)` can key on a plain String.
struct IdentifiedString: Identifiable, Equatable {
    let id = UUID()
    let value: String
}

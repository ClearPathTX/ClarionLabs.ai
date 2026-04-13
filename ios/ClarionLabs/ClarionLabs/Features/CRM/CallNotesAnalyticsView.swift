import SwiftUI

// MARK: - View Model

@MainActor @Observable
final class CallNotesAnalyticsViewModel {
    var analytics: CallNotesAnalyticsResponse?
    var timeseries: [CallNotesTimePeriod] = []
    var isLoading = false
    var error: String?
    var selectedDays: Int = 180
    var selectedTab: CallNotesTab = .barriers
    var timeseriesInterval: String = "week"

    private let apiClient: APIClient

    init(apiClient: APIClient) { self.apiClient = apiClient }

    func load() async {
        isLoading = true
        error = nil

        await withTaskGroup(of: Void.self) { group in
            group.addTask { await self.loadAnalytics() }
            group.addTask { await self.loadTimeseries() }
        }

        isLoading = false
    }

    private func loadAnalytics() async {
        do {
            analytics = try await apiClient.request(
                .crmCallNotesAnalytics(days: selectedDays, includeTrends: true)
            )
            error = nil
        } catch {
            DebugLog.write("loadAnalytics FAILED: \(error)", tag: "CALL_NOTES")
            self.error = error.localizedDescription
        }
    }

    private func loadTimeseries() async {
        do {
            let response: CallNotesTimeseriesResponse = try await apiClient.request(
                .crmCallNotesTimeseries(days: selectedDays, interval: timeseriesInterval)
            )
            timeseries = response.timeseries ?? []
        } catch {
            DebugLog.write("loadTimeseries FAILED: \(error)", tag: "CALL_NOTES")
        }
    }
}

enum CallNotesTab: String, CaseIterable, Sendable {
    case barriers = "Barriers"
    case patterns = "Patterns"
    case success = "Success"
    case trends = "Trends"
}

struct SuccessFactor: Sendable, Identifiable {
    let id = UUID()
    let name: String
    let multiplier: Double
    let description: String
}

private let successFactors: [SuccessFactor] = [
    .init(
        name: "Alcohol Mentioned",
        multiplier: 7.7,
        description: "Alcohol addiction often creates urgency and clear motivation for treatment"
    ),
    .init(
        name: "Cocaine Mentioned",
        multiplier: 7.6,
        description: "Cocaine crisis often creates acute, time-sensitive need for help"
    ),
    .init(
        name: "Family Involved",
        multiplier: 5.4,
        description: "Family support increases accountability and likelihood of completing treatment"
    ),
]

// MARK: - View

struct CallNotesAnalyticsView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: CallNotesAnalyticsViewModel?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                content(vm)
            } else {
                ProgressView().tint(Color.clCyan)
            }
        }
        .navigationTitle("Call Notes Analytics")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task {
            if viewModel == nil {
                let vm = CallNotesAnalyticsViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.load()
            }
        }
    }

    @ViewBuilder
    private func content(_ vm: CallNotesAnalyticsViewModel) -> some View {
        ScrollView {
            VStack(spacing: 16) {
                // Day picker
                dayPicker(vm)

                if vm.analytics == nil, let err = vm.error, !vm.isLoading {
                    EmptyStateView(
                        icon: "exclamationmark.triangle",
                        title: "Couldn't Load Analytics",
                        subtitle: err,
                        actionTitle: "Retry"
                    ) {
                        Task { await vm.load() }
                    }
                    .padding(.top, 40)
                } else {
                    // Overview KPIs
                    if let a = vm.analytics {
                        overviewCards(a)
                    }

                    // Tab selector
                    tabSelector(vm)

                    // Tab content
                    if vm.isLoading && vm.analytics == nil {
                        ForEach(0..<3, id: \.self) { _ in DashboardCardSkeleton() }
                    } else {
                        switch vm.selectedTab {
                        case .barriers:
                            barriersTab(vm)
                        case .patterns:
                            patternsTab(vm)
                        case .success:
                            successFactorsTab
                        case .trends:
                            trendsTab(vm)
                        }
                    }
                }
            }
            .padding(16)
        }
        .refreshable { await vm.load() }
    }

    // MARK: - Day Picker

    @ViewBuilder
    private func dayPicker(_ vm: CallNotesAnalyticsViewModel) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach([30, 90, 180, 365], id: \.self) { days in
                    Button {
                        vm.selectedDays = days
                        Task { await vm.load() }
                    } label: {
                        Text("\(days)d")
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundStyle(vm.selectedDays == days ? .white : Color.clTextSecondary)
                            .padding(.horizontal, 14)
                            .padding(.vertical, 6)
                            .background(vm.selectedDays == days ? Color.clCyan : Color.clSurface)
                            .clipShape(Capsule())
                    }
                }
            }
        }
    }

    // MARK: - Overview Cards

    @ViewBuilder
    private func overviewCards(_ a: CallNotesAnalyticsResponse) -> some View {
        HStack(spacing: 10) {
            overviewCard(
                title: "Total Notes",
                value: "\(a.totalNotes ?? 0)",
                color: .clCyan,
                icon: "doc.text"
            )
            overviewCard(
                title: "Admission Rate",
                value: String(format: "%.1f%%", a.overallAdmissionRate ?? 0),
                color: .clGreen,
                icon: "chart.line.uptrend.xyaxis"
            )
            overviewCard(
                title: "Top Barrier",
                value: a.barriers?.first?.pattern.capitalized ?? "—",
                color: .red,
                icon: "exclamationmark.triangle"
            )
        }
    }

    @ViewBuilder
    private func overviewCard(title: String, value: String, color: Color, icon: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.caption2)
                    .foregroundStyle(color)
                Text(title)
                    .font(.caption2)
                    .foregroundStyle(Color.clTextSecondary)
            }
            Text(value)
                .font(.subheadline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
                .lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    // MARK: - Tab Selector

    @ViewBuilder
    private func tabSelector(_ vm: CallNotesAnalyticsViewModel) -> some View {
        HStack(spacing: 0) {
            ForEach(CallNotesTab.allCases, id: \.self) { tab in
                Button {
                    vm.selectedTab = tab
                    Haptics.selection()
                } label: {
                    VStack(spacing: 4) {
                        Text(tab.rawValue)
                            .font(.subheadline)
                            .fontWeight(vm.selectedTab == tab ? .semibold : .regular)
                            .foregroundStyle(vm.selectedTab == tab ? Color.clCyan : Color.clTextSecondary)
                        Rectangle()
                            .fill(vm.selectedTab == tab ? Color.clCyan : Color.clear)
                            .frame(height: 2)
                    }
                }
                .frame(maxWidth: .infinity)
            }
        }
    }

    // MARK: - Barriers Tab

    @ViewBuilder
    private func barriersTab(_ vm: CallNotesAnalyticsViewModel) -> some View {
        let barriers = vm.analytics?.barriers ?? []
        if barriers.isEmpty {
            EmptyStateView(icon: "shield", title: "No Barriers", subtitle: "No barrier data found for this period")
        } else {
            VStack(spacing: 10) {
                ForEach(barriers) { barrier in
                    barrierCard(barrier, maxCount: barriers.first?.count ?? 1)
                }
            }
        }
    }

    @ViewBuilder
    private func barrierCard(_ barrier: CallNoteBarrier, maxCount: Int) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(barrier.pattern.capitalized)
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)

                Spacer()

                if let severity = barrier.severity {
                    Text(severity)
                        .font(.caption2)
                        .fontWeight(.bold)
                        .foregroundStyle(severityColor(severity))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(severityColor(severity).opacity(0.15))
                        .clipShape(Capsule())
                }
            }

            HStack(spacing: 16) {
                Label("\(barrier.count) calls", systemImage: "phone")
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)

                if let admitted = barrier.admitted {
                    Label("\(admitted) admitted", systemImage: "heart")
                        .font(.caption)
                        .foregroundStyle(Color.clGreen)
                }

                Spacer()

                if let rate = barrier.admissionRate {
                    Text(String(format: "%.0f%%", rate))
                        .font(.caption)
                        .fontWeight(.bold)
                        .foregroundStyle(rate > 30 ? Color.clGreen : rate > 15 ? Color.clWarning : Color.clError)
                }
            }

            // Bar
            GeometryReader { geo in
                RoundedRectangle(cornerRadius: 3)
                    .fill(Color.clBorder)
                    .frame(height: 6)
                    .overlay(alignment: .leading) {
                        RoundedRectangle(cornerRadius: 3)
                            .fill(severityColor(barrier.severity ?? "MEDIUM"))
                            .frame(width: geo.size.width * CGFloat(barrier.count) / CGFloat(max(maxCount, 1)))
                    }
            }
            .frame(height: 6)
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private func severityColor(_ severity: String) -> Color {
        switch severity.uppercased() {
        case "CRITICAL": return .red
        case "HIGH": return .orange
        case "MEDIUM": return .yellow
        default: return .gray
        }
    }

    // MARK: - Patterns Tab

    @ViewBuilder
    private func patternsTab(_ vm: CallNotesAnalyticsViewModel) -> some View {
        let patterns = vm.analytics?.patterns ?? [:]
        let sorted = patterns.sorted { $0.value > $1.value }
        let total = sorted.reduce(0) { $0 + $1.value }

        if sorted.isEmpty {
            EmptyStateView(icon: "chart.bar", title: "No Patterns", subtitle: "No patterns detected for this period")
        } else {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                ForEach(sorted, id: \.key) { pattern, count in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(pattern.replacingOccurrences(of: "_", with: " ").capitalized)
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .lineLimit(1)
                        HStack {
                            Text("\(count)")
                                .font(.title3)
                                .fontWeight(.bold)
                                .foregroundStyle(Color.clCyan)
                            Spacer()
                            if total > 0 {
                                Text(String(format: "%.0f%%", Double(count) / Double(total) * 100))
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                        }
                    }
                    .padding(10)
                    .background(Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
            }
        }
    }

    // MARK: - Success Factors Tab

    @ViewBuilder
    private var successFactorsTab: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Success Factors (2.4x Better Conversion)")
                .font(.subheadline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clGreen)

            ForEach(successFactors) { factor in
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(factor.name)
                            .font(.subheadline)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                        Spacer()
                        Text(String(format: "%.1fx better", factor.multiplier))
                            .font(.caption)
                            .fontWeight(.bold)
                            .foregroundStyle(Color.clGreen)
                    }
                    Text(factor.description)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.clGreen.opacity(0.08))
                .overlay(
                    RoundedRectangle(cornerRadius: 10)
                        .strokeBorder(Color.clGreen.opacity(0.3), lineWidth: 1)
                )
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }
        }
    }

    // MARK: - Trends Tab

    @ViewBuilder
    private func trendsTab(_ vm: CallNotesAnalyticsViewModel) -> some View {
        let trends = vm.analytics?.trends

        VStack(spacing: 12) {
            // Improving
            if let improving = trends?.improving, !improving.isEmpty {
                trendSection("Improving", items: improving, color: .clGreen, icon: "arrow.up.right")
            }

            // Worsening
            if let worsening = trends?.worsening, !worsening.isEmpty {
                trendSection("Worsening", items: worsening, color: .red, icon: "arrow.down.right")
            }

            // New barriers
            if let newItems = trends?.new, !newItems.isEmpty {
                sectionHeader("New Barriers", color: .clWarning, icon: "exclamationmark.circle")
                ForEach(newItems) { item in
                    HStack {
                        Text(item.pattern.capitalized)
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextPrimary)
                        Spacer()
                        if let rate = item.currentRate {
                            Text(String(format: "%.0f%%", rate))
                                .font(.caption)
                                .fontWeight(.bold)
                                .foregroundStyle(Color.clWarning)
                        }
                    }
                    .padding(10)
                    .background(Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
            }

            // Timeseries mini chart
            if !vm.timeseries.isEmpty {
                timeseriesSection(vm)
            }

            if trends == nil || (trends?.improving?.isEmpty != false &&
                                  trends?.worsening?.isEmpty != false &&
                                  trends?.new?.isEmpty != false) {
                EmptyStateView(icon: "chart.line.flattrend.xyaxis", title: "No Trends", subtitle: "Not enough data for trend analysis")
            }
        }
    }

    @ViewBuilder
    private func trendSection(_ title: String, items: [TrendItem], color: Color, icon: String) -> some View {
        sectionHeader(title, color: color, icon: icon)
        ForEach(items) { item in
            HStack {
                Text(item.pattern.capitalized)
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
                if let delta = item.deltaPct {
                    Text(String(format: "%+.0f%%", delta))
                        .font(.caption)
                        .fontWeight(.bold)
                        .foregroundStyle(color)
                }
            }
            .padding(10)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 8))
        }
    }

    @ViewBuilder
    private func sectionHeader(_ title: String, color: Color, icon: String) -> some View {
        HStack(spacing: 6) {
            Image(systemName: icon)
                .foregroundStyle(color)
            Text(title)
                .font(.subheadline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
            Spacer()
        }
        .padding(.top, 4)
    }

    @ViewBuilder
    private func timeseriesSection(_ vm: CallNotesAnalyticsViewModel) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Admission Rate Over Time")
                    .font(.subheadline)
                    .fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
                Picker("", selection: Binding(
                    get: { vm.timeseriesInterval },
                    set: { vm.timeseriesInterval = $0; Task { await vm.load() } }
                )) {
                    Text("Week").tag("week")
                    Text("Month").tag("month")
                }
                .pickerStyle(.segmented)
                .frame(width: 140)
            }

            // Simple bar chart
            HStack(alignment: .bottom, spacing: 4) {
                ForEach(vm.timeseries.suffix(12)) { period in
                    VStack(spacing: 2) {
                        RoundedRectangle(cornerRadius: 2)
                            .fill(
                                LinearGradient(
                                    colors: [Color.clCyan.opacity(0.7), Color.clCyan],
                                    startPoint: .bottom,
                                    endPoint: .top
                                )
                            )
                            .frame(height: max(4, CGFloat(period.admissionRate ?? 0) * 1.5))
                        Text(String(period.date.suffix(5)))
                            .font(.system(size: 7))
                            .foregroundStyle(Color.clTextTertiary)
                            .rotationEffect(.degrees(-45))
                            .frame(height: 20)
                    }
                    .frame(maxWidth: .infinity)
                }
            }
            .frame(height: 120)
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }
}

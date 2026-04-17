import SwiftUI
import Charts

enum CRMDashboardTab: String, CaseIterable {
    case callAnalytics = "Call Analytics"
    case geographic = "Geographic"

    var icon: String {
        switch self {
        case .callAnalytics: return "chart.bar"
        case .geographic: return "globe.americas"
        }
    }
}

struct CRMDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var overview: CRMAnalyticsOverview?
    @State private var taskStats: TaskStats?
    @State private var myTasks: [TaskResponse] = []
    @State private var firstCallMetrics: CTMFirstCallMetrics?
    @State private var callAnalytics: CallAnalytics?
    @State private var geoAnalytics: GeographicAnalytics?
    @State private var selectedDateRange: DateRangeOption = .last30
    @State private var activeTab: CRMDashboardTab = .callAnalytics
    @State private var isLoading = true
    @State private var loadError: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            ScrollView {
                VStack(spacing: 16) {
                    if let loadError {
                        ErrorBanner(
                            message: loadError,
                            onRetry: { Task { await loadAll() } }
                        ) {
                            self.loadError = nil
                        }
                    }

                    dateRangePicker
                    actionWidgets

                    // Call Notes Analytics link
                    NavigationLink {
                        CallNotesAnalyticsView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "waveform.and.doc")
                                .font(.title3)
                                .foregroundStyle(Color.clCyan)
                                .frame(width: 36, height: 36)
                                .background(Color.clCyan.opacity(0.12))
                                .clipShape(Circle())
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Call Notes Analytics")
                                    .font(.subheadline)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(Color.clTextPrimary)
                                Text("Barriers, patterns, trends & success factors")
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                            Spacer()
                            Image(systemName: "chevron.right")
                                .font(.caption)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        .padding(12)
                        .background(Color.clSurface)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                    }

                    overdueTasksSection
                    firstCallSection
                    pipelineSection

                    tabBar

                    switch activeTab {
                    case .callAnalytics:
                        callAnalyticsTab
                    case .geographic:
                        geographicTab
                    }
                }
                .padding(16)
            }
            .refreshable { await loadAll() }
        }
        .navigationTitle("CRM Dashboard")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await loadAll() }
    }

    // MARK: - Date Range

    private var dateRangePicker: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach([DateRangeOption.last7, .last30, .last90, .last365], id: \.self) { option in
                    Button {
                        selectedDateRange = option
                        Task { await loadAll() }
                    } label: {
                        Text(option.rawValue)
                            .font(.caption)
                            .fontWeight(selectedDateRange == option ? .semibold : .regular)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(selectedDateRange == option ? Color.clCyan.opacity(0.2) : Color.clSurface)
                            .foregroundStyle(selectedDateRange == option ? Color.clCyan : Color.clTextSecondary)
                            .clipShape(Capsule())
                    }
                }
            }
        }
    }

    // MARK: - Action Widgets (parity with web)

    private var actionWidgets: some View {
        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
            widgetCard(
                title: "My Tasks",
                value: taskStats?.dueToday.map(String.init) ?? "—",
                subtitle: "due today · \(taskStats?.totalOpen ?? 0) open",
                icon: "checklist",
                color: .clCyan
            )
            widgetCard(
                title: "Overdue",
                value: taskStats?.overdue.map(String.init) ?? "—",
                subtitle: "\(taskStats?.dueThisWeek ?? 0) due this week",
                icon: "exclamationmark.circle",
                color: (taskStats?.overdue ?? 0) > 0 ? .clError : .clGreen
            )
            widgetCard(
                title: "Pipeline",
                value: overview.map { String($0.totalLeads) } ?? "—",
                subtitle: "\(overview?.vobVerifiedCount ?? 0) VOB · \(overview?.admittedCount ?? 0) admitted",
                icon: "person.2",
                color: .clPrimary
            )
            widgetCard(
                title: "Admit Rate",
                value: overview.map { String(format: "%.1f%%", $0.admissionRate * 100) } ?? "—",
                subtitle: overview.map { String(format: "VOB rate: %.1f%%", $0.vobRate * 100) } ?? "",
                icon: "heart.fill",
                color: .clGreen
            )
        }
    }

    @ViewBuilder
    private func widgetCard(title: String, value: String, subtitle: String, icon: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Image(systemName: icon)
                    .font(.caption)
                    .foregroundStyle(color)
                Text(title)
                    .font(.caption2)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextSecondary)
                    .textCase(.uppercase)
            }
            Text(value)
                .font(.title2)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
            if !subtitle.isEmpty {
                Text(subtitle)
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
                    .lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - Overdue Tasks

    @ViewBuilder
    private var overdueTasksSection: some View {
        if !myTasks.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                Text("Overdue Tasks")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clError)

                ForEach(myTasks.prefix(5)) { task in
                    HStack(spacing: 10) {
                        Image(systemName: "exclamationmark.circle.fill")
                            .foregroundStyle(Color.clError)
                            .font(.caption)

                        VStack(alignment: .leading, spacing: 2) {
                            Text(task.taskText)
                                .font(.subheadline)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            HStack {
                                if let leadName = task.leadName {
                                    Text(leadName)
                                        .font(.caption2)
                                        .foregroundStyle(Color.clCyan)
                                }
                                if let dueDate = task.dueDate {
                                    Text("Due: \(dueDate)")
                                        .font(.caption2)
                                        .foregroundStyle(Color.clError)
                                }
                            }
                        }
                        Spacer()
                    }
                    .padding(10)
                    .background(Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
            }
        }
    }

    // MARK: - First Call Metrics (CTM)

    @ViewBuilder
    private var firstCallSection: some View {
        if let metrics = firstCallMetrics, metrics.avgResponseHours != nil {
            VStack(alignment: .leading, spacing: 10) {
                Text("CTM First-Call Response")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)

                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                    metricCard("Average", formatHours(metrics.avgResponseHours))
                    metricCard("Median", formatHours(metrics.medianResponseHours))
                    metricCard("Fastest", formatHours(metrics.minResponseHours))
                    metricCard("Slowest", formatHours(metrics.maxResponseHours))
                }

                if let comparison = metrics.comparisonWithDatabase,
                   case let .double(dbAvg)? = comparison["database_avg_hours"] {
                    HStack(spacing: 10) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Database (Last Call)").font(.caption2).foregroundStyle(Color.clTextTertiary)
                            Text(String(format: "%.1fh", dbAvg))
                                .font(.subheadline)
                                .fontWeight(.bold)
                                .foregroundStyle(Color.clTextPrimary)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text("CTM (First Call)").font(.caption2).foregroundStyle(Color.clTextTertiary)
                            Text(formatHours(metrics.avgResponseHours))
                                .font(.subheadline)
                                .fontWeight(.bold)
                                .foregroundStyle(Color.clGreen)
                        }
                        if case let .double(improvement)? = comparison["improvement_pct"] {
                            Text(String(format: "%.0f%% faster", improvement))
                                .font(.caption2)
                                .fontWeight(.bold)
                                .foregroundStyle(Color.clCyan)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Color.clCyan.opacity(0.15))
                                .clipShape(Capsule())
                        }
                    }
                    .padding(10)
                    .background(Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }

                if let matched = metrics.matchedToCtm, let total = metrics.totalLeadsAnalyzed {
                    Text("Matched \(matched) of \(total) leads" +
                         (metrics.matchPercentage.map { String(format: " (%.1f%%)", $0) } ?? ""))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
        }
    }

    @ViewBuilder
    private func metricCard(_ label: String, _ value: String) -> some View {
        VStack(spacing: 4) {
            Text(value)
                .font(.headline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
            Text(label)
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
        }
        .frame(maxWidth: .infinity)
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Pipeline

    @ViewBuilder
    private var pipelineSection: some View {
        if let overview, let byStatus = overview.leadsByStatus, !byStatus.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                Text("Pipeline Breakdown")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)

                ForEach(leadStatuses, id: \.self) { status in
                    let count = byStatus[status] ?? 0
                    let pct = overview.totalLeads > 0 ? Double(count) / Double(overview.totalLeads) : 0

                    HStack {
                        StatusBadge(status: status)
                        Spacer()
                        Text("\(count)")
                            .font(.subheadline)
                            .fontWeight(.semibold)
                            .foregroundStyle(Color.clTextPrimary)
                    }

                    GeometryReader { geo in
                        RoundedRectangle(cornerRadius: 3)
                            .fill(Color.clBorder)
                            .frame(height: 6)
                            .overlay(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(Color.clCyan)
                                    .frame(width: max(geo.size.width * pct, 2), height: 6)
                            }
                    }
                    .frame(height: 6)
                }
            }
            .padding(12)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 12))
        }
    }

    // MARK: - Tab Bar

    @ViewBuilder
    private var tabBar: some View {
        HStack(spacing: 4) {
            ForEach(CRMDashboardTab.allCases, id: \.self) { tab in
                Button {
                    Haptics.light()
                    withAnimation(.easeInOut(duration: 0.15)) { activeTab = tab }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: tab.icon).font(.caption)
                        Text(tab.rawValue).font(.caption).fontWeight(.semibold)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .frame(maxWidth: .infinity)
                    .foregroundStyle(activeTab == tab ? Color.clCyan : Color.clTextSecondary)
                    .background(activeTab == tab ? Color.clCyan.opacity(0.12) : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(4)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    // MARK: - Call Analytics Tab

    @ViewBuilder
    private var callAnalyticsTab: some View {
        if let call = callAnalytics {
            VStack(spacing: 16) {
                // Chart 1: Avg duration by campaign
                if let durations = call.durationByCampaign, !durations.isEmpty {
                    chartCard(title: "Average Call Duration by Campaign", icon: "clock") {
                        Chart(durations) { row in
                            BarMark(
                                x: .value("Campaign", row.campaignName ?? "—"),
                                y: .value("Minutes", (row.avgDurationSeconds ?? 0) / 60)
                            )
                            .foregroundStyle(Color.clCyan)
                        }
                        .chartYAxisLabel("minutes")
                        .frame(height: 220)
                    }
                }

                // Chart 2: Answer rate by hour
                if let hours = call.answerRateByHour, !hours.isEmpty {
                    chartCard(title: "Call Answer Rate by Hour", icon: "chart.line.uptrend.xyaxis") {
                        Chart(hours.sorted { ($0.hour ?? 0) < ($1.hour ?? 0) }) { row in
                            LineMark(
                                x: .value("Hour", row.hour ?? 0),
                                y: .value("Rate", (row.answerRate ?? 0) * 100)
                            )
                            .foregroundStyle(Color.clPrimary)
                            .interpolationMethod(.monotone)
                            PointMark(
                                x: .value("Hour", row.hour ?? 0),
                                y: .value("Rate", (row.answerRate ?? 0) * 100)
                            )
                            .foregroundStyle(Color.clPrimary)
                        }
                        .chartYAxisLabel("%")
                        .frame(height: 220)
                    }
                }

                // Chart 3: Duration vs admission rate
                if let correlation = call.durationAdmissionCorrelation, !correlation.isEmpty {
                    chartCard(title: "Call Duration vs Admission Rate", icon: "checkmark.circle") {
                        Chart(correlation) { row in
                            BarMark(
                                x: .value("Duration", row.durationBucket ?? "—"),
                                y: .value("Rate", (row.admissionRate ?? 0) * 100)
                            )
                            .foregroundStyle(Color.clGreen)
                        }
                        .chartYAxisLabel("%")
                        .frame(height: 220)
                    }
                }

                if (call.durationByCampaign?.isEmpty ?? true) &&
                   (call.answerRateByHour?.isEmpty ?? true) &&
                   (call.durationAdmissionCorrelation?.isEmpty ?? true) {
                    EmptyStateView(
                        icon: "chart.bar",
                        title: "No Call Analytics",
                        subtitle: "Try a different date range"
                    )
                }
            }
        } else if isLoading {
            ProgressView().tint(Color.clCyan).padding(.vertical, 40)
        } else {
            EmptyStateView(
                icon: "chart.bar",
                title: "No Call Analytics",
                subtitle: "Try a different date range"
            )
        }
    }

    @ViewBuilder
    private func chartCard<Content: View>(title: String, icon: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Image(systemName: icon).font(.caption).foregroundStyle(Color.clCyan)
                Text(title)
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)
            }
            content()
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    // MARK: - Geographic Tab

    @ViewBuilder
    private var geographicTab: some View {
        if let geo = geoAnalytics, (geo.states?.isEmpty == false || geo.topCities?.isEmpty == false) {
            VStack(spacing: 16) {
                // Summary cards
                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                    geoSummaryCard("States", "\(geo.totalStates ?? 0)", icon: "mappin.and.ellipse", color: .purple)
                    geoSummaryCard("Cities", "\(geo.totalCities ?? 0)", icon: "building.2", color: .clCyan)
                    geoSummaryCard(
                        "Top State",
                        geo.states?.first?.state ?? "—",
                        subtitle: "\(geo.states?.first?.totalCalls ?? 0) calls",
                        icon: "chart.line.uptrend.xyaxis",
                        color: .clGreen
                    )
                }

                // States table
                if let states = geo.states, !states.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(spacing: 6) {
                            Image(systemName: "mappin.and.ellipse").font(.caption).foregroundStyle(.purple)
                            Text("Metrics by State")
                                .font(.subheadline)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                        }
                        ForEach(states.prefix(20)) { state in
                            stateRow(state)
                        }
                    }
                    .padding(12)
                    .background(Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 12))
                }

                // Top cities list
                if let cities = geo.topCities, !cities.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(spacing: 6) {
                            Image(systemName: "building.2").font(.caption).foregroundStyle(Color.clCyan)
                            Text("Top Cities by Call Volume")
                                .font(.subheadline)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                        }
                        ForEach(cities.prefix(20)) { city in
                            cityRow(city)
                        }
                    }
                    .padding(12)
                    .background(Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 12))
                }
            }
        } else if isLoading {
            ProgressView().tint(Color.clCyan).padding(.vertical, 40)
        } else {
            EmptyStateView(
                icon: "globe.americas",
                title: "No Geographic Data",
                subtitle: "Try a different date range"
            )
        }
    }

    @ViewBuilder
    private func geoSummaryCard(_ title: String, _ value: String, subtitle: String? = nil, icon: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 4) {
                Image(systemName: icon).font(.caption2).foregroundStyle(color)
                Text(title).font(.caption2).foregroundStyle(Color.clTextSecondary)
            }
            Text(value)
                .font(.subheadline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
                .lineLimit(1)
            if let subtitle {
                Text(subtitle).font(.caption2).foregroundStyle(Color.clTextTertiary).lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    @ViewBuilder
    private func stateRow(_ state: StateAnalytics) -> some View {
        HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(state.stateName ?? state.state ?? "—")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)
                Text("\(state.totalCalls ?? 0) calls · \(state.answeredCalls ?? 0) answered")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(String(format: "%.0f%% ans", (state.answerRate ?? 0) * 100))
                    .font(.caption2)
                    .foregroundStyle(rateColor(state.answerRate ?? 0, high: 0.5, mid: 0.3))
                Text(String(format: "%.0f%% adm", (state.admissionRate ?? 0) * 100))
                    .font(.caption2)
                    .foregroundStyle(rateColor(state.admissionRate ?? 0, high: 0.3, mid: 0.15))
            }
        }
        .padding(.vertical, 4)
    }

    @ViewBuilder
    private func cityRow(_ city: CityAnalytics) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text(city.city ?? "—")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)
                Text(city.state ?? "")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }
            Spacer()
            Text("\(city.totalCalls ?? 0)")
                .font(.caption)
                .fontWeight(.bold)
                .foregroundStyle(Color.clCyan)
            Text("calls")
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)
        }
        .padding(.vertical, 4)
    }

    private func rateColor(_ value: Double, high: Double, mid: Double) -> Color {
        if value >= high { return Color.clGreen }
        if value >= mid { return Color.clWarning }
        return Color.clTextTertiary
    }

    // MARK: - Data

    private func loadAll() async {
        isLoading = true
        loadError = nil
        let dates = dateRangeDates()
        let days = dateRangeDays()

        // Primary analytics — surface errors
        do {
            overview = try await apiClient.request(.crmAnalyticsOverview(dateFrom: dates.from, dateTo: dates.to))
        } catch {
            DebugLog.write("overview FAILED: \(error)", tag: "CRM_DASHBOARD")
            loadError = "Failed to load analytics: \(error.localizedDescription)"
        }

        do {
            callAnalytics = try await apiClient.request(.crmAnalyticsCallAnalytics(dateFrom: dates.from, dateTo: dates.to))
        } catch {
            DebugLog.write("callAnalytics FAILED: \(error)", tag: "CRM_DASHBOARD")
        }

        do {
            geoAnalytics = try await apiClient.request(.crmAnalyticsGeographic(dateFrom: dates.from, dateTo: dates.to))
        } catch {
            DebugLog.write("geoAnalytics FAILED: \(error)", tag: "CRM_DASHBOARD")
        }

        // Non-critical widgets — log but don't block UI
        do {
            taskStats = try await apiClient.request(.crmTaskStats)
        } catch {
            DebugLog.write("taskStats FAILED: \(error)", tag: "CRM_DASHBOARD")
        }

        do {
            let response: TasksListResponse = try await apiClient.request(
                .crmMyTasks(status: nil, bucket: nil, overdueOnly: true, page: 1, pageSize: AppConstants.Pagination.dashboardTaskWidgetPageSize)
            )
            myTasks = response.tasks
        } catch {
            DebugLog.write("myTasks FAILED: \(error)", tag: "CRM_DASHBOARD")
        }

        do {
            firstCallMetrics = try await apiClient.request(.crmResponseMetricsCTMFirstCalls(days: days))
        } catch {
            DebugLog.write("firstCallMetrics FAILED: \(error)", tag: "CRM_DASHBOARD")
        }

        isLoading = false
    }

    private func dateRangeDates() -> (from: String?, to: String?) {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withFullDate]
        let now = Date()
        let days = dateRangeDays()
        return (formatter.string(from: Calendar.current.date(byAdding: .day, value: -days, to: now)!), formatter.string(from: now))
    }

    private func dateRangeDays() -> Int {
        switch selectedDateRange {
        case .last7: return 7
        case .last30: return 30
        case .last90: return 90
        case .last365: return 365
        case .allTime: return 365
        }
    }

    private func formatHours(_ value: Double?) -> String {
        guard let value else { return "--" }
        if value < 1 { return String(format: "%.0fm", value * 60) }
        return String(format: "%.1fh", value)
    }
}

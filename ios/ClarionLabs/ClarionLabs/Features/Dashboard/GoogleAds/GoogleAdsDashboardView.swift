import SwiftUI
import Charts

struct GoogleAdsDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: GoogleAdsDashboardViewModel?
    @State private var showFacilityPicker = false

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
                    googleAdsContent(vm)
                }
            }
        }
        .task {
            if viewModel == nil { viewModel = GoogleAdsDashboardViewModel(apiClient: apiClient) }
            await viewModel?.loadData()
            await viewModel?.ensureTakeawaysRequested()
        }
    }

    @ViewBuilder
    private func googleAdsContent(_ vm: GoogleAdsDashboardViewModel) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 20) {
                headerControls(vm)

                googleTakeawaysCard(vm)

                // KPI grid (6 cards)
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
                    ForEach(vm.kpiCards) { card in
                        GoogleSparklineKPICard(data: card)
                    }
                }

                performanceChart(vm)

                campaignsCard(vm)

                landingPagesCard(vm)

                Spacer().frame(height: 20)
            }
            .padding(.horizontal, 16)
        }
        .refreshable { await vm.loadData() }
        .sheet(isPresented: $showFacilityPicker) {
            GoogleFacilityPickerSheet(
                facilities: vm.facilities,
                selected: Binding(get: { vm.selectedFacilityNames }, set: { vm.selectedFacilityNames = $0 }),
                onApply: { await vm.loadData() }
            )
        }
    }

    // MARK: - Header

    @ViewBuilder
    private func headerControls(_ vm: GoogleAdsDashboardViewModel) -> some View {
        VStack(spacing: 10) {
            DateRangePicker(
                selectedPreset: Binding(get: { vm.selectedPreset }, set: { vm.selectedPreset = $0; Task { await vm.loadData() } }),
                customStart: Binding(get: { vm.customStart }, set: { vm.customStart = $0; if vm.selectedPreset == .custom { Task { await vm.loadData() } } }),
                customEnd: Binding(get: { vm.customEnd }, set: { vm.customEnd = $0; if vm.selectedPreset == .custom { Task { await vm.loadData() } } })
            )

            Button {
                Haptics.selection()
                showFacilityPicker = true
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "building.2")
                        .font(.caption)
                        .foregroundStyle(Color.clCyan)
                    Text(facilityLabel(vm))
                        .font(.caption)
                        .foregroundStyle(Color.clTextPrimary)
                    Spacer()
                    Image(systemName: "chevron.down")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
                .overlay(
                    RoundedRectangle(cornerRadius: 10)
                        .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
                )
            }
        }
    }

    private func facilityLabel(_ vm: GoogleAdsDashboardViewModel) -> String {
        if vm.selectedFacilityNames.isEmpty {
            return vm.facilities.isEmpty ? "All Facilities" : "All Facilities (\(vm.facilities.count))"
        }
        if vm.selectedFacilityNames.count == 1, let n = vm.selectedFacilityNames.first {
            return n
        }
        return "\(vm.selectedFacilityNames.count) facilities"
    }

    // MARK: - Takeaways

    @ViewBuilder
    private func googleTakeawaysCard(_ vm: GoogleAdsDashboardViewModel) -> some View {
        if vm.isLoadingTakeaways || vm.takeaways != nil {
            GoogleTakeawaysInline(vm: vm)
        }
    }

    // MARK: - Performance chart

    @ViewBuilder
    private func performanceChart(_ vm: GoogleAdsDashboardViewModel) -> some View {
        if !vm.timeseries.isEmpty {
            DashboardCard(title: "Performance Trend", icon: "chart.xyaxis.line") {
                Chart(vm.timeseries) { point in
                    if let date = point.parsedDate {
                        LineMark(x: .value("Date", date), y: .value("Clicks", point.clicks ?? 0))
                            .foregroundStyle(by: .value("Metric", "Clicks"))
                            .interpolationMethod(.catmullRom)

                        LineMark(x: .value("Date", date), y: .value("Conversions", Int(point.conversions ?? 0)))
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
    }

    // MARK: - Campaigns

    @ViewBuilder
    private func campaignsCard(_ vm: GoogleAdsDashboardViewModel) -> some View {
        if !vm.campaigns.isEmpty {
            DashboardCard(title: "Campaigns (\(vm.campaigns.count))", icon: "megaphone") {
                VStack(spacing: 0) {
                    sortHeader(
                        keys: CampaignSortKey.allCases,
                        selected: Binding(get: { vm.campaignSort }, set: { vm.campaignSort = $0 }),
                        descending: Binding(get: { vm.campaignSortDescending }, set: { vm.campaignSortDescending = $0 })
                    )

                    ForEach(vm.sortedCampaigns) { campaign in
                        NavigationLink {
                            GoogleCampaignDetailView(
                                campaignId: campaign.id,
                                campaignName: campaign.campaignName ?? "Unknown",
                                days: vm.selectedPreset.days + 1
                            )
                            .environment(apiClient)
                        } label: {
                            campaignRow(campaign)
                        }
                        .buttonStyle(.plain)
                        if campaign.id != vm.sortedCampaigns.last?.id {
                            Divider().background(Color.clBorder)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func campaignRow(_ campaign: AnalyticsCampaign) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(campaign.campaignName ?? "Unknown")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                    .lineLimit(1)
                Spacer()
                Text(campaign.isEnabled ? "ACTIVE" : "PAUSED")
                    .font(.system(size: 9, weight: .bold))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 3)
                    .background((campaign.isEnabled ? Color.clSuccess : Color.clTextTertiary).opacity(0.18))
                    .foregroundStyle(campaign.isEnabled ? Color.clSuccess : Color.clTextTertiary)
                    .clipShape(Capsule())
                Image(systemName: "chevron.right")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }

            HStack(spacing: 12) {
                MetricPill(label: "Impr", value: SynthFormat.int(campaign.impressions))
                MetricPill(label: "Clicks", value: SynthFormat.int(campaign.clicks))
                MetricPill(label: "Cost", value: SynthFormat.currency(campaign.cost))
                MetricPill(label: "Conv", value: String(format: "%.0f", campaign.conversions ?? 0))
                MetricPill(label: "ROAS", value: String(format: "%.2f", campaign.roas ?? 0))
            }
        }
        .padding(.vertical, 12)
        .contentShape(Rectangle())
    }

    // MARK: - Landing pages

    @ViewBuilder
    private func landingPagesCard(_ vm: GoogleAdsDashboardViewModel) -> some View {
        if !vm.landingPages.isEmpty {
            DashboardCard(title: "Landing Pages", icon: "globe") {
                VStack(spacing: 0) {
                    sortHeader(
                        keys: LandingSortKey.allCases,
                        selected: Binding(get: { vm.landingSort }, set: { vm.landingSort = $0 }),
                        descending: Binding(get: { vm.landingSortDescending }, set: { vm.landingSortDescending = $0 })
                    )

                    let rows = Array(vm.sortedLandingPages.prefix(20))
                    ForEach(rows) { lp in
                        landingRow(lp)
                        if lp.id != rows.last?.id {
                            Divider().background(Color.clBorder)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func landingRow(_ lp: AnalyticsLandingPage) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(lp.shortUrl)
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clCyan)
                    .lineLimit(1)
                Spacer()
                if let cost = lp.estCost {
                    Text(SynthFormat.currency(cost))
                        .font(.caption)
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clTextPrimary)
                }
            }

            HStack(spacing: 10) {
                MetricPill(label: "Calls", value: "\(lp.totalCalls ?? 0)")
                MetricPill(label: "Leads", value: "\(lp.totalLeads ?? 0)")
                MetricPill(label: "VOB", value: "\(lp.vobCount ?? 0)")
                MetricPill(label: "Admits", value: "\(lp.admissionsCount ?? 0)")
                if let talk = lp.avgTalkTimeSeconds, talk > 0 {
                    MetricPill(label: "Talk", value: formatTalk(talk))
                }
            }

            HStack(spacing: 10) {
                funnelBadge(label: "C→L", value: lp.callToLeadRate)
                funnelBadge(label: "L→V", value: lp.leadToVobRate)
                funnelBadge(label: "V→A", value: lp.vobToAdmissionRate, highlightAdmit: true)
                if let kw = lp.topSearchTerm, !kw.isEmpty {
                    Text(kw)
                        .font(.system(size: 10))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.clPrimary.opacity(0.15))
                        .foregroundStyle(Color.clPrimary)
                        .clipShape(Capsule())
                        .lineLimit(1)
                }
                Spacer()
            }
        }
        .padding(.vertical, 10)
    }

    private func funnelBadge(label: String, value: Double?, highlightAdmit: Bool = false) -> some View {
        let pct = (value ?? 0) * 100
        let color: Color = {
            if highlightAdmit {
                if pct >= 50 { return .clSuccess }
                if pct > 0 { return .clWarning }
                return .clTextTertiary
            }
            return .clTextSecondary
        }()
        return Text("\(label) \(String(format: "%.0f", pct))%")
            .font(.system(size: 10, weight: .medium))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.15))
            .foregroundStyle(color)
            .clipShape(Capsule())
    }

    private func formatTalk(_ seconds: Double) -> String {
        let m = Int(seconds) / 60
        let s = Int(seconds) % 60
        return String(format: "%d:%02d", m, s)
    }

    // MARK: - Sort header

    @ViewBuilder
    private func sortHeader<K: CaseIterable & Identifiable & Hashable>(
        keys: [K],
        selected: Binding<K>,
        descending: Binding<Bool>
    ) -> some View where K.AllCases: RandomAccessCollection {
        HStack(spacing: 8) {
            Menu {
                ForEach(keys, id: \.id) { k in
                    Button {
                        selected.wrappedValue = k
                    } label: {
                        HStack {
                            Text(sortLabel(k))
                            if selected.wrappedValue == k {
                                Image(systemName: "checkmark")
                            }
                        }
                    }
                }
            } label: {
                HStack(spacing: 4) {
                    Text("Sort: \(sortLabel(selected.wrappedValue))")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextSecondary)
                    Image(systemName: "chevron.down")
                        .font(.system(size: 9))
                        .foregroundStyle(Color.clTextTertiary)
                }
            }

            Spacer()

            Button {
                descending.wrappedValue.toggle()
            } label: {
                Image(systemName: descending.wrappedValue ? "arrow.down" : "arrow.up")
                    .font(.caption2)
                    .foregroundStyle(Color.clCyan)
            }
        }
        .padding(.vertical, 6)
    }

    private func sortLabel<K>(_ key: K) -> String {
        if let c = key as? CampaignSortKey { return c.label }
        if let l = key as? LandingSortKey { return l.label }
        return "\(key)"
    }
}

// MARK: - Takeaways inline

private struct GoogleTakeawaysInline: View {
    let vm: GoogleAdsDashboardViewModel
    @State private var expanded = false

    var body: some View {
        VStack(spacing: 0) {
            Button {
                withAnimation(.easeInOut(duration: 0.2)) { expanded.toggle() }
                if expanded && vm.takeaways == nil && !vm.isLoadingTakeaways {
                    Task { await vm.loadTakeaways() }
                }
            } label: {
                HStack(spacing: 10) {
                    ZStack {
                        Circle()
                            .fill(LinearGradient.clPrimaryGradient.opacity(0.2))
                            .frame(width: 32, height: 32)
                        Image(systemName: "brain")
                            .font(.system(size: 14))
                            .foregroundStyle(LinearGradient.clPrimaryGradient)
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        Text("CLARION TAKEAWAYS")
                            .font(.system(size: 10, weight: .bold))
                            .tracking(0.5)
                            .foregroundStyle(Color.clCyan)
                        if let t = vm.takeaways {
                            Text("\(t.insights?.count ?? 0) insights · \(t.recommendedActions?.count ?? 0) actions")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextSecondary)
                        } else if vm.isLoadingTakeaways {
                            Text("Loading…").font(.caption2).foregroundStyle(Color.clTextSecondary)
                        } else {
                            Text("No takeaways yet for this period")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }
                    Spacer()
                    Image(systemName: expanded ? "chevron.up" : "chevron.down")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
                .padding(14)
            }
            .buttonStyle(.plain)

            if expanded, let t = vm.takeaways {
                VStack(alignment: .leading, spacing: 12) {
                    if let insights = t.insights, !insights.isEmpty {
                        sectionTitle("Insights")
                        ForEach(insights) { i in
                            HStack(alignment: .top, spacing: 10) {
                                Circle()
                                    .fill(severityColor(i.severity))
                                    .frame(width: 8, height: 8)
                                    .padding(.top, 5)
                                VStack(alignment: .leading, spacing: 3) {
                                    if let title = i.title {
                                        Text(title).font(.caption).fontWeight(.semibold)
                                            .foregroundStyle(Color.clTextPrimary)
                                    }
                                    if let body = i.body {
                                        Text(body).font(.caption)
                                            .foregroundStyle(Color.clTextSecondary)
                                            .fixedSize(horizontal: false, vertical: true)
                                    }
                                }
                            }
                        }
                    }
                    if let actions = t.recommendedActions, !actions.isEmpty {
                        sectionTitle("Recommended Actions")
                        ForEach(actions) { a in
                            if let text = a.action {
                                HStack(alignment: .top, spacing: 8) {
                                    Image(systemName: "arrow.forward.circle.fill")
                                        .font(.caption).foregroundStyle(Color.clCyan).padding(.top, 2)
                                    Text(text).font(.caption).foregroundStyle(Color.clTextPrimary)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            }
                        }
                    }
                }
                .padding(.horizontal, 14)
                .padding(.bottom, 14)
                .transition(.opacity)
            }
        }
        .background(
            RoundedRectangle(cornerRadius: 14)
                .fill(
                    LinearGradient(
                        colors: [Color.clCyan.opacity(0.08), Color.clPrimary.opacity(0.04)],
                        startPoint: .topLeading, endPoint: .bottomTrailing
                    )
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 14)
                        .stroke(Color.clCyan.opacity(0.25), lineWidth: 1)
                )
        )
    }

    private func sectionTitle(_ s: String) -> some View {
        Text(s.uppercased())
            .font(.system(size: 10, weight: .bold))
            .tracking(0.5)
            .foregroundStyle(Color.clTextTertiary)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func severityColor(_ s: String?) -> Color {
        switch (s ?? "").lowercased() {
        case "high", "critical": return .clError
        case "medium", "warning": return .clWarning
        case "low", "info": return .clCyan
        case "positive", "success": return .clSuccess
        default: return .clTextTertiary
        }
    }
}

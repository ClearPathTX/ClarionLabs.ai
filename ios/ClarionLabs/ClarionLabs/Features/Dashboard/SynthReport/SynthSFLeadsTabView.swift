import SwiftUI
import Charts

/// Salesforce Leads tab. Mirrors web SynthReport SF Leads tab:
/// funnel with VOB/viable/admit rates, daily trend, owner performance,
/// source breakdown, stage analysis, staleness buckets, and a paginated leads list.
/// Wrapper so `.sheet(item:)` can key on a source group name.
struct SynthDrillGroup: Identifiable, Equatable {
    let id = UUID()
    let name: String
    let label: String
}

struct SynthSFLeadsTabView: View {
    let vm: SynthDashboardViewModel
    @State private var drillGroup: SynthDrillGroup?
    @State private var stageDetail: SynthSFFunnelStage?

    var body: some View {
        Group {
            if vm.isLoadingSFLeads && vm.sfLeads == nil {
                DashboardSkeleton()
            } else if let error = vm.sfLeadsError, vm.sfLeads == nil {
                errorState(error)
            } else if vm.sfLeads == nil {
                EmptyView()
            } else {
                content
            }
        }
    }

    private var content: some View {
        VStack(spacing: 20) {
            SynthTakeawaysCard(vm: vm, reportType: "sf_leads")
            activeFilterChips
            kpiRow
            if let trend = vm.sfLeads?.trend?.daily, !trend.isEmpty {
                dailyTrendChart(trend)
            }
            if let funnel = vm.sfLeads?.summary?.funnel, !funnel.isEmpty {
                funnelSection(funnel)
            }
            if let staleness = vm.sfLeads?.staleness {
                stalenessSection(staleness)
            }
            if let owners = vm.sfLeads?.ownerPerformance, !owners.isEmpty {
                ownerPerformance(owners)
            }
            if let groups = vm.sfLeads?.sourceBreakdown, !groups.isEmpty {
                sourceBreakdown(groups)
            }
            if let leads = vm.sfLeads?.leads?.leads, !leads.isEmpty {
                leadsList(leads, total: vm.sfLeads?.leads?.total)
            }
            Spacer().frame(height: 20)
        }
        .sheet(item: $stageDetail) { stage in
            SynthStageDetailSheet(stage: stage) {
                Task {
                    await vm.setSFLeadsFilter(
                        owner: vm.sfLeadsOwnerFilter,
                        stage: stage.stage,
                        sourceGroup: vm.sfLeadsSourceGroupFilter
                    )
                }
            }
        }
        .sheet(item: $drillGroup) { group in
            SynthSourceGroupDetailSheet(
                groupName: group.name,
                groupLabel: group.label,
                dateRange: vm.dateRange,
                reportType: "sf_leads",
                onFilterBySourceValue: { _ in
                    // Individual source_value filtering isn't a supported batch filter
                    // yet — fall back to group-level filter. Future: add source_value
                    // param to the SF batch endpoints.
                    Task {
                        await vm.setSFLeadsFilter(
                            owner: vm.sfLeadsOwnerFilter,
                            stage: vm.sfLeadsStageFilter,
                            sourceGroup: group.name
                        )
                    }
                }
            )
        }
    }

    /// Active filter chips — shows when user has click-filtered on owner/stage/source.
    /// Mirrors web owner-row click → table filter pattern.
    @ViewBuilder
    private var activeFilterChips: some View {
        let hasFilter = vm.sfLeadsOwnerFilter != nil || vm.sfLeadsStageFilter != nil || vm.sfLeadsSourceGroupFilter != nil
        if hasFilter {
            HStack(spacing: 6) {
                if let owner = vm.sfLeadsOwnerFilter {
                    filterChip(label: "Owner: \(owner)") {
                        Task { await vm.setSFLeadsFilter(owner: nil, stage: vm.sfLeadsStageFilter, sourceGroup: vm.sfLeadsSourceGroupFilter) }
                    }
                }
                if let stage = vm.sfLeadsStageFilter {
                    filterChip(label: "Stage: \(stage.replacingOccurrences(of: "_", with: " ").capitalized)") {
                        Task { await vm.setSFLeadsFilter(owner: vm.sfLeadsOwnerFilter, stage: nil, sourceGroup: vm.sfLeadsSourceGroupFilter) }
                    }
                }
                if let sg = vm.sfLeadsSourceGroupFilter {
                    filterChip(label: "Source: \(sg.replacingOccurrences(of: "_", with: " ").capitalized)") {
                        Task { await vm.setSFLeadsFilter(owner: vm.sfLeadsOwnerFilter, stage: vm.sfLeadsStageFilter, sourceGroup: nil) }
                    }
                }
                Spacer()
                Button {
                    Task { await vm.clearSFLeadsFilters() }
                } label: {
                    Text("Clear all")
                        .font(.caption2)
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
    }

    @ViewBuilder
    private func filterChip(label: String, onRemove: @escaping () -> Void) -> some View {
        HStack(spacing: 4) {
            Text(label)
                .font(.caption2)
                .foregroundStyle(Color.clTextPrimary)
            Button(action: onRemove) {
                Image(systemName: "xmark.circle.fill")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextSecondary)
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(Color.clCyan.opacity(0.15))
        .overlay(Capsule().stroke(Color.clCyan.opacity(0.35), lineWidth: 1))
        .clipShape(Capsule())
    }

    // MARK: - KPIs

    private var kpiRow: some View {
        let s = vm.sfLeads?.summary
        let metrics = s?.conversionMetrics
        let conv = vm.sfLeads?.conversion
        let cards: [KPICardData] = [
            KPICardData(title: "TOTAL LEADS", value: SynthFormat.int(s?.totalLeads), icon: "person.2.fill"),
            KPICardData(title: "VOB RATE", value: SynthFormat.percent(metrics?.vobRate), icon: "checklist"),
            KPICardData(title: "VIABLE RATE", value: SynthFormat.percent(metrics?.viableRate), icon: "checkmark.seal"),
            KPICardData(title: "ADMIT RATE", value: SynthFormat.percent(metrics?.admitRate), icon: "percent"),
            KPICardData(title: "CONVERTED", value: SynthFormat.int(conv?.convertedCount), icon: "arrow.turn.up.right"),
            KPICardData(title: "CONV RATE", value: SynthFormat.percent(conv?.conversionRate), icon: "chart.line.uptrend.xyaxis"),
            KPICardData(title: "AVG DAYS", value: SynthFormat.decimal(conv?.avgDaysToConvert), icon: "clock"),
        ]
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(cards) { OverviewKPICard(data: $0) }
            }
        }
    }

    // MARK: - Daily trend

    private func dailyTrendChart(_ points: [SynthSFDailyCount]) -> some View {
        DashboardCard(title: "DAILY LEADS", icon: "chart.xyaxis.line") {
            Chart {
                ForEach(points) { p in
                    if let date = p.parsedDate {
                        LineMark(
                            x: .value("Date", date),
                            y: .value("Leads", p.count ?? 0)
                        )
                        .foregroundStyle(Color.clCyan)
                        .interpolationMethod(.catmullRom)
                        .lineStyle(StrokeStyle(lineWidth: 2))

                        AreaMark(
                            x: .value("Date", date),
                            y: .value("Leads", p.count ?? 0)
                        )
                        .foregroundStyle(
                            LinearGradient(colors: [Color.clCyan.opacity(0.25), Color.clear],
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
                AxisMarks(position: .leading, values: .automatic(desiredCount: 4)) { _ in
                    AxisGridLine(stroke: StrokeStyle(lineWidth: 0.5, dash: [4]))
                        .foregroundStyle(Color.clBorder)
                    AxisValueLabel().foregroundStyle(Color.clTextTertiary)
                }
            }
            .frame(height: 180)
        }
    }

    // MARK: - Funnel

    private func funnelSection(_ stages: [SynthSFFunnelStage]) -> some View {
        DashboardCard(title: "LEAD FUNNEL", icon: "arrow.down.circle") {
            VStack(spacing: 8) {
                let maxCount = stages.map { $0.count ?? 0 }.max() ?? 1
                ForEach(stages) { stage in
                    Button {
                        Haptics.selection()
                        stageDetail = stage
                    } label: {
                        HStack(spacing: 12) {
                            Text(stage.label ?? stage.stage.capitalized)
                                .font(.caption)
                                .foregroundStyle(Color.clTextSecondary)
                                .frame(width: 100, alignment: .trailing)
                            GeometryReader { geo in
                                let width = maxCount > 0 ? CGFloat(stage.count ?? 0) / CGFloat(maxCount) : 0
                                ZStack(alignment: .leading) {
                                    RoundedRectangle(cornerRadius: 4).fill(Color.clNavy700).frame(height: 24)
                                    RoundedRectangle(cornerRadius: 4)
                                        .fill(stageColor(stage.stage))
                                        .frame(width: max(geo.size.width * width, 30), height: 24)
                                        .overlay(
                                            Text(SynthFormat.int(stage.count))
                                                .font(.caption2)
                                                .fontWeight(.bold)
                                                .foregroundStyle(.white)
                                                .padding(.horizontal, 6),
                                            alignment: .leading
                                        )
                                }
                            }
                            .frame(height: 24)
                            Text(SynthFormat.percent(stage.rate))
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                                .frame(width: 50, alignment: .trailing)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .contextMenu {
                        Button {
                            stageDetail = stage
                        } label: {
                            Label("View status breakdown", systemImage: "list.bullet.rectangle")
                        }
                        Button {
                            Task {
                                await vm.setSFLeadsFilter(
                                    owner: vm.sfLeadsOwnerFilter,
                                    stage: stage.stage,
                                    sourceGroup: vm.sfLeadsSourceGroupFilter
                                )
                            }
                        } label: {
                            Label("Filter by this stage", systemImage: "line.3.horizontal.decrease.circle")
                        }
                    }
                }
            }
        }
    }

    // MARK: - Staleness

    private func stalenessSection(_ s: SynthSFStaleness) -> some View {
        DashboardCard(title: "ACTIVITY STALENESS", icon: "clock.badge.exclamationmark") {
            HStack(spacing: 10) {
                stalenessCell("Active", s.active, color: .clSuccess)
                stalenessCell("Aging", s.aging, color: .clWarning)
                stalenessCell("Stale", s.stale, color: .orange)
                stalenessCell("Dead", s.dead, color: .clError)
                stalenessCell("None", s.noActivity, color: .clTextTertiary)
            }
        }
    }

    private func stalenessCell(_ label: String, _ value: Int?, color: Color) -> some View {
        VStack(spacing: 2) {
            Text(SynthFormat.int(value))
                .font(.system(size: 18, weight: .bold))
                .foregroundStyle(color)
            Text(label.uppercased())
                .font(.system(size: 9, weight: .medium))
                .foregroundStyle(Color.clTextTertiary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 8)
        .background(Color.clNavy800.opacity(0.3))
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Owner performance

    private func ownerPerformance(_ owners: [SynthSFOwnerPerf]) -> some View {
        DashboardCard(title: "OWNER PERFORMANCE", icon: "person.3") {
            VStack(spacing: 0) {
                ForEach(owners.prefix(15)) { o in
                    Button {
                        Haptics.selection()
                        Task {
                            await vm.setSFLeadsFilter(
                                owner: o.ownerName,
                                stage: vm.sfLeadsStageFilter,
                                sourceGroup: vm.sfLeadsSourceGroupFilter
                            )
                        }
                    } label: {
                        HStack(alignment: .top, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(o.ownerName)
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextPrimary)
                                    .lineLimit(1)
                                HStack(spacing: 6) {
                                    Text("\(SynthFormat.int(o.total)) leads")
                                        .font(.system(size: 10))
                                        .foregroundStyle(Color.clTextSecondary)
                                    if let stale = o.staleLeads, stale > 0 {
                                        Text("• \(stale) stale")
                                            .font(.system(size: 10))
                                            .foregroundStyle(Color.clWarning)
                                    }
                                }
                            }
                            Spacer()
                            VStack(alignment: .trailing, spacing: 2) {
                                Text(SynthFormat.percent(o.admitRate))
                                    .font(.caption)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(Color.clCyan)
                                Text("\(SynthFormat.int(o.admitted)) admits")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                            Image(systemName: "chevron.right")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        .padding(.vertical, 8)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    if o.id != owners.prefix(15).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    // MARK: - Source breakdown

    private func sourceBreakdown(_ groups: [SynthSFSourceGroup]) -> some View {
        DashboardCard(title: "SOURCE BREAKDOWN", icon: "tray.2") {
            VStack(spacing: 0) {
                ForEach(groups.prefix(15)) { g in
                    Button {
                        Haptics.selection()
                        Task {
                            await vm.setSFLeadsFilter(
                                owner: vm.sfLeadsOwnerFilter,
                                stage: vm.sfLeadsStageFilter,
                                sourceGroup: g.groupName
                            )
                        }
                    } label: {
                        sourceRow(g)
                    }
                    .buttonStyle(.plain)
                    .contextMenu {
                        Button {
                            drillGroup = SynthDrillGroup(
                                name: g.groupName,
                                label: g.groupLabel ?? g.groupName
                            )
                        } label: {
                            Label("View details", systemImage: "chart.line.uptrend.xyaxis")
                        }
                        Button {
                            Task {
                                await vm.setSFLeadsFilter(
                                    owner: vm.sfLeadsOwnerFilter,
                                    stage: vm.sfLeadsStageFilter,
                                    sourceGroup: g.groupName
                                )
                            }
                        } label: {
                            Label("Filter by this source", systemImage: "line.3.horizontal.decrease.circle")
                        }
                    }
                    if g.id != groups.prefix(15).last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func sourceRow(_ g: SynthSFSourceGroup) -> some View {
        HStack(alignment: .top, spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(g.groupLabel ?? g.groupName)
                    .font(.caption)
                    .foregroundStyle(Color.clTextPrimary)
                    .lineLimit(1)
                HStack(spacing: 6) {
                    Text("\(SynthFormat.int(g.total)) total")
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clTextSecondary)
                    if let cpl = g.cpl {
                        Text("• CPL \(SynthFormat.currency(cpl))")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextSecondary)
                    }
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text("\(SynthFormat.int(g.admitted)) admitted")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
                if let spend = g.spend, spend > 0 {
                    Text(SynthFormat.currency(spend))
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            Image(systemName: "chevron.right")
                .font(.system(size: 10))
                .foregroundStyle(Color.clTextTertiary)
        }
        .padding(.vertical, 8)
        .contentShape(Rectangle())
    }

    // MARK: - Leads list

    private func leadsList(_ leads: [SynthSFLeadRow], total: Int?) -> some View {
        DashboardCard(title: "LEADS (\(SynthFormat.int(total ?? leads.count)))", icon: "list.bullet") {
            VStack(spacing: 0) {
                ForEach(leads) { lead in
                    HStack(alignment: .top, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(lead.name ?? "—")
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            HStack(spacing: 6) {
                                if let stage = lead.funnelStage ?? lead.stageStatus {
                                    stageBadge(stage)
                                }
                                Text(lead.leadSource ?? "—")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                                    .lineLimit(1)
                            }
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(lead.ownerName ?? "—")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextSecondary)
                                .lineLimit(1)
                            if let days = lead.daysSinceCreated {
                                Text("\(days)d ago")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                        }
                    }
                    .padding(.vertical, 8)
                    if lead.id != leads.last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    // MARK: - Helpers

    @ViewBuilder
    private func stageBadge(_ stage: String) -> some View {
        Text(stage.replacingOccurrences(of: "_", with: " ").capitalized)
            .font(.system(size: 9, weight: .medium))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(stageColor(stage).opacity(0.15))
            .foregroundStyle(stageColor(stage))
            .clipShape(Capsule())
    }

    private func stageColor(_ stage: String) -> Color {
        switch stage {
        case "new": return .clPrimary
        case "pending_vob": return .orange
        case "viable_vob": return .purple
        case "pitched": return .clCyan
        case "admitted": return .clSuccess
        case "referred_out": return .red.opacity(0.7)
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
            Button("Retry") { Task { await vm.loadSFLeads() } }
                .buttonStyle(.borderedProminent)
                .tint(Color.clPrimary)
        }
        .padding()
    }
}

import SwiftUI
import Charts

/// Salesforce Opportunities tab. Mirrors web SynthReport SF Opps tab:
/// pipeline value + win rate + avg deal, funnel, staleness,
/// owner performance, source breakdown, opps list with amount + close date.
struct SynthSFOppsTabView: View {
    let vm: SynthDashboardViewModel
    @State private var drillGroup: SynthDrillGroup?
    @State private var stageDetail: SynthSFFunnelStage?

    var body: some View {
        Group {
            if vm.isLoadingSFOpps && vm.sfOpps == nil {
                DashboardSkeleton()
            } else if let error = vm.sfOppsError, vm.sfOpps == nil {
                errorState(error)
            } else if vm.sfOpps == nil {
                EmptyView()
            } else {
                content
            }
        }
    }

    private var content: some View {
        VStack(spacing: 20) {
            SynthTakeawaysCard(vm: vm, reportType: "sf_opps")
            activeFilterChips
            kpiRow
            if let trend = vm.sfOpps?.trend?.daily, !trend.isEmpty {
                dailyTrendChart(trend)
            }
            if let funnel = vm.sfOpps?.summary?.funnel, !funnel.isEmpty {
                funnelSection(funnel)
            }
            if let staleness = vm.sfOpps?.staleness {
                stalenessSection(staleness)
            }
            if let owners = vm.sfOpps?.ownerPerformance, !owners.isEmpty {
                ownerPerformance(owners)
            }
            if let groups = vm.sfOpps?.sourceBreakdown, !groups.isEmpty {
                sourceBreakdown(groups)
            }
            if let opps = vm.sfOpps?.leads?.opportunities, !opps.isEmpty {
                oppsList(opps, total: vm.sfOpps?.leads?.total)
            }
            Spacer().frame(height: 20)
        }
        .sheet(item: $stageDetail) { stage in
            SynthStageDetailSheet(stage: stage) {
                Task {
                    await vm.setSFOppsFilter(
                        owner: vm.sfOppsOwnerFilter,
                        stage: stage.stage,
                        sourceGroup: vm.sfOppsSourceGroupFilter
                    )
                }
            }
        }
        .sheet(item: $drillGroup) { group in
            SynthSourceGroupDetailSheet(
                groupName: group.name,
                groupLabel: group.label,
                dateRange: vm.dateRange,
                reportType: "sf_opps",
                onFilterBySourceValue: { _ in
                    Task {
                        await vm.setSFOppsFilter(
                            owner: vm.sfOppsOwnerFilter,
                            stage: vm.sfOppsStageFilter,
                            sourceGroup: group.name
                        )
                    }
                }
            )
        }
    }

    @ViewBuilder
    private var activeFilterChips: some View {
        let hasFilter = vm.sfOppsOwnerFilter != nil || vm.sfOppsStageFilter != nil || vm.sfOppsSourceGroupFilter != nil
        if hasFilter {
            HStack(spacing: 6) {
                if let owner = vm.sfOppsOwnerFilter {
                    filterChip(label: "Owner: \(owner)") {
                        Task { await vm.setSFOppsFilter(owner: nil, stage: vm.sfOppsStageFilter, sourceGroup: vm.sfOppsSourceGroupFilter) }
                    }
                }
                if let stage = vm.sfOppsStageFilter {
                    filterChip(label: "Stage: \(stage.replacingOccurrences(of: "_", with: " ").capitalized)") {
                        Task { await vm.setSFOppsFilter(owner: vm.sfOppsOwnerFilter, stage: nil, sourceGroup: vm.sfOppsSourceGroupFilter) }
                    }
                }
                if let sg = vm.sfOppsSourceGroupFilter {
                    filterChip(label: "Source: \(sg.replacingOccurrences(of: "_", with: " ").capitalized)") {
                        Task { await vm.setSFOppsFilter(owner: vm.sfOppsOwnerFilter, stage: vm.sfOppsStageFilter, sourceGroup: nil) }
                    }
                }
                Spacer()
                Button {
                    Task { await vm.clearSFOppsFilters() }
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
        let s = vm.sfOpps?.summary
        let metrics = s?.conversionMetrics
        let cards: [KPICardData] = [
            KPICardData(title: "TOTAL OPPS", value: SynthFormat.int(s?.totalOpportunities), icon: "briefcase"),
            KPICardData(title: "PIPELINE", value: SynthFormat.currency(metrics?.pipelineValue), icon: "chart.bar.doc.horizontal"),
            KPICardData(title: "TOTAL AMOUNT", value: SynthFormat.currency(s?.totalAmount), icon: "dollarsign.circle"),
            KPICardData(title: "WIN RATE", value: SynthFormat.percent(metrics?.winRate), icon: "trophy"),
            KPICardData(title: "AVG DEAL", value: SynthFormat.currency(metrics?.avgDealSize), icon: "equal.circle"),
        ]
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(cards) { OverviewKPICard(data: $0) }
            }
        }
    }

    // MARK: - Daily trend

    private func dailyTrendChart(_ points: [SynthSFDailyCount]) -> some View {
        DashboardCard(title: "DAILY OPPS", icon: "chart.xyaxis.line") {
            Chart {
                ForEach(points) { p in
                    if let date = p.parsedDate {
                        LineMark(
                            x: .value("Date", date),
                            y: .value("Opps", p.count ?? 0)
                        )
                        .foregroundStyle(Color.clPrimary)
                        .interpolationMethod(.catmullRom)
                        .lineStyle(StrokeStyle(lineWidth: 2))

                        AreaMark(
                            x: .value("Date", date),
                            y: .value("Opps", p.count ?? 0)
                        )
                        .foregroundStyle(
                            LinearGradient(colors: [Color.clPrimary.opacity(0.25), Color.clear],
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
        DashboardCard(title: "OPPORTUNITY FUNNEL", icon: "arrow.down.circle") {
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
                                await vm.setSFOppsFilter(
                                    owner: vm.sfOppsOwnerFilter,
                                    stage: stage.stage,
                                    sourceGroup: vm.sfOppsSourceGroupFilter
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
        DashboardCard(title: "OPPORTUNITY STALENESS", icon: "clock.badge.exclamationmark") {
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
                            await vm.setSFOppsFilter(
                                owner: o.ownerName,
                                stage: vm.sfOppsStageFilter,
                                sourceGroup: vm.sfOppsSourceGroupFilter
                            )
                        }
                    } label: {
                        HStack(alignment: .top, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(o.ownerName)
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextPrimary)
                                    .lineLimit(1)
                                Text("\(SynthFormat.int(o.total)) opps")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                            Spacer()
                            VStack(alignment: .trailing, spacing: 2) {
                                Text(SynthFormat.percent(o.admitRate))
                                    .font(.caption)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(Color.clCyan)
                                Text("\(SynthFormat.int(o.admitted)) won")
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
                            await vm.setSFOppsFilter(
                                owner: vm.sfOppsOwnerFilter,
                                stage: vm.sfOppsStageFilter,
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
                                await vm.setSFOppsFilter(
                                    owner: vm.sfOppsOwnerFilter,
                                    stage: vm.sfOppsStageFilter,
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
                    Text("\(SynthFormat.int(g.total)) opps")
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clTextSecondary)
                    if let cpa = g.cpa {
                        Text("• CPA \(SynthFormat.currency(cpa))")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextSecondary)
                    }
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text("\(SynthFormat.int(g.admitted)) won")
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

    // MARK: - Opps list

    private func oppsList(_ opps: [SynthSFOppRow], total: Int?) -> some View {
        DashboardCard(title: "OPPORTUNITIES (\(SynthFormat.int(total ?? opps.count)))", icon: "list.bullet") {
            VStack(spacing: 0) {
                ForEach(opps) { opp in
                    HStack(alignment: .top, spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(opp.name ?? "—")
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            HStack(spacing: 6) {
                                if let stage = opp.funnelStage ?? opp.stageName {
                                    stageBadge(stage)
                                }
                                if opp.isWon == true {
                                    Text("WON")
                                        .font(.system(size: 9, weight: .bold))
                                        .foregroundStyle(Color.clSuccess)
                                }
                                Text(opp.ownerName ?? "—")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextSecondary)
                                    .lineLimit(1)
                            }
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(SynthFormat.currency(opp.amount))
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                            if let close = opp.closeDate {
                                Text(close)
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                        }
                    }
                    .padding(.vertical, 8)
                    if opp.id != opps.last?.id {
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
        switch stage.lowercased() {
        case "new": return .clPrimary
        case "pending_vob": return .orange
        case "viable_vob": return .purple
        case "pitched": return .clCyan
        case "admitted", "closed won", "closed_won": return .clSuccess
        case "closed lost", "closed_lost": return .clError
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
            Button("Retry") { Task { await vm.loadSFOpps() } }
                .buttonStyle(.borderedProminent)
                .tint(Color.clPrimary)
        }
        .padding()
    }
}

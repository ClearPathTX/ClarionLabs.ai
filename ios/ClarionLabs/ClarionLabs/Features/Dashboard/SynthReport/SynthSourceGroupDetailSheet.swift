import SwiftUI

/// Per-source-value drill-down sheet. Mirrors web's source-group-detail view
/// (e.g. tap "Google Ads" → see each individual lead_source within the group
/// with its own funnel, spend, CPL/CPA, and weekly rollup).
struct SynthSourceGroupDetailSheet: View {
    let groupName: String
    let groupLabel: String
    let dateRange: (start: String, end: String)
    /// "sf_leads" or "sf_opps" — drives which endpoint to call.
    let reportType: String
    let onFilterBySourceValue: (String) -> Void

    @Environment(APIClient.self) private var apiClient
    @Environment(\.dismiss) private var dismiss

    @State private var detail: SynthSourceGroupDetailResponse?
    @State private var isLoading = true
    @State private var error: String?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                if isLoading && detail == nil {
                    ProgressView().tint(Color.clCyan)
                } else if let error, detail == nil {
                    VStack(spacing: 12) {
                        Image(systemName: "exclamationmark.triangle")
                            .font(.system(size: 36))
                            .foregroundStyle(Color.clWarning)
                        Text(error)
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                            .multilineTextAlignment(.center)
                            .padding(.horizontal, 32)
                        Button("Retry") { Task { await load() } }
                            .buttonStyle(.borderedProminent)
                            .tint(Color.clPrimary)
                    }
                } else {
                    content
                }
            }
            .navigationTitle(groupLabel)
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Done") { dismiss() }
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
        .task { await load() }
    }

    // MARK: - Content

    @ViewBuilder
    private var content: some View {
        ScrollView {
            VStack(spacing: 20) {
                if let s = detail?.summary {
                    summaryCards(s)
                }
                if let sources = detail?.sourceValues, !sources.isEmpty {
                    sourceValuesList(sources)
                }
                if let weeks = detail?.periodBreakdown, !weeks.isEmpty {
                    weeklyBreakdownTable(weeks)
                }
                Spacer().frame(height: 20)
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
        }
    }

    // MARK: - Summary

    private func summaryCards(_ s: SynthSourceGroupSummary) -> some View {
        let cards: [KPICardData] = [
            KPICardData(title: "TOTAL", value: SynthFormat.int(s.total), icon: "person.2"),
            KPICardData(title: "ADMIT RATE", value: SynthFormat.percent(s.admitRate), icon: "percent"),
            KPICardData(title: "CONV RATE", value: SynthFormat.percent(s.conversionRate), icon: "arrow.turn.up.right"),
            KPICardData(title: "SPEND", value: SynthFormat.currency(s.totalSpend), icon: "dollarsign.circle.fill"),
            KPICardData(title: "CPL", value: SynthFormat.currency(s.cpl), icon: "arrow.right.circle"),
            KPICardData(title: "CPA", value: SynthFormat.currency(s.cpa), icon: "target"),
            KPICardData(title: "AVG DAYS", value: SynthFormat.decimal(s.avgVelocityDays), icon: "clock"),
        ]
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 12) {
                ForEach(cards) { OverviewKPICard(data: $0) }
            }
        }
    }

    // MARK: - Source values

    private func sourceValuesList(_ sources: [SynthSourceValueRow]) -> some View {
        DashboardCard(title: "SOURCE VALUES (\(sources.count))", icon: "list.bullet.rectangle") {
            VStack(spacing: 0) {
                ForEach(sources) { sv in
                    Button {
                        onFilterBySourceValue(sv.sourceValue)
                        dismiss()
                    } label: {
                        VStack(spacing: 6) {
                            HStack(alignment: .top, spacing: 8) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(sv.sourceValue)
                                        .font(.caption)
                                        .foregroundStyle(Color.clTextPrimary)
                                        .lineLimit(2)
                                    HStack(spacing: 6) {
                                        Text("\(SynthFormat.int(sv.total)) total")
                                            .font(.system(size: 10))
                                            .foregroundStyle(Color.clTextSecondary)
                                        if let cpl = sv.cpl {
                                            Text("• CPL \(SynthFormat.currency(cpl))")
                                                .font(.system(size: 10))
                                                .foregroundStyle(Color.clTextSecondary)
                                        }
                                        if let cpa = sv.cpa {
                                            Text("• CPA \(SynthFormat.currency(cpa))")
                                                .font(.system(size: 10))
                                                .foregroundStyle(Color.clTextSecondary)
                                        }
                                    }
                                }
                                Spacer()
                                VStack(alignment: .trailing, spacing: 2) {
                                    Text(SynthFormat.percent(sv.admitRate))
                                        .font(.caption)
                                        .fontWeight(.semibold)
                                        .foregroundStyle(Color.clCyan)
                                    if let spend = sv.spend, spend > 0 {
                                        Text(SynthFormat.currency(spend))
                                            .font(.system(size: 10))
                                            .foregroundStyle(Color.clTextSecondary)
                                    }
                                }
                                Image(systemName: "chevron.right")
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                            if let f = sv.funnel {
                                miniFunnel(f, total: sv.total ?? 0)
                            }
                        }
                        .padding(.vertical, 8)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    if sv.id != sources.last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    /// Compact horizontal bar showing stages: new → VOB → viable → pitched → admitted.
    @ViewBuilder
    private func miniFunnel(_ f: SynthSourceValueFunnel, total: Int) -> some View {
        let stages: [(String, Int?, Color)] = [
            ("NEW", f.new, .clPrimary),
            ("VOB", f.pendingVob, .orange),
            ("VIABLE", f.viableVob, .purple),
            ("PITCHED", f.pitched, .clCyan),
            ("ADMITTED", f.admitted, .clSuccess),
        ]
        HStack(spacing: 4) {
            ForEach(Array(stages.enumerated()), id: \.offset) { _, stage in
                VStack(spacing: 2) {
                    Text(stage.0)
                        .font(.system(size: 8, weight: .medium))
                        .foregroundStyle(Color.clTextTertiary)
                    Text(SynthFormat.int(stage.1))
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundStyle(stage.2)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 4)
                .background(stage.2.opacity(0.08))
                .clipShape(RoundedRectangle(cornerRadius: 4))
            }
        }
    }

    // MARK: - Weekly breakdown

    private func weeklyBreakdownTable(_ weeks: [SynthSourceGroupWeek]) -> some View {
        DashboardCard(title: "WEEKLY BREAKDOWN", icon: "calendar") {
            ScrollView(.horizontal, showsIndicators: true) {
                VStack(spacing: 0) {
                    // Header
                    HStack(spacing: 12) {
                        Text("Week").font(.system(size: 10, weight: .bold)).frame(width: 110, alignment: .leading)
                        Text("Spend").font(.system(size: 10, weight: .bold)).frame(width: 70, alignment: .trailing)
                        Text("Leads").font(.system(size: 10, weight: .bold)).frame(width: 50, alignment: .trailing)
                        Text("VOB").font(.system(size: 10, weight: .bold)).frame(width: 50, alignment: .trailing)
                        Text("Admit").font(.system(size: 10, weight: .bold)).frame(width: 50, alignment: .trailing)
                        Text("CPL").font(.system(size: 10, weight: .bold)).frame(width: 70, alignment: .trailing)
                        Text("CPA").font(.system(size: 10, weight: .bold)).frame(width: 70, alignment: .trailing)
                    }
                    .foregroundStyle(Color.clTextTertiary)
                    .padding(.vertical, 6)
                    Divider().background(Color.clBorder.opacity(0.4))
                    // Rows
                    ForEach(weeks) { w in
                        HStack(spacing: 12) {
                            Text(w.period)
                                .font(.system(size: 11))
                                .foregroundStyle(Color.clTextPrimary)
                                .frame(width: 110, alignment: .leading)
                            Text(SynthFormat.currency(w.cost)).font(.system(size: 11))
                                .foregroundStyle(Color.clTextPrimary)
                                .frame(width: 70, alignment: .trailing)
                            Text(SynthFormat.int(w.leads)).font(.system(size: 11))
                                .foregroundStyle(Color.clTextPrimary)
                                .frame(width: 50, alignment: .trailing)
                            Text(SynthFormat.int(w.vobs)).font(.system(size: 11))
                                .foregroundStyle(Color.orange)
                                .frame(width: 50, alignment: .trailing)
                            Text(SynthFormat.int(w.admitted)).font(.system(size: 11))
                                .foregroundStyle(Color.clSuccess)
                                .frame(width: 50, alignment: .trailing)
                            Text(SynthFormat.currency(w.costPerLead)).font(.system(size: 11))
                                .foregroundStyle(Color.clTextSecondary)
                                .frame(width: 70, alignment: .trailing)
                            Text(SynthFormat.currency(w.costPerAdmit)).font(.system(size: 11))
                                .foregroundStyle(Color.clCyan)
                                .frame(width: 70, alignment: .trailing)
                        }
                        .padding(.vertical, 6)
                        if w.id != weeks.last?.id {
                            Divider().background(Color.clBorder.opacity(0.2))
                        }
                    }
                }
            }
        }
    }

    // MARK: - Data

    private func load() async {
        isLoading = true
        error = nil
        let route: APIRouter = (reportType == "sf_opps")
            ? .synthSFOppsSourceGroupDetail(groupName: groupName, startDate: dateRange.start, endDate: dateRange.end)
            : .synthSFLeadsSourceGroupDetail(groupName: groupName, startDate: dateRange.start, endDate: dateRange.end)

        do {
            let resp: SynthSourceGroupDetailResponse = try await apiClient.request(route)
            detail = resp
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isLoading = false
    }
}

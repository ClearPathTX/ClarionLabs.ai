import SwiftUI

/// Presented when a user long-presses a funnel stage. Shows the status_breakdown
/// Salesforce reports inside that cumulative funnel bucket, plus count + rate,
/// and a shortcut to apply the stage as a filter.
struct SynthStageDetailSheet: View {
    let stage: SynthSFFunnelStage
    /// Callback when user confirms "filter by this stage".
    let onApplyFilter: () -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                content
            }
            .navigationTitle(stage.label ?? stage.stage.capitalized)
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Done") { dismiss() }
                        .foregroundStyle(Color.clCyan)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        onApplyFilter()
                        dismiss()
                    } label: {
                        Label("Filter", systemImage: "line.3.horizontal.decrease.circle.fill")
                            .labelStyle(.titleAndIcon)
                            .foregroundStyle(Color.clCyan)
                    }
                }
            }
        }
    }

    @ViewBuilder
    private var content: some View {
        ScrollView {
            VStack(spacing: 20) {
                headerCard

                if let rows = stage.statusBreakdown, !rows.isEmpty {
                    statusBreakdownList(rows)
                } else {
                    VStack(spacing: 12) {
                        Image(systemName: "tray")
                            .font(.largeTitle)
                            .foregroundStyle(Color.clTextTertiary)
                        Text("No status breakdown for this stage")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(40)
                }
            }
            .padding(.horizontal, 16)
            .padding(.top, 8)
        }
    }

    private var headerCard: some View {
        HStack(spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text((stage.label ?? stage.stage).uppercased())
                    .font(.system(size: 10, weight: .bold))
                    .tracking(0.5)
                    .foregroundStyle(Color.clTextTertiary)
                Text(SynthFormat.int(stage.count))
                    .font(.system(size: 36, weight: .bold))
                    .foregroundStyle(Color.clTextPrimary)
                Text("\(SynthFormat.percent(stage.rate)) of total")
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
            }
            Spacer()
            ZStack {
                Circle()
                    .fill(LinearGradient.clPrimaryGradient.opacity(0.15))
                    .frame(width: 72, height: 72)
                Image(systemName: "arrow.down.circle.fill")
                    .font(.system(size: 36))
                    .foregroundStyle(LinearGradient.clPrimaryGradient)
            }
        }
        .padding(16)
        .background(
            RoundedRectangle(cornerRadius: 14)
                .fill(Color.clSurface)
                .overlay(RoundedRectangle(cornerRadius: 14).stroke(Color.clBorder, lineWidth: 1))
        )
    }

    private func statusBreakdownList(_ rows: [SynthSFStatusBreakdownRow]) -> some View {
        let total = rows.map { $0.count }.reduce(0, +)
        return DashboardCard(title: "STATUS BREAKDOWN", icon: "list.bullet.rectangle") {
            VStack(spacing: 0) {
                ForEach(rows) { r in
                    let pct = total > 0 ? Double(r.count) * 100 / Double(total) : 0
                    VStack(spacing: 6) {
                        HStack {
                            Text(r.status)
                                .font(.caption)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Spacer()
                            Text(SynthFormat.int(r.count))
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                            Text(String(format: "%.1f%%", pct))
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                                .frame(width: 48, alignment: .trailing)
                        }
                        GeometryReader { geo in
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3).fill(Color.clNavy700)
                                    .frame(height: 6)
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(funnelColor(r.funnelStage))
                                    .frame(width: max(geo.size.width * CGFloat(pct / 100), 3), height: 6)
                            }
                        }
                        .frame(height: 6)
                    }
                    .padding(.vertical, 8)
                    if r.id != rows.last?.id {
                        Divider().background(Color.clBorder.opacity(0.3))
                    }
                }
            }
        }
    }

    private func funnelColor(_ stage: String?) -> Color {
        switch (stage ?? "") {
        case "new": return .clPrimary
        case "pending_vob": return .orange
        case "viable_vob": return .purple
        case "pitched": return .clCyan
        case "admitted": return .clSuccess
        case "referred_out": return .red.opacity(0.7)
        default: return .clTextSecondary
        }
    }
}

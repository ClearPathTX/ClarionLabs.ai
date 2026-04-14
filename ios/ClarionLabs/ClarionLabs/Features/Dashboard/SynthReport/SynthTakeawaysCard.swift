import SwiftUI

/// Clarion Takeaways card. Mirrors web SynthReport "Clarion Takeaways" per-tab section.
/// Fetches pre-generated insights + recommended actions from /synth-report/takeaways.
/// Collapsed by default; expands inline.
struct SynthTakeawaysCard: View {
    let vm: SynthDashboardViewModel
    let reportType: String

    @State private var isExpanded: Bool = false
    @State private var hasRequested = false

    private var takeaways: SynthTakeaways? {
        vm.takeawaysByType[reportType]
    }

    private var isLoading: Bool {
        vm.loadingTakeawaysTypes.contains(reportType)
    }

    var body: some View {
        VStack(spacing: 0) {
            headerButton

            if isExpanded {
                expandedBody
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .background(
            RoundedRectangle(cornerRadius: 14)
                .fill(
                    LinearGradient(
                        colors: [Color.clCyan.opacity(0.08), Color.clPrimary.opacity(0.04)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 14)
                        .stroke(Color.clCyan.opacity(0.25), lineWidth: 1)
                )
        )
        .task {
            if !hasRequested {
                hasRequested = true
                await vm.loadTakeaways(for: reportType)
            }
        }
    }

    private var headerButton: some View {
        Button {
            withAnimation(.easeInOut(duration: 0.2)) { isExpanded.toggle() }
            if isExpanded && takeaways == nil && !isLoading {
                Task { await vm.loadTakeaways(for: reportType) }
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
                    if let t = takeaways {
                        let counts = "\(t.insights?.count ?? 0) insights · \(t.recommendedActions?.count ?? 0) actions"
                        Text(counts)
                            .font(.caption2)
                            .foregroundStyle(Color.clTextSecondary)
                    } else if isLoading {
                        Text("Loading…")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextSecondary)
                    } else if hasRequested {
                        Text("No takeaways yet for this period")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                    } else {
                        Text("AI-generated insights")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextSecondary)
                    }
                }
                Spacer()
                Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
            }
            .padding(14)
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder
    private var expandedBody: some View {
        if isLoading {
            ProgressView()
                .tint(Color.clCyan)
                .padding(.bottom, 14)
        } else if let t = takeaways {
            VStack(alignment: .leading, spacing: 14) {
                if let insights = t.insights, !insights.isEmpty {
                    sectionTitle("Insights")
                    ForEach(insights) { insight in
                        insightRow(insight)
                    }
                }

                if let actions = t.recommendedActions, !actions.isEmpty {
                    sectionTitle("Recommended Actions")
                    ForEach(actions) { action in
                        actionRow(action)
                    }
                }

                if let start = t.periodStart, let end = t.periodEnd {
                    HStack {
                        Spacer()
                        Text("Generated for \(humanDate(start)) – \(humanDate(end))")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
            }
            .padding(.horizontal, 14)
            .padding(.bottom, 14)
        }
    }

    private func sectionTitle(_ s: String) -> some View {
        Text(s.uppercased())
            .font(.system(size: 10, weight: .bold))
            .tracking(0.5)
            .foregroundStyle(Color.clTextTertiary)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func insightRow(_ insight: SynthInsight) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Circle()
                .fill(severityColor(insight.severity))
                .frame(width: 8, height: 8)
                .padding(.top, 5)
            VStack(alignment: .leading, spacing: 3) {
                if let category = insight.category, !category.isEmpty {
                    Text(category.uppercased())
                        .font(.system(size: 9, weight: .medium))
                        .foregroundStyle(Color.clTextTertiary)
                }
                if let title = insight.title {
                    Text(title)
                        .font(.caption)
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clTextPrimary)
                }
                if let body = insight.body {
                    Text(body)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func actionRow(_ action: SynthAction) -> some View {
        HStack(alignment: .top, spacing: 10) {
            priorityBadge(action.priority)
            VStack(alignment: .leading, spacing: 3) {
                if let text = action.action {
                    Text(text)
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(Color.clTextPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack(spacing: 10) {
                    if let impact = action.impact, !impact.isEmpty {
                        Label(impact, systemImage: "arrow.up.right")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clCyan)
                    }
                    if let timeline = action.timeline, !timeline.isEmpty {
                        Label(timeline, systemImage: "clock")
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func priorityBadge(_ p: String?) -> some View {
        let priority = (p ?? "medium").lowercased()
        Text(priority.uppercased())
            .font(.system(size: 8, weight: .bold))
            .padding(.horizontal, 6)
            .padding(.vertical, 3)
            .background(priorityColor(priority).opacity(0.18))
            .foregroundStyle(priorityColor(priority))
            .clipShape(Capsule())
            .frame(minWidth: 50)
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

    private func priorityColor(_ p: String) -> Color {
        switch p {
        case "high", "critical": return .clError
        case "medium": return .clWarning
        case "low": return .clCyan
        default: return .clTextSecondary
        }
    }

    private func humanDate(_ iso: String) -> String {
        // Accept either "YYYY-MM-DD" or ISO8601. Fall back to raw.
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        if let d = f.date(from: String(iso.prefix(10))) {
            return d.formatted(.dateTime.month(.abbreviated).day())
        }
        return iso
    }
}

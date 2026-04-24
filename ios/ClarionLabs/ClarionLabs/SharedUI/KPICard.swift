import SwiftUI

/// Reusable KPI card showing a metric with optional trend indicator
struct KPICard: View {
    let title: String
    let value: String
    let subtitle: String?
    let trend: Double?
    let trendLabel: String?
    let icon: String?

    init(
        title: String,
        value: String,
        subtitle: String? = nil,
        trend: Double? = nil,
        trendLabel: String? = nil,
        icon: String? = nil
    ) {
        self.title = title
        self.value = value
        self.subtitle = subtitle
        self.trend = trend
        self.trendLabel = trendLabel
        self.icon = icon
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                if let icon {
                    Image(systemName: icon)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Text(title)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }

            Text(value)
                .font(.title2)
                .fontWeight(.bold)
                .lineLimit(1)
                .minimumScaleFactor(0.7)

            if let trend {
                HStack(spacing: 4) {
                    Image(systemName: trend >= 0 ? "arrow.up.right" : "arrow.down.right")
                        .font(.caption2)

                    Text(String(format: "%+.1f%%", trend))
                        .font(.caption2)
                        .fontWeight(.medium)

                    if let trendLabel {
                        Text(trendLabel)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                }
                .foregroundStyle(trend >= 0 ? Color.clTrendUp : Color.clTrendDown)
            } else if let subtitle {
                Text(subtitle)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
        .padding()
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.clCardBackground)
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .shadow(color: .black.opacity(0.05), radius: 2, y: 1)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(title): \(value)\(trend.map { String(format: ", trend %+.1f%%", $0) } ?? "")")
    }
}

// MARK: - KPI Card Grid

struct KPICardGrid: View {
    let cards: [KPICardData]

    var body: some View {
        LazyVGrid(
            columns: [
                GridItem(.flexible(), spacing: 12),
                GridItem(.flexible(), spacing: 12)
            ],
            spacing: 12
        ) {
            ForEach(cards) { card in
                KPICard(
                    title: card.title,
                    value: card.value,
                    subtitle: card.subtitle,
                    trend: card.trend,
                    trendLabel: card.trendLabel,
                    icon: card.icon
                )
            }
        }
    }
}

struct KPICardData: Identifiable {
    let id = UUID()
    let title: String
    let value: String
    let subtitle: String?
    let trend: Double?
    let trendLabel: String?
    let icon: String?

    init(
        title: String,
        value: String,
        subtitle: String? = nil,
        trend: Double? = nil,
        trendLabel: String? = "vs prior",
        icon: String? = nil
    ) {
        self.title = title
        self.value = value
        self.subtitle = subtitle
        self.trend = trend
        self.trendLabel = trendLabel
        self.icon = icon
    }
}

#Preview {
    KPICardGrid(cards: [
        KPICardData(title: "Total Spend", value: "$12,450", trend: 5.2, icon: "dollarsign.circle"),
        KPICardData(title: "Leads", value: "48", trend: -3.1, icon: "person.fill"),
        KPICardData(title: "CPA", value: "$259.38", trend: 8.4, icon: "chart.line.downtrend.xyaxis"),
        KPICardData(title: "Admissions", value: "12", subtitle: "25% admit rate", icon: "checkmark.circle"),
    ])
    .padding()
}

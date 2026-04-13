import SwiftUI

/// Reusable dark-themed card container for dashboard sections
struct DashboardCard<Content: View>: View {
    let title: String
    let icon: String
    @ViewBuilder let content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 8) {
                Image(systemName: icon)
                    .foregroundStyle(Color.clCyan)
                    .font(.subheadline)
                Text(title)
                    .font(.headline)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
            }

            content
        }
        .padding(16)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 20))
        .overlay(
            RoundedRectangle(cornerRadius: 20)
                .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
        )
    }
}

/// Reusable dark-themed KPI card for dashboard grids
struct DashboardKPICard: View {
    let data: KPICardData

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                if let icon = data.icon {
                    Image(systemName: icon)
                        .font(.caption2)
                        .foregroundStyle(Color.clCyan)
                }
                Text(data.title)
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
            }

            Text(data.value)
                .font(.title2)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
                .lineLimit(1)
                .minimumScaleFactor(0.7)

            if let trend = data.trend {
                HStack(spacing: 4) {
                    Image(systemName: trend >= 0 ? "arrow.up.right" : "arrow.down.right")
                        .font(.caption2)
                    Text(String(format: "%+.1f%%", trend))
                        .font(.caption2)
                        .fontWeight(.medium)
                }
                .foregroundStyle(trend >= 0 ? Color.clSuccess : Color.clError)
            } else if let subtitle = data.subtitle {
                Text(subtitle)
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(
            RoundedRectangle(cornerRadius: 16)
                .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
        )
    }
}

/// Small metric label used in campaign rows
struct MetricPill: View {
    let label: String
    let value: String

    var body: some View {
        VStack(spacing: 2) {
            Text(value)
                .font(.caption)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clTextPrimary)
            Text(label)
                .font(.system(size: 9))
                .foregroundStyle(Color.clTextTertiary)
        }
    }
}

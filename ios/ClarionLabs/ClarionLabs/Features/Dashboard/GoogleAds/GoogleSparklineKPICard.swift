import SwiftUI
import Charts

/// KPI card with inline sparkline — Google Ads dashboard.
struct GoogleSparklineKPICard: View {
    let data: SparklineKPIData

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
                Spacer()
                if let trend = data.trend {
                    HStack(spacing: 2) {
                        Image(systemName: trend >= 0 ? "arrow.up.right" : "arrow.down.right")
                            .font(.system(size: 9))
                        Text(String(format: "%+.1f%%", trend))
                            .font(.system(size: 10, weight: .medium))
                    }
                    .foregroundStyle(trend >= 0 ? Color.clSuccess : Color.clError)
                }
            }

            Text(data.value)
                .font(.title3)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
                .lineLimit(1)
                .minimumScaleFactor(0.6)

            sparklineChart
                .frame(height: 28)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 14))
        .overlay(
            RoundedRectangle(cornerRadius: 14)
                .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
        )
    }

    @ViewBuilder
    private var sparklineChart: some View {
        if let spark = data.spark, spark.count > 1 {
            let trendColor: Color = (data.trend ?? 0) >= 0 ? .clSuccess : .clError
            Chart {
                ForEach(Array(spark.enumerated()), id: \.offset) { idx, val in
                    LineMark(x: .value("i", idx), y: .value("v", val))
                        .foregroundStyle(trendColor)
                        .interpolationMethod(.catmullRom)
                    AreaMark(x: .value("i", idx), y: .value("v", val))
                        .foregroundStyle(trendColor.opacity(0.18))
                        .interpolationMethod(.catmullRom)
                }
            }
            .chartXAxis(.hidden)
            .chartYAxis(.hidden)
            .chartPlotStyle { $0.background(.clear) }
        } else {
            Rectangle().fill(Color.clear)
        }
    }
}

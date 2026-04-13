import SwiftUI
import Charts

struct GoogleAdsDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: GoogleAdsDashboardViewModel?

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
        }
    }

    private func googleAdsContent(_ vm: GoogleAdsDashboardViewModel) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 20) {
                DateRangePicker(
                    selectedPreset: Binding(get: { vm.selectedPreset }, set: { vm.selectedPreset = $0; Task { await vm.loadData() } }),
                    customStart: Binding(get: { vm.customStart }, set: { vm.customStart = $0 }),
                    customEnd: Binding(get: { vm.customEnd }, set: { vm.customEnd = $0 })
                )

                // KPI Cards
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
                    ForEach(vm.kpiCards) { card in DashboardKPICard(data: card) }
                }

                // Time series chart
                if !vm.timeseries.isEmpty {
                    DashboardCard(title: "Performance Trend", icon: "chart.xyaxis.line") {
                        Chart(vm.timeseries) { point in
                            if let date = point.parsedDate {
                                LineMark(x: .value("Date", date), y: .value("Clicks", point.clicks ?? 0))
                                    .foregroundStyle(Color.clPrimary)
                                    .interpolationMethod(.catmullRom)

                                LineMark(x: .value("Date", date), y: .value("Conversions", Int(point.conversions ?? 0)))
                                    .foregroundStyle(Color.clCyan)
                                    .interpolationMethod(.catmullRom)
                            }
                        }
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
                        .chartForegroundStyleScale(["Clicks": Color.clPrimary, "Conversions": Color.clCyan])
                        .frame(height: 200)
                    }
                }

                // Campaigns
                if !vm.campaigns.isEmpty {
                    DashboardCard(title: "Campaigns", icon: "megaphone") {
                        VStack(spacing: 0) {
                            ForEach(vm.campaigns) { campaign in
                                VStack(alignment: .leading, spacing: 8) {
                                    HStack {
                                        Text(campaign.campaignName ?? "Unknown")
                                            .font(.subheadline)
                                            .fontWeight(.medium)
                                            .foregroundStyle(Color.clTextPrimary)
                                            .lineLimit(1)
                                        Spacer()
                                        Circle()
                                            .fill(campaign.isEnabled ? Color.clSuccess : Color.clTextTertiary)
                                            .frame(width: 6, height: 6)
                                    }

                                    HStack(spacing: 16) {
                                        MetricPill(label: "Spend", value: "$\(String(format: "%.0f", campaign.cost ?? 0))")
                                        MetricPill(label: "Clicks", value: "\(campaign.clicks ?? 0)")
                                        MetricPill(label: "Conv", value: String(format: "%.0f", campaign.conversions ?? 0))
                                        MetricPill(label: "CPA", value: "$\(String(format: "%.0f", campaign.costPerConversion ?? 0))")
                                    }
                                }
                                .padding(.vertical, 12)
                                if campaign.id != vm.campaigns.last?.id {
                                    Divider().background(Color.clBorder)
                                }
                            }
                        }
                    }
                }

                // Landing pages
                if !vm.landingPages.isEmpty {
                    DashboardCard(title: "Landing Pages", icon: "globe") {
                        VStack(spacing: 0) {
                            ForEach(vm.landingPages.prefix(10)) { lp in
                                HStack {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(lp.shortUrl)
                                            .font(.caption)
                                            .foregroundStyle(Color.clCyan)
                                            .lineLimit(1)
                                        Text("\(lp.totalLeads ?? 0) leads, \(lp.admissionsCount ?? 0) admits")
                                            .font(.caption2)
                                            .foregroundStyle(Color.clTextTertiary)
                                    }
                                    Spacer()
                                    if let cost = lp.estCost {
                                        Text("$\(String(format: "%.0f", cost))")
                                            .font(.caption)
                                            .fontWeight(.semibold)
                                            .foregroundStyle(Color.clTextPrimary)
                                    }
                                }
                                .padding(.vertical, 8)
                                if lp.id != vm.landingPages.prefix(10).last?.id {
                                    Divider().background(Color.clBorder)
                                }
                            }
                        }
                    }
                }

                Spacer().frame(height: 20)
            }
            .padding(.horizontal, 16)
        }
        .refreshable { await vm.loadData() }
    }
}

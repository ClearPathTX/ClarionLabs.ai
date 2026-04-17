import SwiftUI

struct MetaStateDetailSheet: View {
    let state: MetaStatePerformance
    let cities: [MetaCityPerformance]

    @Environment(\.dismiss) private var dismiss

    private var sortedCities: [MetaCityPerformance] {
        cities.filter { $0.stateCode == state.stateCode }.sorted { $0.leads > $1.leads }
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 16) {
                        // State summary
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Text(state.stateName)
                                    .font(.title3).fontWeight(.bold)
                                    .foregroundStyle(Color.clTextPrimary)
                                Spacer()
                                Text("\(String(format: "%.1f", state.percentage))% share")
                                    .font(.caption)
                                    .padding(.horizontal, 8).padding(.vertical, 3)
                                    .background(Color.clCyan.opacity(0.18))
                                    .foregroundStyle(Color.clCyan)
                                    .clipShape(Capsule())
                            }
                            HStack(spacing: 14) {
                                MetricPill(label: "Leads", value: "\(state.leads)")
                                MetricPill(label: "Spend", value: SynthFormat.currency(state.spend))
                                MetricPill(label: "CPL", value: SynthFormat.currency(state.cpl))
                                MetricPill(label: "Impr", value: SynthFormat.int(state.impressions))
                            }
                        }
                        .padding(14)
                        .background(Color.clSurface)
                        .clipShape(RoundedRectangle(cornerRadius: 14))

                        // Cities
                        DashboardCard(title: "Cities (\(sortedCities.count))", icon: "building.2") {
                            if sortedCities.isEmpty {
                                Text("No city-level data for this state.")
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextTertiary)
                                    .padding(.vertical, 10)
                            } else {
                                VStack(spacing: 0) {
                                    ForEach(sortedCities) { c in
                                        VStack(alignment: .leading, spacing: 4) {
                                            HStack {
                                                Text(c.cityName)
                                                    .font(.caption).fontWeight(.medium)
                                                    .foregroundStyle(Color.clTextPrimary)
                                                if let r = c.radius {
                                                    Text("\(r) mi")
                                                        .font(.system(size: 9, weight: .semibold))
                                                        .padding(.horizontal, 5).padding(.vertical, 1)
                                                        .background(Color.clPrimary.opacity(0.15))
                                                        .foregroundStyle(Color.clPrimary)
                                                        .clipShape(Capsule())
                                                }
                                                Spacer()
                                                Text("\(c.leads) leads")
                                                    .font(.caption).fontWeight(.semibold)
                                                    .foregroundStyle(Color.clCyan)
                                            }
                                            HStack(spacing: 10) {
                                                Text(SynthFormat.currency(c.spend))
                                                Text("·")
                                                Text("\(SynthFormat.currency(c.cpl)) CPL")
                                                Text("·")
                                                Text("\(SynthFormat.int(c.impressions)) impr")
                                            }
                                            .font(.caption2)
                                            .foregroundStyle(Color.clTextTertiary)
                                        }
                                        .padding(.vertical, 8)
                                        if c.id != sortedCities.last?.id {
                                            Divider().background(Color.clBorder)
                                        }
                                    }
                                }
                            }
                        }

                        Spacer().frame(height: 20)
                    }
                    .padding(.horizontal, 16)
                    .padding(.top, 12)
                }
            }
            .navigationTitle(state.stateCode)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
        }
    }
}

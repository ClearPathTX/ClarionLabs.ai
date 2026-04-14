import SwiftUI

struct DashboardPickerView: View {
    var initialDashboard: DashboardType = .synthReport
    @State private var selectedDashboard: DashboardType = .synthReport

    init(initialDashboard: DashboardType = .synthReport) {
        self.initialDashboard = initialDashboard
        _selectedDashboard = State(initialValue: initialDashboard)
    }

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            VStack(spacing: 0) {
                // Dashboard selector
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(DashboardType.allCases) { dash in
                            Button {
                                Haptics.selection()
                                withAnimation(.easeInOut(duration: 0.2)) {
                                    selectedDashboard = dash
                                }
                            } label: {
                                HStack(spacing: 6) {
                                    Image(systemName: dash.icon)
                                        .font(.caption2)
                                    Text(dash.title)
                                        .font(.caption)
                                        .fontWeight(selectedDashboard == dash ? .semibold : .regular)
                                }
                                .padding(.horizontal, 14)
                                .padding(.vertical, 8)
                                .background(
                                    selectedDashboard == dash
                                    ? AnyShapeStyle(LinearGradient.clPrimaryGradient)
                                    : AnyShapeStyle(Color.clSurface)
                                )
                                .foregroundStyle(selectedDashboard == dash ? .white : Color.clTextSecondary)
                                .clipShape(Capsule())
                                .overlay(
                                    Capsule().stroke(
                                        selectedDashboard == dash ? Color.clear : Color.clBorder,
                                        lineWidth: 1
                                    )
                                )
                            }
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                }
                .background(
                    Color.clSurface.opacity(0.5)
                        .overlay(
                            Rectangle()
                                .frame(height: 1)
                                .foregroundStyle(Color.clCyan.opacity(0.2)),
                            alignment: .bottom
                        )
                )

                // Dashboard content — each wrapped in ConnectionGate so SaaS users
                // see a "Connect" CTA instead of an empty dashboard when the underlying
                // platform isn't wired up. Mirrors web's per-dashboard connection check.
                Group {
                    switch selectedDashboard {
                    case .synthReport:
                        ConnectionGate(platform: .synthReport) { SynthDashboardView() }
                    case .ctm:
                        ConnectionGate(platform: .ctm) { CTMDashboardView() }
                    case .googleAds:
                        ConnectionGate(platform: .googleAds) { GoogleAdsDashboardView() }
                    case .metaAds:
                        ConnectionGate(platform: .metaAds) { MetaAdsDashboardView() }
                    }
                }
                .id(selectedDashboard)
            }
        }
        .navigationTitle("Dashboard")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
    }
}

enum DashboardType: String, CaseIterable, Identifiable, Sendable {
    case synthReport = "SynthReport"
    case ctm = "CTM"
    case googleAds = "Google Ads"
    case metaAds = "Meta Ads"

    var id: String { rawValue }

    var title: String { rawValue }

    var icon: String {
        switch self {
        case .synthReport: return "chart.pie"
        case .ctm: return "phone.fill"
        case .googleAds: return "magnifyingglass"
        case .metaAds: return "f.cursive.circle"
        }
    }
}

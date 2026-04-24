import SwiftUI

/// Mirrors the web pattern: each dashboard checks its own required connection and
/// renders either the dashboard or a "Connect" CTA that routes to Settings → Connections.
/// Web references: SaaSMetaDashboard.tsx (Meta gate), SaaSDashboard.tsx (lock cards).
struct ConnectionGate<Content: View>: View {
    let platform: DashboardType
    @ViewBuilder let content: () -> Content

    @Environment(APIClient.self) private var apiClient
    @State private var status: ConnectionStatus?
    @State private var isLoading = true
    @State private var error: String?

    var body: some View {
        Group {
            if isLoading {
                ProgressView().tint(Color.clCyan)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Color.clBackground)
            } else if let error {
                VStack(spacing: 12) {
                    Text("Couldn't check connection")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                    Button("Retry") { Task { await load() } }
                        .foregroundStyle(Color.clCyan)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color.clBackground)
            } else if isConnected {
                content()
            } else {
                ConnectPlatformCTA(platform: platform)
            }
        }
        .task { if status == nil { await load() } }
    }

    private var isConnected: Bool {
        switch platform {
        case .googleAds: return status?.googleAds?.isConnected ?? false
        case .metaAds: return status?.metaAds?.isConnected ?? false
        case .ctm: return status?.ctm?.isConnected ?? false
        // SynthReport aggregates Google + Meta + Salesforce; treat as available if any ad platform connected.
        case .synthReport:
            let g = status?.googleAds?.isConnected ?? false
            let m = status?.metaAds?.isConnected ?? false
            return g || m
        }
    }

    private func load() async {
        isLoading = true
        error = nil
        do {
            status = try await apiClient.request(.connectionsStatus)
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isLoading = false
    }
}

/// "Connect" CTA shown when a required platform isn't wired up.
/// Mirrors web pattern of linking to `/saas/settings?tab=connections`.
struct ConnectPlatformCTA: View {
    let platform: DashboardType

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            VStack(spacing: 20) {
                ZStack {
                    Circle()
                        .fill(LinearGradient.clPrimaryGradient.opacity(0.15))
                        .frame(width: 88, height: 88)
                    Image(systemName: platform.icon)
                        .font(.system(size: 36))
                        .foregroundStyle(LinearGradient.clPrimaryGradient)
                }

                VStack(spacing: 6) {
                    Text("\(platform.title) not connected")
                        .font(.title3)
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clTextPrimary)
                    Text(description)
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 32)
                }

                NavigationLink {
                    ConnectionsView()
                } label: {
                    Text("Connect \(platform.title)")
                        .font(.subheadline)
                        .fontWeight(.semibold)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 24)
                        .padding(.vertical, 12)
                        .background(
                            Capsule().fill(LinearGradient.clPrimaryGradient)
                        )
                        .shadow(color: Color.clCyan.opacity(0.3), radius: 8, y: 2)
                }
            }
            .padding(24)
        }
    }

    private var description: String {
        switch platform {
        case .googleAds: return "Link your Google Ads account in Settings to see campaign KPIs and keyword performance."
        case .metaAds: return "Link your Meta Ads account in Settings to see Facebook and Instagram campaign data."
        case .ctm: return "Connect Call Tracking Metrics in Settings to see call analytics and outcomes."
        case .synthReport: return "Connect at least one ad platform (Google or Meta) to see the unified SynthReport."
        }
    }
}

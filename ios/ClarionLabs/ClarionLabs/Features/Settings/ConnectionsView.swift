import SwiftUI

struct ConnectionsView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var status: ConnectionStatus?
    @State private var isLoading = true
    @State private var error: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if isLoading && status == nil {
                ProgressView().tint(Color.clCyan)
            } else {
                content
            }
        }
        .navigationTitle("Connections")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await load() }
    }

    @ViewBuilder
    private var content: some View {
        List {
            if let error {
                Section {
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }
                .listRowBackground(Color.clError.opacity(0.1))
            }

            Section("Ad Platforms") {
                connectionRow(
                    name: "Google Ads",
                    icon: "magnifyingglass",
                    color: .blue,
                    connection: status?.googleAds
                )
                connectionRow(
                    name: "Meta Ads",
                    icon: "f.cursive.circle",
                    color: .purple,
                    connection: status?.metaAds
                )
            }
            .listRowBackground(Color.clSurface)

            Section("Analytics") {
                connectionRow(
                    name: "Google Analytics 4",
                    icon: "chart.bar",
                    color: .orange,
                    connection: status?.ga4
                )
                connectionRow(
                    name: "Call Tracking Metrics",
                    icon: "phone.fill",
                    color: .cyan,
                    connection: status?.ctm
                )
            }
            .listRowBackground(Color.clSurface)

            Section("CRM") {
                connectionRow(
                    name: "Salesforce",
                    icon: "cloud",
                    color: .blue,
                    connection: status?.salesforce
                )
            }
            .listRowBackground(Color.clSurface)
        }
        .scrollContentBackground(.hidden)
        .refreshable { await load() }
    }

    @ViewBuilder
    private func connectionRow(name: String, icon: String, color: Color, connection: ServiceConnection?) -> some View {
        HStack(spacing: 12) {
            Image(systemName: icon)
                .foregroundStyle(color)
                .frame(width: 24)

            VStack(alignment: .leading, spacing: 2) {
                Text(name)
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextPrimary)

                if let conn = connection {
                    if conn.isConnected {
                        if let account = conn.accountName {
                            Text(account)
                                .font(.caption)
                                .foregroundStyle(Color.clTextSecondary)
                        }
                        if let synced = conn.lastSynced {
                            Text("Synced \(synced.formatted(.relative(presentation: .named)))")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    } else if let err = conn.error {
                        Text(err)
                            .font(.caption)
                            .foregroundStyle(Color.clError)
                    }
                }
            }

            Spacer()

            if let conn = connection {
                HStack(spacing: 4) {
                    Circle()
                        .fill(conn.isConnected ? Color.clGreen : Color.clError)
                        .frame(width: 8, height: 8)
                    Text(conn.isConnected ? "Connected" : "Disconnected")
                        .font(.caption2)
                        .foregroundStyle(conn.isConnected ? Color.clGreen : Color.clError)
                }
            } else {
                Text("Not Set Up")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }
        }
    }

    private func load() async {
        isLoading = true
        do {
            status = try await apiClient.request(.connectionsStatus)
        } catch {
            self.error = error.localizedDescription
        }
        isLoading = false
    }
}

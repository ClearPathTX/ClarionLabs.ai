import SwiftUI

// MARK: - Models

struct SyncStatusResponse: Codable, Sendable {
    let connectedAccounts: [ConnectedAccountStatus]?
    let recentJobs: [SyncJobSummary]?
    let activeJobCount: Int?
}

struct ConnectedAccountStatus: Codable, Sendable, Identifiable {
    let platform: String?
    let accountId: String?
    let accountName: String?
    let isActive: Bool?
    let syncEnabled: Bool?
    let lastSyncAt: Date?
    let lastSyncStatus: String?
    let lastSyncError: String?
    let consecutiveFailures: Int?

    var id: String { accountId ?? UUID().uuidString }

    var healthStatus: HealthStatus {
        guard isActive == true, syncEnabled == true else { return .inactive }
        if (consecutiveFailures ?? 0) >= 3 { return .failing }
        if (consecutiveFailures ?? 0) >= 1 { return .warning }
        if let last = lastSyncAt, Date().timeIntervalSince(last) > 48 * 3600 { return .stale }
        return .healthy
    }

    enum HealthStatus: String {
        case healthy, warning, stale, failing, inactive

        var color: Color {
            switch self {
            case .healthy: return .clGreen
            case .warning: return .yellow
            case .stale: return .orange
            case .failing: return .clError
            case .inactive: return .gray
            }
        }

        var icon: String {
            switch self {
            case .healthy: return "checkmark.circle.fill"
            case .warning: return "exclamationmark.triangle.fill"
            case .stale: return "clock.fill"
            case .failing: return "xmark.circle.fill"
            case .inactive: return "minus.circle.fill"
            }
        }
    }
}

struct SyncJobSummary: Codable, Sendable, Identifiable {
    let id: String?
    let platform: String?
    let jobType: String?
    let status: String?
    let startedAt: Date?
    let completedAt: Date?
    let processedItems: Int?
    let totalItems: Int?
    let failedItems: Int?
    let errorMessage: String?

    var jobId: String { id ?? UUID().uuidString }

    var statusColor: Color {
        switch status?.lowercased() {
        case "completed": return .clGreen
        case "running": return .clCyan
        case "failed": return .clError
        case "pending": return .yellow
        default: return .gray
        }
    }

    var progress: Double? {
        guard let total = totalItems, total > 0, let processed = processedItems else { return nil }
        return Double(processed) / Double(total)
    }
}

struct SyncMetricsResponse: Codable, Sendable {
    let syncSuccessRate7d: Double?
    let avgSyncDurationSeconds: Double?
    let totalItemsSynced24h: Int?
    let totalItemsSynced7d: Int?
    let jobsCompleted24h: Int?
    let jobsFailed24h: Int?
}

struct ConnectionHealthResponse: Codable, Sendable {
    let healthy: Int?
    let warning: Int?
    let stale: Int?
    let failing: Int?
    let accounts: [ConnectedAccountStatus]?
}

// MARK: - Data Sync Dashboard View

struct DataSyncDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var syncStatus: SyncStatusResponse?
    @State private var metrics: SyncMetricsResponse?
    @State private var health: ConnectionHealthResponse?
    @State private var isLoading = true
    @State private var error: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if isLoading && syncStatus == nil {
                DashboardSkeleton()
            } else if let error {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle")
                        .font(.largeTitle)
                        .foregroundStyle(Color.clError)
                    Text(error)
                        .foregroundStyle(Color.clTextSecondary)
                        .multilineTextAlignment(.center)
                    Button("Retry") {
                        Haptics.light()
                        Task { await loadAll() }
                    }
                    .foregroundStyle(Color.clCyan)
                }
                .padding()
            } else {
                ScrollView {
                    VStack(spacing: 16) {
                        healthSummarySection
                        metricsSection
                        accountsSection
                        recentJobsSection
                    }
                    .padding(16)
                }
                .refreshable { await loadAll() }
            }
        }
        .navigationTitle("Data Sync")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .task { await loadAll() }
    }

    // MARK: - Health Summary

    @ViewBuilder
    private var healthSummarySection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Connection Health")
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clCyan)

            HStack(spacing: 10) {
                healthPill(count: health?.healthy ?? 0, label: "Healthy", color: .clGreen)
                healthPill(count: health?.warning ?? 0, label: "Warning", color: .yellow)
                healthPill(count: health?.stale ?? 0, label: "Stale", color: .orange)
                healthPill(count: health?.failing ?? 0, label: "Failing", color: .clError)
            }
        }
    }

    @ViewBuilder
    private func healthPill(count: Int, label: String, color: Color) -> some View {
        VStack(spacing: 4) {
            Text("\(count)")
                .font(.title3)
                .fontWeight(.bold)
                .foregroundStyle(count > 0 ? color : Color.clTextTertiary)
            Text(label)
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Metrics

    @ViewBuilder
    private var metricsSection: some View {
        if let metrics {
            VStack(alignment: .leading, spacing: 10) {
                Text("Sync Metrics (7 Days)")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)

                LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                    metricCard(label: "Success Rate", value: String(format: "%.0f%%", (metrics.syncSuccessRate7d ?? 0) * 100), color: .clGreen)
                    metricCard(label: "Avg Duration", value: formatDuration(metrics.avgSyncDurationSeconds), color: .clCyan)
                    metricCard(label: "Synced (24h)", value: formatNumber(metrics.totalItemsSynced24h), color: .clPrimary)
                    metricCard(label: "Failed (24h)", value: "\(metrics.jobsFailed24h ?? 0)", color: (metrics.jobsFailed24h ?? 0) > 0 ? .clError : .clGreen)
                }
            }
        }
    }

    @ViewBuilder
    private func metricCard(label: String, value: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label)
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
            Text(value)
                .font(.title3)
                .fontWeight(.bold)
                .foregroundStyle(color)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Accounts

    @ViewBuilder
    private var accountsSection: some View {
        let accounts = syncStatus?.connectedAccounts ?? health?.accounts ?? []
        if !accounts.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                Text("Connected Accounts")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)

                ForEach(accounts) { account in
                    accountRow(account)
                }
            }
        }
    }

    @ViewBuilder
    private func accountRow(_ account: ConnectedAccountStatus) -> some View {
        HStack(spacing: 12) {
            Image(systemName: platformIcon(account.platform))
                .foregroundStyle(platformColor(account.platform))
                .frame(width: 28)

            VStack(alignment: .leading, spacing: 2) {
                Text(account.accountName ?? account.accountId ?? "Unknown")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                HStack(spacing: 6) {
                    Text(account.platform?.replacingOccurrences(of: "_", with: " ").capitalized ?? "")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                    if let last = account.lastSyncAt {
                        Text("Last: \(last.formatted(.relative(presentation: .named)))")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
            }

            Spacer()

            let status = account.healthStatus
            Image(systemName: status.icon)
                .font(.caption)
                .foregroundStyle(status.color)
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Recent Jobs

    @ViewBuilder
    private var recentJobsSection: some View {
        let jobs = syncStatus?.recentJobs ?? []
        if !jobs.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                Text("Recent Jobs")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)

                ForEach(jobs) { job in
                    jobRow(job)
                }
            }
        }
    }

    @ViewBuilder
    private func jobRow(_ job: SyncJobSummary) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Image(systemName: platformIcon(job.platform))
                    .font(.caption)
                    .foregroundStyle(platformColor(job.platform))
                Text(job.jobType?.replacingOccurrences(of: "_", with: " ").capitalized ?? "Sync")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
                Text(job.status?.capitalized ?? "")
                    .font(.caption2)
                    .fontWeight(.semibold)
                    .foregroundStyle(job.statusColor)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(job.statusColor.opacity(0.15))
                    .clipShape(Capsule())
            }

            if let progress = job.progress {
                ProgressView(value: progress)
                    .tint(Color.clCyan)
            }

            HStack {
                if let processed = job.processedItems {
                    Text("\(processed) items")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                Spacer()
                if let started = job.startedAt {
                    Text(started.formatted(.relative(presentation: .named)))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }

            if let err = job.errorMessage, !err.isEmpty {
                Text(err)
                    .font(.caption2)
                    .foregroundStyle(Color.clError)
                    .lineLimit(2)
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Helpers

    private func platformIcon(_ platform: String?) -> String {
        switch platform?.lowercased() {
        case "google_ads": return "magnifyingglass"
        case "meta_ads": return "f.cursive.circle"
        case "ga4": return "chart.line.uptrend.xyaxis"
        case "salesforce": return "cloud.fill"
        case "ctm": return "phone.fill"
        default: return "arrow.triangle.2.circlepath"
        }
    }

    private func platformColor(_ platform: String?) -> Color {
        switch platform?.lowercased() {
        case "google_ads": return .clPrimary
        case "meta_ads": return .purple
        case "ga4": return .orange
        case "salesforce": return .cyan
        case "ctm": return .clGreen
        default: return .gray
        }
    }

    private func formatDuration(_ seconds: Double?) -> String {
        guard let seconds, seconds > 0 else { return "N/A" }
        if seconds < 60 { return String(format: "%.0fs", seconds) }
        return String(format: "%.0fm", seconds / 60)
    }

    private func formatNumber(_ n: Int?) -> String {
        guard let n else { return "0" }
        if n >= 1000 { return String(format: "%.1fK", Double(n) / 1000) }
        return "\(n)"
    }

    // MARK: - Data Loading

    private func loadAll() async {
        isLoading = true
        error = nil

        do {
            async let statusReq: SyncStatusResponse = apiClient.request(.syncStatus)
            async let metricsReq: SyncMetricsResponse = apiClient.request(.syncMetrics)
            async let healthReq: ConnectionHealthResponse = apiClient.request(.syncHealth)

            let (s, m, h) = try await (statusReq, metricsReq, healthReq)
            syncStatus = s
            metrics = m
            health = h
        } catch {
            DebugLog.write("loadAll parallel failed, retrying individually: \(error)", tag: "SYNC")
            // Try loading individually — some endpoints may fail
            var failures: [String] = []
            do {
                syncStatus = try await apiClient.request(.syncStatus)
            } catch {
                DebugLog.write("syncStatus FAILED: \(error)", tag: "SYNC")
                failures.append("status")
            }
            do {
                metrics = try await apiClient.request(.syncMetrics)
            } catch {
                DebugLog.write("syncMetrics FAILED: \(error)", tag: "SYNC")
                failures.append("metrics")
            }
            do {
                health = try await apiClient.request(.syncHealth)
            } catch {
                DebugLog.write("syncHealth FAILED: \(error)", tag: "SYNC")
                failures.append("health")
            }

            if syncStatus == nil && metrics == nil && health == nil {
                self.error = "Unable to load sync data: \(error.localizedDescription)"
            } else if !failures.isEmpty {
                self.error = "Partial load: \(failures.joined(separator: ", ")) unavailable"
            }
        }

        isLoading = false
    }
}

import SwiftUI

/// Token usage dashboard. Mirrors web SaaSUnifiedSettings "Usage" tab.
/// Shows total tokens/cost for the trailing window + breakdown by endpoint.
struct UsageView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var summary: TokenUsageSummary?
    @State private var byEndpoint: [EndpointUsage] = []
    @State private var days: Int = 30
    @State private var isLoading = true
    @State private var loadError: String?

    private let rangeOptions: [Int] = [7, 30, 90]

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            if isLoading && summary == nil {
                ProgressView().tint(Color.clCyan)
            } else {
                content
            }
        }
        .navigationTitle("Usage")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await load() }
        .refreshable { await load() }
    }

    @ViewBuilder
    private var content: some View {
        List {
            Section {
                Picker("Range", selection: $days) {
                    ForEach(rangeOptions, id: \.self) { d in
                        Text("\(d) days").tag(d)
                    }
                }
                .pickerStyle(.segmented)
                .onChange(of: days) { _, _ in Task { await load() } }
            }
            .listRowBackground(Color.clSurface)

            if let loadError {
                Section {
                    Text(loadError)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }
                .listRowBackground(Color.clError.opacity(0.1))
            }

            if let s = summary {
                Section("Summary") {
                    row("Total API calls", "\(s.totalApiCalls)")
                    row("Total tokens", compact(s.totalTokens))
                    row("Input tokens", compact(s.totalInputTokens))
                    row("Output tokens", compact(s.totalOutputTokens))
                    row("Total cost", "$\(s.totalCostUsd)")
                    row("Avg tokens/call", String(format: "%.0f", s.avgTokensPerCall))
                }
                .listRowBackground(Color.clSurface)
            }

            if !byEndpoint.isEmpty {
                Section("By Endpoint") {
                    ForEach(byEndpoint.prefix(20)) { ep in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(ep.endpoint)
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextPrimary)
                                    .lineLimit(1)
                                    .truncationMode(.middle)
                                Text("\(ep.totalCalls) calls • \(compact(ep.totalTokens)) tokens")
                                    .font(.caption2)
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                            Spacer()
                            Text("$\(ep.totalCostUsd)")
                                .font(.caption)
                                .foregroundStyle(Color.clCyan)
                        }
                    }
                }
                .listRowBackground(Color.clSurface)
            }
        }
        .scrollContentBackground(.hidden)
    }

    @ViewBuilder
    private func row(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
            Spacer()
            Text(value)
                .font(.subheadline)
                .foregroundStyle(Color.clTextPrimary)
        }
    }

    private func compact(_ n: Int) -> String {
        let f = NumberFormatter()
        f.numberStyle = .decimal
        return f.string(from: NSNumber(value: n)) ?? "\(n)"
    }

    private func load() async {
        isLoading = true
        loadError = nil
        async let summaryTask: TokenUsageSummary? = try? await apiClient.request(.usageSummary(days: days))
        async let endpointsTask: [EndpointUsage] = (try? await apiClient.request(.usageByEndpoint(days: days))) ?? []
        let (s, eps) = await (summaryTask, endpointsTask)
        summary = s
        byEndpoint = eps
        if s == nil && eps.isEmpty {
            loadError = "No usage data yet."
        }
        isLoading = false
    }
}

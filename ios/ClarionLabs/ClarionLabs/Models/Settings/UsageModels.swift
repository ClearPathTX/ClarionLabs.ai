import Foundation

struct TokenUsageSummary: Codable, Sendable {
    let totalInputTokens: Int
    let totalOutputTokens: Int
    let totalTokens: Int
    let totalCostCents: Int
    let totalCostUsd: String
    let totalApiCalls: Int
    let avgTokensPerCall: Double
    let avgCostPerCallCents: Double
    let dateRange: [String: String]
}

struct EndpointUsage: Codable, Sendable, Identifiable {
    let endpoint: String
    let totalCalls: Int
    let totalTokens: Int
    let totalCostCents: Int
    let totalCostUsd: String
    let avgTokensPerCall: Double

    var id: String { endpoint }
}

struct DailyUsage: Codable, Sendable, Identifiable {
    let date: String
    let totalCalls: Int
    let totalTokens: Int
    let totalCostCents: Int
    let inputTokens: Int
    let outputTokens: Int

    var id: String { date }
}

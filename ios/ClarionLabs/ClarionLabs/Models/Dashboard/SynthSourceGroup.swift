import Foundation

/// /synth-report/sf-leads/source-group-detail and /sf-opps/source-group-detail.
/// Per-source-value drill-down within a source group (e.g. google_ads → each campaign).
struct SynthSourceGroupDetailResponse: Codable, Sendable {
    let period: SynthPeriod?
    let groupName: String?
    let groupLabel: String?
    let summary: SynthSourceGroupSummary?
    let periodBreakdown: [SynthSourceGroupWeek]?
    let hasCampaignMappings: Bool?
    let sourceValues: [SynthSourceValueRow]?
}

struct SynthSourceGroupSummary: Codable, Sendable {
    let total: Int?
    let admitRate: Double?
    let avgVelocityDays: Double?
    let stalePct: Double?
    let convertedCount: Int?
    let conversionRate: Double?
    let totalSpend: Double?
    let cpl: Double?
    let cpa: Double?
}

/// Weekly rollup. Keys match backend exactly — `cost` is spend, `lead_to_vob_pct` etc.
struct SynthSourceGroupWeek: Codable, Sendable, Identifiable {
    let period: String
    let weekStart: String?
    let cost: Double?
    let clicks: Int?
    let impressions: Int?
    let cpc: Double?
    let leads: Int?
    let clickToLeadPct: Double?
    let vobs: Int?
    let viableVob: Int?
    let pitched: Int?
    let admitted: Int?
    let leadToVobPct: Double?
    let vobToViablePct: Double?
    let viableToPitchedPct: Double?
    let pitchedToAdmitPct: Double?
    let costPerLead: Double?
    let costPerVob: Double?
    let costPerViable: Double?
    let costPerAdmit: Double?

    var id: String { weekStart ?? period }
}

struct SynthSourceValueRow: Codable, Sendable, Identifiable {
    let sourceValue: String
    let total: Int?
    let admitRate: Double?
    let funnel: SynthSourceValueFunnel?
    let spend: Double?
    let clicks: Int?
    let impressions: Int?
    let cpl: Double?
    let cpa: Double?

    var id: String { sourceValue }
}

/// Cumulative funnel counts for a single source value.
struct SynthSourceValueFunnel: Codable, Sendable {
    let new: Int?
    let pendingVob: Int?
    let viableVob: Int?
    let pitched: Int?
    let admitted: Int?
}

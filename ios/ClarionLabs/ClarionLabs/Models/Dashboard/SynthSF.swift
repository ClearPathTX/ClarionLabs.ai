import Foundation

// MARK: - SF Leads Batch (/synth-report/sf-leads/batch)

struct SynthSFLeadsBatchResponse: Codable, Sendable {
    let period: SynthPeriod?
    let summary: SynthSFLeadsSummary?
    let trend: SynthSFTrend?
    let sourceBreakdown: [SynthSFSourceGroup]?
    let ownerPerformance: [SynthSFOwnerPerf]?
    let sourcePerformance: [SynthSFSourcePerf]?
    let stageAnalysis: [SynthSFStageAnalysis]?
    let staleness: SynthSFStaleness?
    let conversion: SynthSFConversion?
    let velocity: [String: Double?]?
    let referredOutCount: Int?
    let statusDistribution: [SynthSFStatusCount]?
    let stateBreakdown: [SynthSFStateCount]?
    let leads: SynthSFLeadsPage?
}

struct SynthSFLeadsSummary: Codable, Sendable {
    let totalLeads: Int?
    let funnel: [SynthSFFunnelStage]?
    let conversionMetrics: SynthSFConversionMetrics?
}

struct SynthSFConversionMetrics: Codable, Sendable {
    let vobRate: Double?
    let viableRate: Double?
    let admitRate: Double?
    // Opps uses winRate/avgDealSize/pipelineValue — reuse this struct with nulls for leads.
    let winRate: Double?
    let avgDealSize: Double?
    let pipelineValue: Double?
}

struct SynthSFFunnelStage: Codable, Sendable, Identifiable {
    let stage: String
    let label: String?
    let color: String?
    let count: Int?
    let rate: Double?
    /// Per-stage breakdown of current status values (funnel stage → [status, count]).
    /// Backend populates this on both leads and opps batch responses.
    let statusBreakdown: [SynthSFStatusBreakdownRow]?

    var id: String { stage }
}

struct SynthSFStatusBreakdownRow: Codable, Sendable, Identifiable {
    let status: String
    let count: Int
    let funnelStage: String?

    var id: String { status + "|" + (funnelStage ?? "") }
}

struct SynthSFTrend: Codable, Sendable {
    let daily: [SynthSFDailyCount]?
}

struct SynthSFDailyCount: Codable, Sendable, Identifiable {
    let date: String
    let count: Int?

    var id: String { date }

    var parsedDate: Date? {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.timeZone = TimeZone(identifier: "UTC")
        return f.date(from: date)
    }
}

/// Source group row — used in sourceBreakdown (leads + opps).
struct SynthSFSourceGroup: Codable, Sendable, Identifiable {
    let groupName: String
    let groupLabel: String?
    let total: Int?
    let new: Int?
    let pendingVob: Int?
    let viableVob: Int?
    let pitched: Int?
    let admitted: Int?
    let spend: Double?
    let cpl: Double?
    let cpa: Double?

    var id: String { groupName }
}

struct SynthSFOwnerPerf: Codable, Sendable, Identifiable {
    let ownerName: String
    let total: Int?
    let admitRate: Double?
    let staleLeads: Int?
    let new: Int?
    let pendingVob: Int?
    let viableVob: Int?
    let pitched: Int?
    let admitted: Int?

    var id: String { ownerName }
}

struct SynthSFSourcePerf: Codable, Sendable, Identifiable {
    let groupName: String
    let groupLabel: String?
    let total: Int?
    let admitted: Int?
    let admitRate: Double?

    var id: String { groupName }
}

struct SynthSFStageAnalysis: Codable, Sendable, Identifiable {
    let stage: String
    let label: String?
    let count: Int?
    let rate: Double?
    let staleCount: Int?

    var id: String { stage }
}

struct SynthSFStaleness: Codable, Sendable {
    let active: Int?
    let aging: Int?
    let stale: Int?
    let dead: Int?
    let noActivity: Int?
}

struct SynthSFConversion: Codable, Sendable {
    let convertedCount: Int?
    let total: Int?
    let conversionRate: Double?
    let avgDaysToConvert: Double?
}

struct SynthSFStatusCount: Codable, Sendable, Identifiable {
    let status: String
    let count: Int?
    var id: String { status }
}

struct SynthSFStateCount: Codable, Sendable, Identifiable {
    let state: String
    let count: Int?
    var id: String { state }
}

struct SynthSFLeadsPage: Codable, Sendable {
    let total: Int?
    let page: Int?
    let pageSize: Int?
    let leads: [SynthSFLeadRow]?
}

struct SynthSFLeadRow: Codable, Sendable, Identifiable {
    let id: Int
    let salesforceId: String?
    let name: String?
    let stageStatus: String?
    let funnelStage: String?
    let leadSource: String?
    let ownerName: String?
    let company: String?
    let createdDate: String?
    let daysSinceCreated: Int?
}

// MARK: - SF Opps Batch (/synth-report/sf-opps/batch)

struct SynthSFOppsBatchResponse: Codable, Sendable {
    let period: SynthPeriod?
    let summary: SynthSFOppsSummary?
    let trend: SynthSFTrend?
    let sourceBreakdown: [SynthSFSourceGroup]?
    let ownerPerformance: [SynthSFOwnerPerf]?
    let sourcePerformance: [SynthSFSourcePerf]?
    let stageAnalysis: [SynthSFStageAnalysis]?
    let staleness: SynthSFStaleness?
    let velocity: [String: Double?]?
    let referredOutCount: Int?
    let statusDistribution: [SynthSFStatusCount]?
    let leads: SynthSFOppsPage?   // backend names the pagination container "leads" under opps batch
}

struct SynthSFOppsSummary: Codable, Sendable {
    let totalOpportunities: Int?
    let totalAmount: Double?
    let funnel: [SynthSFFunnelStage]?
    let conversionMetrics: SynthSFConversionMetrics?
}

struct SynthSFOppsPage: Codable, Sendable {
    let total: Int?
    let page: Int?
    let pageSize: Int?
    let opportunities: [SynthSFOppRow]?
}

struct SynthSFOppRow: Codable, Sendable, Identifiable {
    let id: Int
    let salesforceId: String?
    let name: String?
    let stageName: String?
    let funnelStage: String?
    let leadSource: String?
    let ownerName: String?
    let amount: Double?
    let probability: Double?
    let closeDate: String?
    let daysToClose: Int?
    let isWon: Bool?
    let isClosed: Bool?
    let createdDate: String?
}

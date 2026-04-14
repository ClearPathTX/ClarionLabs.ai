import Foundation

// MARK: - GET /synth-report/overview — matches web app's Overview tab exactly

struct SynthOverviewResponse: Codable, Sendable {
    let period: [String: String]?
    let availableData: [String: Bool]?
    let spendSummary: SpendSummary?
    let leadSummary: LeadSummary?
    let oppSummary: OppSummary?
    let efficiency: EfficiencyMetrics?
    let combinedSourceBreakdown: [SourceBreakdown]?
    let channelComparison: [ChannelComparison]?
    let staleness: StalenessData?
    let topOwners: [OwnerData]?
}

struct SpendSummary: Codable, Sendable {
    let totalSpend: Double?
    let googleSpend: Double?
    let metaSpend: Double?
    let dailySpend: [DailySpendPoint]?
}

struct DailySpendPoint: Codable, Sendable, Identifiable {
    let date: String
    let google: Double?
    let meta: Double?
    let total: Double?

    var id: String { date }

    var parsedDate: Date? {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.date(from: date)
    }
}

struct LeadSummary: Codable, Sendable {
    let totalLeads: Int?
    let googleLeads: Int?
    let metaLeads: Int?
    let otherLeads: Int?
    let admitRate: Double?
    let admittedCount: Int?
    let funnel: [OverviewFunnelStage]?
}

struct OverviewFunnelStage: Codable, Sendable, Identifiable {
    let stage: String
    let count: Int?
    let rate: Double?

    var id: String { stage }

    var displayName: String {
        switch stage {
        case "new": return "New"
        case "pending_vob": return "Pending VOB"
        case "referred_out": return "Referred Out"
        case "viable_vob": return "Viable VOB"
        case "pitched": return "Pitched"
        case "admitted": return "Admitted"
        default: return stage.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }

    var stageColor: String {
        switch stage {
        case "new": return "blue"
        case "pending_vob": return "orange"
        case "referred_out": return "red"
        case "viable_vob": return "purple"
        case "pitched": return "cyan"
        case "admitted": return "green"
        default: return "gray"
        }
    }
}

struct OppSummary: Codable, Sendable {
    let totalOpportunities: Int?
    let totalAmount: Double?
    let pipelineValue: Double?
    let winRate: Double?
    let admittedCount: Int?
}

struct EfficiencyMetrics: Codable, Sendable {
    let overallCpl: Double?
    let googleCpl: Double?
    let metaCpl: Double?
    let costPerAdmit: Double?
    let googleCpa: Double?
    let metaCpa: Double?
}

struct SourceBreakdown: Codable, Sendable, Identifiable {
    let source: String?
    let leads: Int?
    let spend: Double?
    let cpl: Double?

    var id: String { source ?? UUID().uuidString }
}

struct ChannelComparison: Codable, Sendable, Identifiable {
    let channel: String?
    let spend: Double?
    let leads: Int?
    let cpl: Double?
    let admissions: Int?
    let cpa: Double?

    var id: String { channel ?? UUID().uuidString }
}

struct StalenessData: Codable, Sendable {
    let active: Int?
    let aging: Int?
    let stale: Int?
    let dead: Int?
    let noActivity: Int?
}

struct OwnerData: Codable, Sendable, Identifiable {
    let owner: String?
    let leads: Int?
    let admitted: Int?
    let admitRate: Double?

    var id: String { owner ?? UUID().uuidString }
}

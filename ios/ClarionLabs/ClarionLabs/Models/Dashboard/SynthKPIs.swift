import Foundation

// MARK: - GET /synth-report/kpis

struct SynthKPIResponse: Codable, Sendable {
    let period: [String: String]?
    let summary: SynthSummaryKPIs
    let channels: [String: SynthChannelKPIs]?
    let funnel: [SynthFunnelStage]?
    let dailyTrend: [SynthDailyPoint]?
    let availableData: [String: Bool]?
}

struct SynthSummaryKPIs: Codable, Sendable {
    let spend: Double?
    let impressions: Int?
    let clicks: Int?
    let leads: Int?
    let vobs: Int?
    let viableVobs: Int?
    let pitched: Int?
    let admissions: Int?
    let cpc: Double?
    let cpl: Double?
    let cpvob: Double?
    let costPerViable: Double?
    let cpa: Double?
    let clickToLead: Double?
    let vobRate: Double?
    let vobToViableRate: Double?
    let viableToPitchedRate: Double?
    let pitchedToAdmitRate: Double?
    let admitRate: Double?
    let conversions: Double?
    let conversionValue: Double?
}

typealias SynthChannelKPIs = SynthSummaryKPIs

struct SynthFunnelStage: Codable, Sendable, Identifiable {
    let stage: String
    let count: Int
    let conversionRate: Double?

    var id: String { stage }
}

struct SynthDailyPoint: Codable, Sendable, Identifiable {
    let date: String
    let spend: Double?
    let leads: Int?
    let vobs: Int?
    let admissions: Int?

    var id: String { date }

    var parsedDate: Date? {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.date(from: date)
    }
}

// MARK: - GET /synth-report/campaigns

struct SynthCampaignRow: Codable, Sendable, Identifiable {
    let campaignId: String?
    let campaignName: String?
    let channel: String?
    let status: String?
    let spend: Double?
    let impressions: Int?
    let clicks: Int?
    let leads: Int?
    let vobs: Int?
    let viableVobs: Int?
    let pitched: Int?
    let admissions: Int?
    let cpc: Double?
    let cpl: Double?
    let cpvob: Double?
    let costPerViable: Double?
    let cpa: Double?
    let clickToLead: Double?
    let vobRate: Double?
    let admitRate: Double?
    let conversions: Double?

    var id: String { campaignId ?? UUID().uuidString }

    var channelIcon: String {
        switch channel?.lowercased() {
        case "google": return "g.circle.fill"
        case "meta": return "m.circle.fill"
        default: return "globe"
        }
    }
}

// MARK: - GET /synth-report/available-tabs

struct SynthAvailableTabs: Codable, Sendable {
    let googleAds: Bool?
    let metaAds: Bool?
    let sfLeads: Bool?
    let sfOpportunities: Bool?
    let availableData: [String: Bool]?
}

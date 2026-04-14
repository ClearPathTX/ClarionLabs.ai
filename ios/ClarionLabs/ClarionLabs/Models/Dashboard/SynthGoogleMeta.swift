import Foundation

// MARK: - Google Summary (/synth-report/google/summary)

struct SynthGoogleSummaryResponse: Codable, Sendable {
    let period: SynthPeriod?
    let summary: SynthGoogleSummary?
    let conversionGoals: [SynthConversionGoal]?
    let campaigns: [SynthGoogleCampaign]?
    let dailyTrend: [SynthChannelDailyPoint]?
}

struct SynthGoogleSummary: Codable, Sendable {
    let spend: Double?
    let impressions: Int?
    let clicks: Int?
    let cpc: Double?
    let ctr: Double?
    let roas: Double?
    let conversions: Double?
    let conversionValue: Double?
}

struct SynthConversionGoal: Codable, Sendable, Identifiable {
    let name: String?
    let category: String?
    let primaryForGoal: Bool?
    let conversions: Double?
    let value: Double?

    var id: String { (category ?? "") + "|" + (name ?? "") }
}

struct SynthGoogleCampaign: Codable, Sendable, Identifiable {
    let campaignId: String
    let campaignName: String?
    let status: String?
    let spend: Double?
    let impressions: Int?
    let clicks: Int?
    let cpc: Double?
    let ctr: Double?
    let conversions: Double?
    let conversionValue: Double?

    var id: String { campaignId }
}

struct SynthChannelDailyPoint: Codable, Sendable, Identifiable {
    let date: String
    let spend: Double?
    let clicks: Int?
    let impressions: Int?

    var id: String { date }

    var parsedDate: Date? {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.timeZone = TimeZone(identifier: "UTC")
        return f.date(from: date)
    }
}

// MARK: - Google Keywords (/synth-report/google/keywords)

struct SynthGoogleKeywordsResponse: Codable, Sendable {
    let period: SynthPeriod?
    let keywords: [SynthKeyword]?
}

struct SynthKeyword: Codable, Sendable, Identifiable {
    let keyword: String?
    let matchType: String?
    let qualityScore: Double?
    let clicks: Int?
    let impressions: Int?
    let ctr: Double?
    let cost: Double?
    let conversions: Double?
    let cpa: Double?

    var id: String { (keyword ?? "") + "|" + (matchType ?? "") }
}

// MARK: - Meta Summary (/synth-report/meta/summary)

struct SynthMetaSummaryResponse: Codable, Sendable {
    let period: SynthPeriod?
    let summary: SynthMetaSummary?
    let campaigns: [SynthMetaCampaign]?
    let dailyTrend: [SynthChannelDailyPoint]?
}

struct SynthMetaSummary: Codable, Sendable {
    let spend: Double?
    let impressions: Int?
    let clicks: Int?
    let reach: Int?
    let leads: Int?
    let cpc: Double?
    let ctr: Double?
    let cpm: Double?
    let cpl: Double?
}

struct SynthMetaCampaign: Codable, Sendable, Identifiable {
    let campaignId: String
    let campaignName: String?
    let status: String?
    let objective: String?
    let spend: Double?
    let impressions: Int?
    let clicks: Int?
    let leads: Int?
    let cpc: Double?
    let ctr: Double?
    let cpl: Double?

    var id: String { campaignId }
}

// MARK: - Meta Demographics (/synth-report/meta/demographics)

struct SynthMetaDemographicsResponse: Codable, Sendable {
    let period: SynthPeriod?
    let ageBreakdown: [SynthDemoBucket]?
    let genderBreakdown: [SynthDemoBucket]?
}

struct SynthDemoBucket: Codable, Sendable, Identifiable {
    let age: String?
    let gender: String?
    let spend: Double?
    let clicks: Int?
    let impressions: Int?

    var id: String { age ?? gender ?? UUID().uuidString }
    var label: String { age ?? gender ?? "—" }
}

// MARK: - Meta Creatives (/synth-report/meta/creatives)

struct SynthMetaCreativesResponse: Codable, Sendable {
    let period: SynthPeriod?
    let creatives: [SynthMetaCreative]?
}

struct SynthMetaCreative: Codable, Sendable, Identifiable {
    let adId: String
    let adName: String?
    let headline: String?
    let body: String?
    let thumbnailUrl: String?
    let mediaType: String?
    let spend: Double?
    let clicks: Int?
    let impressions: Int?
    let ctr: Double?
    let leads: Int?
    let cpl: Double?

    var id: String { adId }
}

// MARK: - Shared

struct SynthPeriod: Codable, Sendable {
    let start: String?
    let end: String?
}

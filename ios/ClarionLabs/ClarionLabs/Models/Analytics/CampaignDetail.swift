import Foundation

// MARK: - GET /analytics/campaigns/{id}/details

struct CampaignDetailResponse: Codable, Sendable {
    let campaignInfo: CampaignDetailInfo
    let kpis: CampaignDetailKPIs
    let keywords: CampaignKeywordAnalysis?
    let adGroups: CampaignAdGroupAnalysis?
    let calls: CampaignCallAnalysis?
    let leadFunnel: CampaignLeadFunnel?
    let timeSeries: [CampaignDetailTimePoint]?
    let recommendations: [CampaignRecommendation]?
}

struct CampaignDetailInfo: Codable, Sendable {
    let campaignId: Int
    let campaignName: String
    let status: String
    let campaignType: String?
    let budgetAmount: Double?
    let bidStrategyType: String?
    let startDate: String?
    let optimizationScore: Double?
    let servingStatus: String?
    let advertisingChannelType: String?
    let targetRoas: Double?
}

struct CampaignDetailKPIs: Codable, Sendable {
    let totalSpend: Double
    let totalConversions: Double
    let totalClicks: Int
    let totalImpressions: Int
    let avgCtr: Double
    let avgCpc: Double
    let avgQualityScore: Double
    let conversionRate: Double
    let costPerConversion: Double
    let roas: Double
    let leadCount: Int
    let vobCount: Int
    let admissionCount: Int
    let admissionRate: Double
}

struct CampaignKeywordDetail: Codable, Sendable, Identifiable {
    let keywordText: String
    let matchType: String
    let qualityScore: Int?
    let impressions: Int
    let clicks: Int
    let ctr: Double
    let conversions: Double
    let costPerConversion: Double
    let status: String

    var id: String { keywordText + "|" + matchType }
}

struct CampaignMatchTypeMetrics: Codable, Sendable {
    let keywordCount: Int
    let totalConversions: Double
    let avgCtr: Double
    let avgCostPerConversion: Double
}

struct CampaignKeywordAnalysis: Codable, Sendable {
    let totalKeywords: Int
    let avgQualityScore: Double
    let topPerformers: [CampaignKeywordDetail]
    let lowQualityKeywords: [CampaignKeywordDetail]
    let qualityScoreDistribution: [String: Int]?
    let matchTypeBreakdown: [String: CampaignMatchTypeMetrics]?
}

struct CampaignAdGroupDetail: Codable, Sendable, Identifiable {
    let adGroupId: Int
    let adGroupName: String
    let status: String
    let impressions: Int
    let clicks: Int
    let ctr: Double
    let conversions: Double
    let cost: Double
    let costPerConversion: Double
    let roas: Double

    var id: Int { adGroupId }
}

struct CampaignAdGroupAnalysis: Codable, Sendable {
    let totalAdGroups: Int
    let topPerformers: [CampaignAdGroupDetail]
    let lowPerformers: [CampaignAdGroupDetail]
}

struct CampaignCallLocation: Codable, Sendable, Identifiable {
    let city: String
    let state: String
    let callCount: Int

    var id: String { city + state }
}

struct CampaignHourlyCall: Codable, Sendable, Identifiable {
    let hour: Int
    let callCount: Int
    let avgDuration: Double

    var id: Int { hour }
}

struct CampaignCallSummary: Codable, Sendable, Identifiable {
    let callId: Int
    let callDatetime: String
    let durationSeconds: Int
    let outcome: String?
    let callerGender: String?
    let callerAge: Int?
    let transcriptPreview: String?

    var id: Int { callId }
}

struct CampaignCallDemographics: Codable, Sendable {
    let ageDistribution: [String: Int]?
    let genderDistribution: [String: Int]?
    let topLocations: [CampaignCallLocation]?
}

struct CampaignCallAnalysis: Codable, Sendable {
    let totalCalls: Int
    let avgDurationSeconds: Double
    let outcomeBreakdown: [String: Int]?
    let demographics: CampaignCallDemographics?
    let hourlyDistribution: [CampaignHourlyCall]?
    let recentCalls: [CampaignCallSummary]?
}

struct CampaignLeadFunnel: Codable, Sendable {
    let impressions: Int
    let clicks: Int
    let leads: Int
    let vobVerified: Int
    let admissions: Int
    let impressionToClickRate: Double
    let clickToLeadRate: Double
    let leadToVobRate: Double
    let vobToAdmissionRate: Double
    let overallConversionRate: Double
}

struct CampaignDetailTimePoint: Codable, Sendable, Identifiable {
    let date: String
    let impressions: Int
    let clicks: Int
    let conversions: Double
    let cost: Double
    let cpc: Double
    let leads: Int
    let vob: Int
    let admissions: Int

    var id: String { date }

    var parsedDate: Date? {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.locale = Locale(identifier: "en_US_POSIX")
        return f.date(from: date)
    }
}

struct CampaignRecommendation: Codable, Sendable, Identifiable {
    let category: String
    let priority: String
    let title: String
    let description: String
    let expectedImpact: String
    let actionItems: [String]

    var id: String { category + "|" + title }
}

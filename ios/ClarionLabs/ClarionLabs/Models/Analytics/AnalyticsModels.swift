import Foundation

// MARK: - GET /analytics/kpis

struct AnalyticsKPIResponse: Codable, Sendable {
    let conversions: AnalyticsKPIData?
    let impressions: AnalyticsKPIData?
    let clicks: AnalyticsKPIData?
    let ctr: AnalyticsKPIData?
    let costPerConversion: AnalyticsKPIData?
    let roas: AnalyticsKPIData?
}

struct AnalyticsKPIData: Codable, Sendable {
    let value: Double?
    let delta: Double?
    let trend: [Double]?
}

// MARK: - GET /analytics/campaigns

struct AnalyticsCampaign: Codable, Sendable, Identifiable {
    let campaignId: Int?
    let campaignName: String?
    let status: String?
    let servingStatus: String?
    let advertisingChannelType: String?
    let biddingStrategyType: String?
    let dailyBudget: Double?
    let targetRoas: Double?
    let impressions: Int?
    let clicks: Int?
    let ctr: Double?
    let cost: Double?
    let conversions: Double?
    let costPerConversion: Double?
    let conversionRate: Double?
    let roas: Double?

    var id: Int { campaignId ?? 0 }

    var isEnabled: Bool {
        status?.uppercased() == "ENABLED"
    }
}

// MARK: - GET /analytics/timeseries

struct AnalyticsTimeSeriesPoint: Codable, Sendable, Identifiable {
    let date: String
    let clicks: Int?
    let cost: Double?
    let conversions: Double?
    let impressions: Int?

    var id: String { date }

    var parsedDate: Date? {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.date(from: date)
    }
}

// MARK: - GET /analytics/landing-pages

struct AnalyticsLandingPage: Codable, Sendable, Identifiable {
    let landingPageUrl: String?
    let displayUrl: String?
    let totalCalls: Int?
    let totalLeads: Int?
    let vobCount: Int?
    let admissionsCount: Int?
    let callToLeadRate: Double?
    let leadToVobRate: Double?
    let vobToAdmissionRate: Double?
    let avgTalkTimeSeconds: Double?
    let topSearchTerm: String?
    let estCost: Double?
    let estCostPerLead: Double?

    var id: String { landingPageUrl ?? UUID().uuidString }

    var shortUrl: String {
        guard let url = landingPageUrl else { return "--" }
        return url.replacingOccurrences(of: "https://", with: "")
            .replacingOccurrences(of: "http://", with: "")
            .components(separatedBy: "?").first ?? url
    }
}

// MARK: - GET /analytics/facilities

struct AnalyticsFacility: Codable, Sendable, Identifiable, Hashable {
    let name: String
    let campaignIds: [Int]

    var id: String { name }
}

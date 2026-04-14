import Foundation

struct CRMAnalyticsOverview: Codable, Sendable {
    let totalLeads: Int
    let vobVerifiedCount: Int
    let admittedCount: Int
    let vobRate: Double
    let admissionRate: Double
    let conversionRate: Double
    let leadsByStatus: [String: Int]?
    let leadsBySource: [String: Int]?
    let recentActivityCount: Int?
}

struct ConversionFunnel: Codable, Sendable {
    let totalLeads: Int
    let contacted: Int
    let vobVerified: Int
    let admitted: Int
    let conversionRates: FunnelRates?
}

struct FunnelRates: Codable, Sendable {
    let leadToContact: Double?
    let contactToVob: Double?
    let vobToAdmit: Double?
    let leadToAdmit: Double?
}

struct CampaignPerformanceSummary: Codable, Sendable, Identifiable {
    let campaignId: Int?
    let campaignName: String?
    let impressions: Int?
    let clicks: Int?
    let ctr: Double?
    let cost: Double?
    let conversions: Int?
    let roas: Double?

    var id: Int { campaignId ?? 0 }
}

// MARK: - Call Analytics

struct CallAnalytics: Codable, Sendable {
    let durationByCampaign: [CallDurationByCampaign]?
    let answerRateByHour: [CallAnswerRateByHour]?
    let durationAdmissionCorrelation: [CallDurationAdmissionCorrelation]?
}

struct CallDurationByCampaign: Codable, Sendable, Identifiable {
    let campaignId: Int?
    let campaignName: String?
    let avgDurationSeconds: Double?
    let totalCalls: Int?

    var id: Int { campaignId ?? 0 }
}

struct CallAnswerRateByHour: Codable, Sendable, Identifiable {
    let hour: Int?
    let totalCalls: Int?
    let answeredCalls: Int?
    let answerRate: Double?

    var id: Int { hour ?? 0 }
}

struct CallDurationAdmissionCorrelation: Codable, Sendable, Identifiable {
    let durationBucket: String?
    let totalCalls: Int?
    let admittedCount: Int?
    let admissionRate: Double?
    let avgDurationSeconds: Double?

    var id: String { durationBucket ?? UUID().uuidString }
}

// MARK: - Geographic Analytics

struct GeographicAnalytics: Codable, Sendable {
    let states: [StateAnalytics]?
    let topCities: [CityAnalytics]?
    let totalStates: Int?
    let totalCities: Int?
}

struct StateAnalytics: Codable, Sendable, Identifiable {
    let state: String?
    let stateName: String?
    let totalCalls: Int?
    let answeredCalls: Int?
    let answerRate: Double?
    let avgDurationSeconds: Double?
    let totalLeads: Int?
    let admittedCount: Int?
    let admissionRate: Double?

    var id: String { state ?? UUID().uuidString }
}

struct CityAnalytics: Codable, Sendable, Identifiable {
    let state: String?
    let city: String?
    let totalCalls: Int?
    let answeredCalls: Int?
    let avgDurationSeconds: Double?

    var id: String { "\(city ?? "")-\(state ?? "")" }
}

// MARK: - CTM First-Call Metrics

struct CTMFirstCallMetrics: Codable, Sendable {
    let totalLeadsAnalyzed: Int?
    let matchedToCtm: Int?
    let matchPercentage: Double?
    let avgResponseHours: Double?
    let medianResponseHours: Double?
    let minResponseHours: Double?
    let maxResponseHours: Double?
    let comparisonWithDatabase: [String: JSONValue]?
}

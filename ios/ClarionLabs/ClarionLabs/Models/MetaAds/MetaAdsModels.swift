import Foundation

// MARK: - Meta Ads KPIs

struct MetaKPIMetric: Codable, Sendable {
    let value: Double?
    let delta: Double?
    let trend: [Double]?
}

struct MetaAdsKPIs: Codable, Sendable {
    let spend: MetaKPIMetric?
    let leads: MetaKPIMetric?
    let cpl: MetaKPIMetric?
    let impressions: MetaKPIMetric?
    let clicks: MetaKPIMetric?
    let ctr: MetaKPIMetric?
    let reach: MetaKPIMetric?
    let frequency: MetaKPIMetric?
}

// MARK: - Meta Funnel

struct MetaAdsFunnel: Codable, Sendable {
    let impressions: Int?
    let clicks: Int?
    let landingPageViews: Int?
    let leads: Int?
    let vobVerified: Int?
    let admitted: Int?
}

// MARK: - Meta Campaign

struct MetaCampaign: Codable, Sendable, Identifiable {
    let campaignId: String?
    let campaignName: String?
    let status: String?
    let spend: Double?
    let leads: Int?
    let cpl: Double?
    let ctr: Double?
    let impressions: Int?
    let clicks: Int?

    var id: String { campaignId ?? UUID().uuidString }
}

// MARK: - Meta Ad

struct MetaAd: Codable, Sendable, Identifiable {
    let adId: String?
    let adName: String?
    let campaignName: String?
    let leads: Int?
    let cpl: Double?
    let spend: Double?
    let ctr: Double?
    let thumbnailUrl: String?
    let previewUrl: String?
    let mediaType: String?

    var id: String { adId ?? UUID().uuidString }
}

// MARK: - Meta Time Series

struct MetaTimeSeriesPoint: Codable, Sendable, Identifiable {
    let date: String?
    let leads: Int?
    let cpl: Double?
    let spend: Double?

    var id: String { date ?? UUID().uuidString }
}

// MARK: - Meta Account

struct MetaAccount: Codable, Sendable, Identifiable, Hashable {
    let accountId: String
    let name: String
    let currency: String?
    let campaignCount: Int?
    let totalSpend: Double?
    let totalLeads: Int?

    var id: String { accountId }
}

// MARK: - Campaign Pacing

struct MetaCampaignPacing: Codable, Sendable, Identifiable {
    let campaignId: String
    let campaignName: String
    let status: String
    let accountId: String
    let accountName: String?
    let budgetType: String
    let budgetAmount: Double
    let todaySpend: Double
    let pacingPct: Double
    let expectedPct: Double
    let deliveryRate: Double
    let pacingStatus: String
    let dataDate: String
    let dataLabel: String

    var id: String { campaignId }
}

// MARK: - Meta Demographics

/// Matches backend `DemographicPerformance` — used for age, gender, interest, location, platform
struct MetaDemographic: Codable, Sendable, Identifiable {
    let segment: String
    let leads: Int
    let spend: Double
    let cpl: Double
    let percentage: Double

    var id: String { segment }
}

struct MetaAgeGenderHeatmapEntry: Codable, Sendable, Identifiable {
    let ageGroup: String
    let maleCpl: Double
    let femaleCpl: Double

    var id: String { ageGroup }
}

struct MetaStatePerformance: Codable, Sendable, Identifiable {
    let stateCode: String
    let stateName: String
    let leads: Int
    let spend: Double
    let cpl: Double
    let impressions: Int
    let percentage: Double

    var id: String { stateCode }
}

struct MetaCityPerformance: Codable, Sendable, Identifiable {
    let cityName: String
    let state: String
    let stateCode: String
    let lat: Double
    let lng: Double
    let radius: Int?
    let leads: Int
    let spend: Double
    let cpl: Double
    let impressions: Int

    var id: String { "\(cityName)|\(stateCode)" }
}

struct MetaRadiusBand: Codable, Sendable, Identifiable {
    let band: String
    let bandMin: Int
    let cityCount: Int
    let leads: Int
    let spend: Double
    let cpl: Double
    let impressions: Int
    let percentage: Double

    var id: String { band }
}

// MARK: - Creative

struct MetaCTAPerformance: Codable, Sendable, Identifiable {
    let ctaType: String
    let leads: Int
    let cpl: Double
    let ctr: Double
    let usageCount: Int

    var id: String { ctaType }
}

struct MetaQualityRanking: Codable, Sendable, Identifiable {
    let ranking: String
    let adCount: Int
    let percentage: Double

    var id: String { ranking }
}

struct MetaDayOfWeekHeatmap: Codable, Sendable, Identifiable {
    let day: String
    let dow: Int
    let creativeType: String
    let spend: Double
    let leads: Int
    let cpl: Double

    var id: String { "\(dow)|\(creativeType)" }
}

struct MetaMediaImage: Codable, Sendable, Identifiable {
    let imageHash: String
    let url: String?
    let size: Int?
    let lastModified: String?

    var id: String { imageHash }
}

struct MetaMediaGalleryResponse: Codable, Sendable {
    let accountId: String
    let totalImages: Int
    let images: [MetaMediaImage]
}

struct MetaImageCreativeDetail: Codable, Sendable, Identifiable {
    let creativeId: String
    let name: String?
    let headline: String?
    let body: String?
    let ctaType: String?
    let linkUrl: String?

    var id: String { creativeId }
}

struct MetaImagePerfPerformance: Codable, Sendable {
    let spend: Double
    let impressions: Int
    let clicks: Int
    let leads: Int
    let cpl: Double
    let ctr: Double
}

struct MetaImagePerfAccountContext: Codable, Sendable {
    let totalSpend: Double
    let totalImpressions: Int
    let totalClicks: Int
    let totalLeads: Int
    let totalAds: Int
    let avgCpl: Double
    let avgCtr: Double
}

struct MetaImagePerfCreatives: Codable, Sendable {
    let count: Int
    let details: [MetaImageCreativeDetail]
}

struct MetaImagePerformance: Codable, Sendable {
    let imageHash: String
    let imageName: String?
    let imageUrl: String?
    let width: Int?
    let height: Int?
    let downloadedAt: String?
    let accountId: String
    let creatives: MetaImagePerfCreatives?
    let adsLinked: Int
    let performance: MetaImagePerfPerformance
    let hasDirectPerformance: Bool
    let linkMethod: String
    let accountContext: MetaImagePerfAccountContext?
    let accountImageCount: Int?
    let dataNote: String?
}

struct MetaDMA: Codable, Sendable, Identifiable {
    let dmaName: String
    let dmaCode: Int
    let cityCount: Int
    let leads: Int
    let spend: Double
    let cpl: Double
    let impressions: Int
    let percentage: Double
    let isEstimated: Bool

    var id: Int { dmaCode }
}

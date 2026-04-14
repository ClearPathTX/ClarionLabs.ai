import Foundation

// MARK: - GET /ctm-dashboard/kpis

struct CTMKPIs: Codable, Sendable {
    let totalCalls: Int?
    let answeredCalls: Int?
    let missedCalls: Int?
    let qualifiedCalls: Int?
    let uniqueCallers: Int?
    let answerRate: Double?
    let missRate: Double?
    let avgDurationSeconds: Double?
    let avgRingTimeSeconds: Double?
    let avgTalkTimeSeconds: Double?
    let dateRange: CTMDateRange?
}

struct CTMDateRange: Codable, Sendable {
    let start: String?
    let end: String?
}

// MARK: - GET /ctm-dashboard/volume-trend

struct CTMVolumeTrendPoint: Codable, Sendable, Identifiable {
    let date: String
    let total: Int?
    let answered: Int?
    let missed: Int?
    let avgDuration: Double?

    var id: String { date }

    var parsedDate: Date? {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.date(from: date)
    }
}

// MARK: - GET /ctm-dashboard/agents

struct CTMAgentPerformance: Codable, Sendable, Identifiable {
    let agentName: String?
    let totalCalls: Int?
    let avgDuration: Double?
    let avgTalkTime: Double?
    let avgLikelihood: Double?
    let totalRingTime: Int?
    let totalTalkTime: Int?
    let totalDuration: Int?
    let totalWaitTime: Int?
    let totalTime: Int?

    var id: String { agentName ?? UUID().uuidString }
}

// MARK: - GET /ctm-dashboard/calls

struct CTMCallsResponse: Codable, Sendable {
    let total: Int?
    let page: Int?
    let pageSize: Int?
    let totalPages: Int?
    let calls: [CTMCallRecord]?
}

struct CTMCallRecord: Codable, Sendable, Identifiable {
    let callId: String?
    let callDatetime: String?
    let callStatus: String?
    let callDurationSeconds: Int?
    let talkTime: Int?
    let ringTime: Int?
    let callOutcome: String?
    let agentName: String?
    let trackingSource: String?
    let trackingNumber: String?
    let keyword: String?
    let state: String?
    let isFirstCall: Bool?
    let likelihood: Double?
    let utmSource: String?
    let utmMedium: String?
    let utmCampaign: String?
    let source: String?
    let recordingUrl: String?

    var id: String { callId ?? UUID().uuidString }

    var formattedDuration: String {
        guard let s = callDurationSeconds else { return "--" }
        return String(format: "%d:%02d", s / 60, s % 60)
    }

    // Backend returns call_id as either Int or String depending on endpoint
    // (agent profile vs paginated calls). Decode both.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        if let s = try? c.decode(String.self, forKey: .callId) {
            callId = s
        } else if let i = try? c.decode(Int.self, forKey: .callId) {
            callId = String(i)
        } else {
            callId = nil
        }
        callDatetime = try c.decodeIfPresent(String.self, forKey: .callDatetime)
        callStatus = try c.decodeIfPresent(String.self, forKey: .callStatus)
        callDurationSeconds = try c.decodeIfPresent(Int.self, forKey: .callDurationSeconds)
        talkTime = try c.decodeIfPresent(Int.self, forKey: .talkTime)
        ringTime = try c.decodeIfPresent(Int.self, forKey: .ringTime)
        callOutcome = try c.decodeIfPresent(String.self, forKey: .callOutcome)
        agentName = try c.decodeIfPresent(String.self, forKey: .agentName)
        trackingSource = try c.decodeIfPresent(String.self, forKey: .trackingSource)
        trackingNumber = try c.decodeIfPresent(String.self, forKey: .trackingNumber)
        keyword = try c.decodeIfPresent(String.self, forKey: .keyword)
        state = try c.decodeIfPresent(String.self, forKey: .state)
        isFirstCall = try c.decodeIfPresent(Bool.self, forKey: .isFirstCall)
        likelihood = try c.decodeIfPresent(Double.self, forKey: .likelihood)
        utmSource = try c.decodeIfPresent(String.self, forKey: .utmSource)
        utmMedium = try c.decodeIfPresent(String.self, forKey: .utmMedium)
        utmCampaign = try c.decodeIfPresent(String.self, forKey: .utmCampaign)
        source = try c.decodeIfPresent(String.self, forKey: .source)
        recordingUrl = try c.decodeIfPresent(String.self, forKey: .recordingUrl)
    }
}

// MARK: - GET /ctm-dashboard/geo

struct CTMGeoState: Codable, Sendable, Identifiable {
    let state: String?
    let callCount: Int?
    let percentage: Double?
    let avgDuration: Double?

    var id: String { state ?? UUID().uuidString }
}

// MARK: - GET /ctm-dashboard/call-status

struct CTMCallStatusBreakdown: Codable, Sendable, Identifiable {
    let status: String?
    let count: Int?
    let avgDuration: Double?

    var id: String { status ?? UUID().uuidString }
}

// MARK: - GET /ctm-dashboard/top-keywords

struct CTMKeyword: Codable, Sendable, Identifiable {
    let keyword: String?
    let callCount: Int?
    let avgDuration: Double?

    var id: String { keyword ?? UUID().uuidString }
}

// MARK: - GET /ctm-dashboard/tracking-sources

struct CTMTrackingSource: Codable, Sendable, Identifiable {
    let trackingSource: String?
    let totalCalls: Int?
    let avgDuration: Double?
    let totalDuration: Int?
    let uniqueCallers: Int?

    var id: String { trackingSource ?? UUID().uuidString }

    // Agent profile's top_sources uses {"source", "call_count"}; the dedicated
    // /tracking-sources endpoint uses {"tracking_source", "total_calls"}.
    // Accept both.
    private enum K: String, CodingKey {
        case trackingSource = "tracking_source"
        case source
        case totalCalls = "total_calls"
        case callCount = "call_count"
        case avgDuration = "avg_duration"
        case totalDuration = "total_duration"
        case uniqueCallers = "unique_callers"
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: K.self)
        trackingSource = (try? c.decode(String.self, forKey: .trackingSource))
            ?? (try? c.decode(String.self, forKey: .source))
        totalCalls = (try? c.decode(Int.self, forKey: .totalCalls))
            ?? (try? c.decode(Int.self, forKey: .callCount))
        avgDuration = try? c.decode(Double.self, forKey: .avgDuration)
        totalDuration = try? c.decode(Int.self, forKey: .totalDuration)
        uniqueCallers = try? c.decode(Int.self, forKey: .uniqueCallers)
    }
}

// MARK: - GET /ctm-dashboard/tracking-numbers

struct CTMTrackingNumber: Codable, Sendable, Identifiable {
    let trackingNumber: String?
    let trackingSource: String?
    let totalCalls: Int?
    let avgDuration: Double?
    let uniqueCallers: Int?

    var id: String { (trackingNumber ?? "") + "|" + (trackingSource ?? "") }
}

// MARK: - GET /ctm-dashboard/attribution

struct CTMAttributionResponse: Codable, Sendable {
    let utm: [CTMAttributionRow]?
    let ga: [CTMAttributionRow]?
}

struct CTMAttributionRow: Codable, Sendable, Identifiable {
    let source: String?
    let medium: String?
    let campaign: String?
    let callCount: Int?
    let avgDuration: Double?

    var id: String { "\(source ?? "")|\(medium ?? "")|\(campaign ?? "")" }
}

// MARK: - GET /ctm-dashboard/first-call

struct CTMFirstCallAnalysis: Codable, Sendable {
    let firstCallCount: Int?
    let repeatCallCount: Int?
    let total: Int?
    let firstCallRate: Double?
    let firstCallAvgDuration: Double?
    let repeatCallAvgDuration: Double?
    let firstCallAvgLikelihood: Double?
    let repeatCallAvgLikelihood: Double?
}

// MARK: - GET /ctm-dashboard/likelihood

struct CTMLikelihoodBucket: Codable, Sendable, Identifiable {
    let range: String?
    let count: Int?

    var id: String { range ?? UUID().uuidString }
}

// MARK: - GET /ctm-dashboard/all (consolidated)

struct CTMAllResponse: Codable, Sendable {
    let kpis: CTMKPIs?
    let volumeTrend: [CTMVolumeTrendPoint]?
    let callStatus: [CTMCallStatusBreakdown]?
    let trackingSources: [CTMTrackingSource]?
    let trackingNumbers: [CTMTrackingNumber]?
    let topKeywords: [CTMKeyword]?
    let agents: [CTMAgentPerformance]?
    let geo: [CTMGeoState]?
    let attribution: CTMAttributionResponse?
    let firstCall: CTMFirstCallAnalysis?
    let likelihood: [CTMLikelihoodBucket]?
}

// MARK: - GET /ctm-dashboard/agents/{agent_name}

struct CTMAgentProfile: Codable, Sendable {
    let agentName: String?
    let kpis: CTMAgentProfileKPIs?
    let dailyTrend: [CTMVolumeTrendPoint]?
    let statusBreakdown: [CTMCallStatusBreakdown]?
    let outcomes: [CTMCallStatusBreakdown]?
    let topKeywords: [CTMKeyword]?
    let topSources: [CTMTrackingSource]?
    let geo: [CTMGeoState]?
    let hourlyHeatmap: [CTMHeatmapCell]?
    let hourlyDistribution: [CTMHourlyBucket]?
    let likelihoodDistribution: [CTMLikelihoodBucket]?
    let recentCalls: [CTMCallRecord]?
}

struct CTMAgentProfileKPIs: Codable, Sendable {
    let totalCalls: Int?
    let answeredCalls: Int?
    let missedCalls: Int?
    let qualifiedCalls: Int?
    let uniqueCallers: Int?
    let firstCalls: Int?
    let answerRate: Double?
    let missRate: Double?
    let qualificationRate: Double?
    let avgDurationSeconds: Double?
    let avgTalkTimeSeconds: Double?
    let avgRingTimeSeconds: Double?
    let avgLikelihood: Double?
    let totalDuration: Int?
    let totalTalkTime: Int?
    let totalRingTime: Int?
    let dateRange: CTMDateRange?
}

struct CTMHeatmapCell: Codable, Sendable, Identifiable {
    let dow: Int?   // 0=Sun … 6=Sat (backend sends this key directly)
    let hour: Int?
    let count: Int?

    var id: String { "\(dow ?? -1)|\(hour ?? -1)" }
}

struct CTMHourlyBucket: Codable, Sendable, Identifiable {
    let hour: Int?
    let count: Int?

    var id: Int { hour ?? -1 }
}

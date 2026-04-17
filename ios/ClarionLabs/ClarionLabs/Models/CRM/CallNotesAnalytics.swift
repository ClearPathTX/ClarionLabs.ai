import Foundation

// MARK: - Call Notes Analytics Response

struct CallNotesAnalyticsResponse: Codable, Sendable {
    let totalNotes: Int?
    let totalAdmitted: Int?
    let overallAdmissionRate: Double?
    let barriers: [CallNoteBarrier]?
    let patterns: [String: Int]?
    let trends: CallNoteTrends?
}

struct CallNoteBarrier: Codable, Sendable, Identifiable {
    let pattern: String
    let count: Int
    let admitted: Int?
    let admissionRate: Double?
    let severity: String?

    var id: String { pattern }

    var severityColor: String {
        switch severity?.uppercased() {
        case "CRITICAL": return "red"
        case "HIGH": return "orange"
        case "MEDIUM": return "yellow"
        default: return "gray"
        }
    }
}

struct CallNoteTrends: Codable, Sendable {
    let improving: [TrendItem]?
    let worsening: [TrendItem]?
    let new: [TrendNewItem]?
    let resolved: [TrendResolvedItem]?
}

struct TrendItem: Codable, Sendable, Identifiable {
    let pattern: String
    let currentRate: Double?
    let previousRate: Double?
    let delta: Double?
    let deltaPct: Double?

    var id: String { pattern }
}

struct TrendNewItem: Codable, Sendable, Identifiable {
    let pattern: String
    let currentRate: Double?
    let count: Int?

    var id: String { pattern }
}

struct TrendResolvedItem: Codable, Sendable, Identifiable {
    let pattern: String
    let previousRate: Double?

    var id: String { pattern }
}

// MARK: - Timeseries

struct CallNotesTimeseriesResponse: Codable, Sendable {
    let interval: String?
    let timeseries: [CallNotesTimePeriod]?
}

struct CallNotesTimePeriod: Codable, Sendable, Identifiable {
    let date: String
    let totalNotes: Int?
    let totalAdmitted: Int?
    let admissionRate: Double?
    let barriers: [CallNoteBarrier]?

    var id: String { date }
}

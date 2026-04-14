import Foundation

/// /synth-report/takeaways?report_type=... — pre-generated weekly by Clarion.
/// Returns null "takeaways" when nothing has been generated yet for this org/type.
struct SynthTakeawaysResponse: Codable, Sendable {
    let takeaways: SynthTakeaways?
}

struct SynthTakeaways: Codable, Sendable {
    let id: Int
    let generatedAt: String?
    let periodStart: String?
    let periodEnd: String?
    let reportType: String?
    let insights: [SynthInsight]?
    let recommendedActions: [SynthAction]?
}

struct SynthInsight: Codable, Sendable, Identifiable {
    let category: String?
    let title: String?
    let body: String?
    let severity: String?

    var id: String { (category ?? "") + "|" + (title ?? UUID().uuidString) }
}

struct SynthAction: Codable, Sendable, Identifiable {
    let priority: String?
    let action: String?
    let impact: String?
    let timeline: String?

    var id: String { (priority ?? "") + "|" + (action ?? UUID().uuidString) }
}

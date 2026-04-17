import Foundation

/// Saved view row from GET /synth-report/views.
/// `reportType` values (backend): google_ads, meta_ads, sf_leads, sf_opportunities.
struct SynthSavedView: Codable, Sendable, Identifiable {
    let id: Int
    let reportType: String
    let name: String
    let filters: SynthSavedFilters?
    let isDefault: Bool?
    let createdAt: String?
    let updatedAt: String?
}

/// Create payload for POST /synth-report/views.
struct SynthSavedViewCreate: Codable, Sendable {
    let reportType: String
    let name: String
    let filters: SynthSavedFilters
    let isDefault: Bool
}

/// Partial update — only non-nil fields are applied server-side.
struct SynthSavedViewUpdate: Codable, Sendable {
    var name: String?
    var filters: SynthSavedFilters?
    var isDefault: Bool?
}

/// Filter shape we persist. Backend stores as a free-form JSON blob —
/// we model the keys the iOS UI controls so users moving between web + iOS
/// see compatible names. Web reads `startDate`/`endDate`/`owner`/etc.
struct SynthSavedFilters: Codable, Sendable {
    /// Date range preset rawValue, e.g. "thirtyDays" or "custom".
    var preset: String?
    /// ISO date strings when preset == "custom".
    var startDate: String?
    var endDate: String?
    /// SF drill-down filters.
    var owner: String?
    var stage: String?
    var sourceGroup: String?
}

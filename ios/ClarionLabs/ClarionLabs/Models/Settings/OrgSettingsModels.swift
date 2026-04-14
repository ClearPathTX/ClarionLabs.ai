import Foundation

/// Wrapper for GET/PUT /saas/settings. Backend stores org.settings as a free-form JSON blob;
/// we model the keys the UI actually edits and encode/decode the rest as AnyCodable values.
struct OrgSettingsResponse: Codable, Sendable {
    let settings: OrgSettings
}

struct OrgSettings: Codable, Sendable {
    var facility: FacilitySettings?
    var preferences: PreferencesSettings?
    var organization: OrganizationMetaSettings?
}

struct FacilitySettings: Codable, Sendable {
    var npi: String?
    var taxonomy: String?
    var ein: String?
    var address1: String?
    var address2: String?
    var city: String?
    var state: String?
    var zip: String?
    var serviceCodes: [String]?
}

struct PreferencesSettings: Codable, Sendable {
    var defaultDateRangeDays: Int?
    var autoRefreshSeconds: Int?
    var exportFormat: String?
    var emailDigestEnabled: Bool?
}

struct OrganizationMetaSettings: Codable, Sendable {
    var timezone: String?
    var dataRetentionDays: Int?
    var brandingPrimaryColor: String?
}

/// Partial update payload for PUT /saas/settings — only non-nil keys are merged server-side.
struct OrgSettingsUpdate: Codable, Sendable {
    let settings: OrgSettings
}

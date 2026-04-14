import Foundation

struct OrgMember: Codable, Sendable, Identifiable {
    let id: String
    let userId: Int?
    let email: String?
    let name: String?
    let firstName: String?
    let lastName: String?
    let role: String?
    let status: String?
    let joinedAt: Date?

    var displayName: String {
        if let n = name, !n.isEmpty { return n }
        if let f = firstName, let l = lastName { return "\(f) \(l)" }
        return email ?? "Member"
    }
}

struct OrgInvitation: Codable, Sendable, Identifiable {
    let id: String
    let email: String
    let role: String?
    let status: String?
    let expiresAt: String?
    let createdAt: String?
    let invitedByName: String?

    /// Parse ISO 8601 strings to Date for display. Backend sends plain strings.
    private func parseISO(_ s: String) -> Date? {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = f.date(from: s) { return d }
        return ISO8601DateFormatter().date(from: s)
    }

    var expiresAtDate: Date? {
        expiresAt.flatMap(parseISO)
    }

    var createdAtDate: Date? {
        createdAt.flatMap(parseISO)
    }
}

struct ConnectionStatus: Codable, Sendable {
    let googleAds: ServiceConnection?
    let ga4: ServiceConnection?
    let salesforce: ServiceConnection?
    let metaAds: ServiceConnection?
    let ctm: ServiceConnection?
}

struct ServiceConnection: Codable, Sendable {
    let connected: Bool?
    let accountName: String?
    let lastSynced: Date?
    let error: String?

    var isConnected: Bool { connected ?? false }
}

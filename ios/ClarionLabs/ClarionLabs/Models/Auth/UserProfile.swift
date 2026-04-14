import Foundation

/// Response from GET /saas/profile — matches SaaSProfileResponse exactly
struct UserProfile: Codable, Sendable {
    let userId: String
    let email: String
    let companyName: String?
    let firstName: String?
    let lastName: String?
    let role: String?
    let isEmailVerified: Bool?
    let subscriptionTier: String?
    let subscriptionStatus: String?
    let trialEndsAt: Date?
    let trialDaysRemaining: Int?
    let isTrialExpired: Bool?
    let createdAt: Date?

    var id: String { userId }

    var displayName: String {
        if let first = firstName, let last = lastName, !first.isEmpty {
            return "\(first) \(last)"
        }
        return email
    }

    var initials: String {
        let parts = displayName.split(separator: " ")
        if parts.count >= 2 {
            return String(parts[0].prefix(1) + parts[1].prefix(1)).uppercased()
        }
        return String(displayName.prefix(2)).uppercased()
    }
}

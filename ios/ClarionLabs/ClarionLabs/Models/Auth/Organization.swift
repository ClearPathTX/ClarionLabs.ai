import Foundation

/// Organization membership from user profile
struct OrganizationMembership: Codable, Sendable, Identifiable, Hashable {
    let id: String
    let name: String
    let slug: String?
    let role: String?
    let subscriptionStatus: String?
    let trialEndsAt: Date?
    let isActive: Bool?

    var isTrialExpired: Bool {
        guard subscriptionStatus == "trialing", let trialEndsAt else { return false }
        return trialEndsAt < Date()
    }

    var trialDaysRemaining: Int? {
        guard subscriptionStatus == "trialing", let trialEndsAt else { return nil }
        let days = Calendar.current.dateComponents([.day], from: Date(), to: trialEndsAt).day ?? 0
        return max(0, days)
    }

    var displayStatus: String {
        switch subscriptionStatus {
        case "active": return "Active"
        case "trialing":
            if let days = trialDaysRemaining {
                return days > 0 ? "Trial (\(days) days left)" : "Trial Expired"
            }
            return "Trial"
        case "past_due": return "Past Due"
        case "canceled": return "Canceled"
        default: return subscriptionStatus?.capitalized ?? "Unknown"
        }
    }
}

/// Simplified org info for the org picker
struct OrganizationInfo: Codable, Sendable, Identifiable, Hashable {
    let id: String
    let name: String
    let slug: String?
}

import Foundation

/// Response from POST /saas/billing/customer-portal
struct PortalSessionResponse: Codable, Sendable {
    let portalUrl: String
}

/// Response from GET /saas/billing/subscription
struct SubscriptionStatus: Codable, Sendable {
    let subscriptionTier: String
    let subscriptionStatus: String
    let currentPeriodEnd: Date?
    let cancelAtPeriodEnd: Bool
    let stripeCustomerId: String?
    let stripeSubscriptionId: String?
}

/// Response element from GET /saas/billing/history
struct BillingEvent: Codable, Sendable, Identifiable {
    let id: String
    let eventType: String
    let amountCents: Int?
    let currency: String?
    let status: String?
    let createdAt: Date

    var amountDollars: String {
        guard let cents = amountCents else { return "—" }
        let dollars = Double(cents) / 100.0
        let code = (currency ?? "usd").uppercased()
        return String(format: "%@ %.2f", code, dollars)
    }
}

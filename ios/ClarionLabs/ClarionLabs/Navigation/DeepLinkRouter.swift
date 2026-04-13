import SwiftUI

/// Handles deep link routing from push notifications and URL schemes
struct DeepLinkRouter {
    /// Parse a push notification payload into a DeepLink
    static func parsePayload(_ userInfo: [AnyHashable: Any]) -> DeepLink? {
        guard let type = userInfo["type"] as? String else { return nil }

        switch type {
        case "notification":
            if let id = intValue(userInfo["notification_id"]) {
                return .notification(id: id)
            }
        case "lead":
            if let id = intValue(userInfo["lead_id"]) {
                return .lead(id: id)
            }
        case "sms_message":
            if let id = intValue(userInfo["lead_id"]) {
                return .conversation(leadId: id, channel: .sms)
            }
        case "messenger_message":
            if let id = intValue(userInfo["lead_id"]) {
                return .conversation(leadId: id, channel: .messenger)
            }
        case "eligibility_check":
            if let checkId = userInfo["check_id"] as? String, !checkId.isEmpty {
                return .eligibilityCheck(id: checkId)
            }
        default:
            break
        }

        return nil
    }

    /// Apply a deep link to the app state, selecting the right tab.
    /// Sets `deepLinkPending` so the target screen can consume it.
    @MainActor
    static func navigate(to deepLink: DeepLink, appState: AppState) {
        switch deepLink {
        case .notification:
            appState.selectedTab = .more
        case .lead:
            appState.selectedTab = .crm
        case .conversation:
            // Messaging lives under More for internal users; SaaS users have no
            // messaging surface, so routing to .more is a safe no-op for them.
            appState.selectedTab = .more
        case .eligibilityCheck:
            appState.selectedTab = .ben
        }

        appState.deepLinkPending = deepLink
    }

    /// APNs delivers numeric IDs as either `NSNumber` (unquoted JSON) or
    /// `String` (quoted JSON). Accept both.
    private static func intValue(_ any: Any?) -> Int? {
        if let n = any as? Int { return n }
        if let n = any as? NSNumber { return n.intValue }
        if let s = any as? String { return Int(s) }
        return nil
    }
}

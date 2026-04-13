import SwiftUI

/// Handles deep link routing from push notifications and URL schemes
struct DeepLinkRouter {
    /// Parse a push notification payload into a DeepLink
    static func parsePayload(_ userInfo: [AnyHashable: Any]) -> DeepLink? {
        guard let type = userInfo["type"] as? String else { return nil }

        switch type {
        case "notification":
            if let idString = userInfo["notification_id"] as? String,
               let id = Int(idString) {
                return .notification(id: id)
            }
        case "lead":
            if let idString = userInfo["lead_id"] as? String,
               let id = Int(idString) {
                return .lead(id: id)
            }
        case "sms_message":
            if let idString = userInfo["lead_id"] as? String,
               let id = Int(idString) {
                return .conversation(leadId: id, channel: .sms)
            }
        case "messenger_message":
            if let idString = userInfo["lead_id"] as? String,
               let id = Int(idString) {
                return .conversation(leadId: id, channel: .messenger)
            }
        case "eligibility_check":
            if let checkId = userInfo["check_id"] as? String {
                return .eligibilityCheck(id: checkId)
            }
        default:
            break
        }

        return nil
    }

    /// Apply a deep link to the app state, selecting the right tab
    @MainActor
    static func navigate(to deepLink: DeepLink, appState: AppState) {
        switch deepLink {
        case .notification:
            appState.selectedTab = .more
        case .lead:
            appState.selectedTab = .crm
        case .conversation(_, let channel):
            // Neither SaaS nor internal users have a top-level Messages tab;
            // messaging is reached via the More tab for internal users.
            appState.selectedTab = .more
            _ = channel // NavigationStack will handle the rest
        case .eligibilityCheck:
            appState.selectedTab = .ben
        }

        appState.deepLinkPending = deepLink
    }
}

import Foundation

struct AppNotification: Codable, Sendable, Identifiable {
    let id: Int
    let title: String?
    let message: String?
    let notificationType: String?
    let severity: String?
    var isRead: Bool?
    let relatedCampaignId: Int?
    let extraData: [String: JSONValue]?
    let createdAt: Date?
    let readAt: Date?

    var severityColor: String {
        switch severity {
        case "critical": return "red"
        case "warning": return "orange"
        case "error": return "red"
        default: return "blue"
        }
    }
}

struct NotificationStats: Codable, Sendable {
    let total: Int
    let unread: Int
    let byType: [String: Int]?
}

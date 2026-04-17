import Foundation

// MARK: - Conversation list

/// `GET /messenger/conversations` — matches backend `ConversationListResponse`.
struct SMSConversationListResponse: Codable, Sendable {
    let conversations: [SMSConversationSummary]
    let total: Int
}

/// Backend `ConversationSummary` — the conversation list row contains a nested
/// lead and (optionally) the last message so we can render a preview.
struct SMSConversationSummary: Codable, Sendable, Identifiable {
    let lead: SMSConversationLead
    let lastMessage: SMSMessage?
    let lastMessageAt: Date?
    let unreadCount: Int
    let totalMessages: Int
    let conversationStatus: String?

    var id: Int { lead.id }
}

/// Backend `ConversationLead` — a PowerDialerLead we have an SMS thread with.
struct SMSConversationLead: Codable, Sendable, Identifiable {
    let id: Int
    let fullName: String?
    let phoneNumber: String
    let facilityName: String?
    let dialerStatus: String?
    let createdAt: Date?
    let state: String?
    let platform: String?
    let campaignName: String?
    let adName: String?
    let formName: String?
}

// MARK: - Thread

/// `GET /messenger/conversations/{lead_id}/messages` — `MessageListResponse`.
struct SMSMessageListResponse: Codable, Sendable {
    let messages: [SMSMessage]
    let total: Int
}

/// Backend `MessageResponse` — a single SMS/iMessage within a thread.
struct SMSMessage: Codable, Sendable, Identifiable {
    let id: Int
    let leadId: Int
    let direction: String           // "inbound" | "outbound"
    let content: String
    let mediaUrl: String?
    let messageProvider: String?
    /// The Mac Mini device the backend routed this message to. Set at
    /// queue time by `messenger_api.send_message`.
    let macMiniDeviceId: Int?
    /// The phone number configured on that Mac Mini device. Set at queue
    /// time. If this is present but the recipient saw a different sender
    /// (e.g. an Apple ID email), the mismatch is on the Mac Mini side.
    let macMiniPhoneNumber: String?
    let status: String              // pending | sent | delivered | failed | received
    let errorMessage: String?
    let fromPhone: String?
    let toPhone: String?
    let isRead: Bool
    let createdAt: Date?
    let sentAt: Date?

    var isOutbound: Bool { direction == "outbound" }
    var isInbound: Bool { direction == "inbound" }
}

// MARK: - Stats

/// `GET /messenger/stats` — `MessengerStats`.
struct SMSStats: Codable, Sendable {
    let messagesSentToday: Int?
    let repliesReceivedToday: Int?
    let activeConversations: Int?
    let pendingReplies: Int?
}

// MARK: - Send response

/// `POST /messenger/conversations/{lead_id}/send` — `SendMessageResponse`.
struct SMSSendResult: Codable, Sendable {
    let success: Bool
    let message: SMSMessage?
    let error: String?
}

import Foundation

struct DMConversation: Codable, Sendable, Identifiable {
    let id: Int
    let userId: Int?
    let userName: String?
    let lastMessage: String?
    let lastMessageAt: Date?
    let unreadCount: Int?
}

struct DirectMessageResponse: Codable, Sendable, Identifiable {
    let id: Int
    let senderId: Int?
    let senderName: String?
    let recipientId: Int?
    let recipientName: String?
    let content: String?
    let createdAt: Date?
    let readAt: Date?
    let isMine: Bool?
}

struct ChatRoom: Codable, Sendable, Identifiable {
    let id: Int
    let name: String?
    let description: String?
    let isPrivate: Bool?
    let createdAt: Date?
    let memberCount: Int?
    let unreadCount: Int?
    let lastMessageAt: Date?
}

struct ChatRoomDetail: Codable, Sendable, Identifiable {
    let id: Int
    let name: String?
    let description: String?
    let isPrivate: Bool?
    let members: [ChatRoomMember]?
    let createdAt: Date?
}

struct ChatRoomMember: Codable, Sendable, Identifiable {
    let id: Int
    let userId: Int?
    let userName: String?
    let role: String?
    let joinedAt: Date?
}

struct ChatRoomMessage: Codable, Sendable, Identifiable {
    let id: Int
    let senderId: Int?
    let senderName: String?
    let content: String?
    let createdAt: Date?
}

struct UnreadCounts: Codable, Sendable {
    let directMessages: Int
    let sharedConversations: Int
    let roomMessages: Int
    let total: Int
}

struct UserBrief: Codable, Sendable, Identifiable {
    let id: Int
    let email: String?
    let fullName: String?
}

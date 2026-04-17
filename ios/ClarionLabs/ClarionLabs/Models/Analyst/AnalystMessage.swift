import Foundation

/// Represents a single message in the AI Analyst chat
struct AnalystMessage: Identifiable, Sendable {
    let id = UUID()
    let kind: MessageKind
    let timestamp: Date

    init(kind: MessageKind, timestamp: Date = Date()) {
        self.kind = kind
        self.timestamp = timestamp
    }

    enum MessageKind: Sendable {
        case user(text: String)
        case assistant(text: String)
        case toolCall(name: String, status: ToolStatus)
        case dataSummary(platforms: [String], dateRange: String?)
        case error(message: String)
    }

    enum ToolStatus: Sendable {
        case executing
        case done
    }
}

/// Request body for POST /analyst/chat/stream
struct AnalystChatRequest: Codable, Sendable {
    let message: String
    let conversationHistory: [[String: String]]?
    let conversationId: Int?
}

import Foundation

struct CallListItem: Codable, Sendable, Identifiable {
    let callId: Int
    let gclid: String?
    let callerPhone: String?
    let callDatetime: Date?
    let callDurationSeconds: Int?
    let callOutcome: String?
    let callerAge: String?
    let callerGender: String?
    let city: String?
    let state: String?
    let campaignId: Int?

    var id: Int { callId }

    var formattedDuration: String {
        guard let seconds = callDurationSeconds else { return "--" }
        let minutes = seconds / 60
        let secs = seconds % 60
        return String(format: "%d:%02d", minutes, secs)
    }
}

struct CallDetail: Codable, Sendable, Identifiable {
    let callId: Int
    let gclid: String?
    let callerPhone: String?
    let callDatetime: Date?
    let callDurationSeconds: Int?
    let transcript: String?
    let callOutcome: String?
    let callerAge: String?
    let callerGender: String?
    let city: String?
    let state: String?
    let zipCode: String?
    let campaignId: Int?
    let adGroupId: Int?
    let keyword: String?
    let landingPageUrl: String?

    var id: Int { callId }
}

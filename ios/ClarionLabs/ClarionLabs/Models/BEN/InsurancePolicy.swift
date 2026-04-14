import Foundation

struct InsurancePolicyResponse: Codable, Sendable, Identifiable {
    let id: String
    let patientId: String?
    let payerId: String?
    let payerName: String?
    let memberId: String?
    let groupNumber: String?
    let planName: String?
    let planType: String?
    let subscriberRelationship: String?
    let subscriberFirstName: String?
    let subscriberLastName: String?
    let subscriberDob: String?
    let policyStartDate: String?
    let policyEndDate: String?
    let isPrimary: Bool?
    let createdAt: Date?
}

struct PolicyCreateRequest: Codable, Sendable {
    var patientId: String
    var payerId: String?
    var payerName: String?
    var memberId: String
    var groupNumber: String?
    var planName: String?
    var planType: String?
    var subscriberRelationship: String?
    var subscriberFirstName: String?
    var subscriberLastName: String?
    var subscriberDob: String?
    var policyStartDate: String?
    var policyEndDate: String?
    var isPrimary: Bool?
}

struct PolicyUpdateRequest: Codable, Sendable {
    var payerName: String?
    var memberId: String?
    var groupNumber: String?
    var planName: String?
    var planType: String?
}

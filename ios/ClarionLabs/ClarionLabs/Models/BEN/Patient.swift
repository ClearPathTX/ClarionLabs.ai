import Foundation

struct PatientResponse: Codable, Sendable, Identifiable {
    let id: String
    let firstName: String?
    let lastName: String?
    let dateOfBirth: String?
    let gender: String?
    let ssnLastFour: String?
    let phone: String?
    let email: String?
    let addressLine1: String?
    let addressLine2: String?
    let city: String?
    let state: String?
    let zipCode: String?
    let leadId: Int?
    let organizationId: String?
    let createdAt: Date?
    let updatedAt: Date?

    var fullName: String {
        [firstName, lastName].compactMap { $0 }.joined(separator: " ")
    }
}

struct PatientWithPolicies: Codable, Sendable, Identifiable {
    let id: String
    let firstName: String?
    let lastName: String?
    let dateOfBirth: String?
    let gender: String?
    let phone: String?
    let email: String?
    let city: String?
    let state: String?
    let zipCode: String?
    let policies: [InsurancePolicyResponse]?
    let recentChecks: [EligibilityCheckSummary]?

    var fullName: String {
        [firstName, lastName].compactMap { $0 }.joined(separator: " ")
    }
}

struct PatientCreateRequest: Codable, Sendable {
    var firstName: String
    var lastName: String
    var dateOfBirth: String
    var gender: String?
    var ssnLastFour: String?
    var phone: String?
    var email: String?
    var addressLine1: String?
    var addressLine2: String?
    var city: String?
    var state: String?
    var zipCode: String?
    var leadId: Int?
}

struct PatientUpdateRequest: Codable, Sendable {
    var firstName: String?
    var lastName: String?
    var dateOfBirth: String?
    var gender: String?
    var phone: String?
    var email: String?
    var addressLine1: String?
    var city: String?
    var state: String?
    var zipCode: String?
}

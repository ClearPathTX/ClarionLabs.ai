import Foundation

struct EligibilityCheckRequest: Codable, Sendable {
    let patientId: String
    let policyId: String
    let serviceTypeCodes: [String]?
    let dateOfService: String?
    let diagnosisCodes: [String]?
    let procedureCodes: [String]?
}

struct EligibilityCheckResponse: Codable, Sendable, Identifiable {
    let id: String
    let patientId: String?
    let policyId: String?
    let payerName: String?
    let payerId: String?
    let status: String?
    let isActive: Bool?
    let coverageStatus: String?
    let planName: String?
    let planType: String?
    let planBeginDate: String?
    let planEndDate: String?
    let groupNumber: String?
    let subscriberName: String?
    let indDeductibleTotal: Double?
    let indDeductibleMet: Double?
    let indDeductibleRemaining: Double?
    let indOopMax: Double?
    let indOopMet: Double?
    let indOopRemaining: Double?
    let copayAmount: Double?
    let coinsurancePercent: Double?
    let mhCopay: Double?
    let mhCoinsurancePercent: Double?
    let mhInpatientDaysRemaining: Int?
    let mhOutpatientVisitsRemaining: Int?
    let saCopay: Double?
    let saCoinsurancePercent: Double?
    let saInpatientDaysRemaining: Int?
    let saDetoxDaysRemaining: Int?
    let payerContactInfo: String?
    let errorMessage: String?
    let createdAt: Date?
    let responseReceivedAt: Date?
}

struct EligibilityCheckSummary: Codable, Sendable, Identifiable {
    let id: String
    let payerName: String?
    let status: String?
    let isActive: Bool?
    let coverageStatus: String?
    let createdAt: Date?
}

struct SmartVerifyRequest: Codable, Sendable {
    var firstName: String
    var lastName: String
    var dateOfBirth: String
    var memberId: String
    var gender: String?
    var subscriberRelationship: String?
    var payerStediId: String?
    var payerName: String?
    var state: String?
    var patientId: String?
    var policyId: String?
    var providerNpi: String?
    var providerName: String?
}

struct SmartVerifyResponse: Codable, Sendable {
    let status: String?
    let identificationMethod: String?
    let payerName: String?
    let payerStediId: String?
    let confidence: Int?
    let checkId: String?
    let isActive: Bool?
    let coverageStatus: String?
    let planName: String?
    let planType: String?
    let planBeginDate: String?
    let planEndDate: String?
    let indDeductibleTotal: Double?
    let indDeductibleRemaining: Double?
    let indOopMax: Double?
    let indOopRemaining: Double?
    let copayAmount: Double?
    let mhCopay: Double?
    let mhInpatientDaysRemaining: Int?
    let mhOutpatientVisitsRemaining: Int?
    let saCopay: Double?
    let saInpatientDaysRemaining: Int?
    let saDetoxDaysRemaining: Int?
    let payerPhone: String?
    let priorAuthRequired: Bool?
    let errorMessage: String?
}

struct Payer: Codable, Sendable, Identifiable {
    let id: String
    let name: String?
    let payerId: String?
    let stediId: String?
    let portalUrl: String?
    let phone: String?
}

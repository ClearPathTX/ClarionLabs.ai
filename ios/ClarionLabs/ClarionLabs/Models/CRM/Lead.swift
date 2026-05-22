import Foundation

// MARK: - Lead List Response

struct LeadsListResponse: Codable, Sendable {
    let leads: [LeadListItem]
    let total: Int
    let page: Int
    let pageSize: Int
    let totalPages: Int
}

// MARK: - Lead List Item (compact for list view)

struct LeadListItem: Codable, Sendable, Identifiable {
    let id: Int
    let leadId: String?
    var status: String?
    let campaignName: String?
    let campaignId: Int?
    let adGroupName: String?
    let leadSource: String?
    let leadCreatedAt: Date?
    let lastContactedAt: Date?
    let vobVerified: Bool?
    let admitted: Bool?
    let contactName: String?
    let contactPhone: String?
    let leadScore: Double?
    let facilityName: String?
    let completenessScore: Double?
    let assignedToUserId: Int?
    let nextFollowUpAt: Date?
    let isManualEntry: Bool?
    let leadStatusFlag: String?
    let disposition: String?
    let isHotlist: Bool?
    let lastActivityAt: Date?
    let isDeleted: Bool?
    let deletedAt: Date?

    var displayName: String {
        contactName ?? leadId ?? "Lead #\(id)"
    }

    var statusColor: String {
        switch status?.lowercased() {
        case "new": return "blue"
        case "contacted": return "cyan"
        case "vob": return "purple"
        case "qualified": return "amber"
        case "admitted": return "green"
        case "lost": return "red"
        default: return "gray"
        }
    }
}

// MARK: - Lead Detail (full info)

struct LeadDetail: Codable, Sendable, Identifiable {
    let id: Int
    let leadId: String?
    let gclid: String?
    let status: String?
    let campaignName: String?
    let campaignId: Int?
    let adGroupName: String?
    let leadSource: String?
    let leadCreatedAt: Date?
    let lastContactedAt: Date?
    let vobVerified: Bool?
    let admitted: Bool?
    let contactName: String?
    let contactPhone: String?
    let contactEmail: String?
    let contactAddress: String?
    let contactCity: String?
    let contactState: String?
    let contactZip: String?
    let notes: String?
    let leadScore: Double?
    let facilityName: String?
    let completenessScore: Double?
    let isHotlist: Bool?
    let isForm: Bool?
    let formName: String?
    let emailOptIn: Bool?
    let assignedToUserId: Int?
    let nextFollowUpAt: Date?
    let isManualEntry: Bool?
    let leadStatusFlag: String?
    let disposition: String?
    let rate: Double?
    let hotlistNote: String?
    let referredBy: String?
    let referralSource: String?
    let callNote: String?

    // Patient info
    let patientName: String?
    let patientDob: String?
    let patientGender: String?
    let patientAge: Int?

    // Insurance
    let insuranceCompany: String?
    let insurancePolicyNumber: String?
    let insuranceGroupNumber: String?
    let insuranceMemberId: String?
    let subscriberName: String?
    let subscriberRelationship: String?

    // Emergency contact
    let emergencyContactName: String?
    let emergencyContactPhone: String?
    let emergencyContactRelationship: String?

    // Clinical
    let substanceOfAbuse: String?
    let treatmentHistory: String?
    let medicalConditions: String?
    let mentalHealthDiagnosis: String?
    let currentMedications: String?
    let levelOfCare: String?

    // Extended clinical (Salesforce parity)
    let substanceUsage: String?
    let priorTreatment: String?
    let medicalIssues: String?
    let psychIssues: String?
    let currentLegalIssues: String?

    // Extended patient info
    let callerIsPatient: Bool?
    let patientEmailOptIn: Bool?

    // Extended insurance
    let verifyTxLink: String?
    let insuranceName: String?
    let insurancePicklist: String?
    let policyNumber: String?
    let groupId: String?
    let primarySubscriber: String?
    let subscriberDob: String?
    let subscriberEmployer: String?
    let assessmentStatus: String?

    // Per-facility VOB + admit alerts (multi-org JSONB)
    let facilityVobFlags: [String: Bool]?
    let facilityAdmitAlerts: [String: Bool]?

    // Financials
    let deductible: Double?
    let deductibleMet: Double?
    let deductibleRemaining: Double?
    let coinsurancePercent: Double?
    let copay: Double?
    let outOfPocketMax: Double?
    let oopMet: Double?
    let oopRemaining: Double?
    let fundsCollected: Double?
    let financialNotes: String?

    // Travel
    let travelType: String?
    let airportLocation: String?
    let departureDatetime: Date?
    let arrivalDatetime: Date?
    let airlineFlight: String?
    let flightRoute: String?
    let appearanceDescription: String?
    let travelNotes: String?
    let flightCost: Double?
    let airlineName: String?
    let flightNumber: String?
    let flightConfirmation: String?
    let arrivalCityState: String?
    let departureCityState: String?

    // Admit alert
    let firstNameLastInitial: String?
    let projectedAdmitDatetime: Date?
    let projectedDischargePlan: String?
    let discussedTreatmentPlan: String?
    let howPtRemainingInsured: String?
    let needsFmlaCobra: String?
    let specialNotes: String?

    // Extended emergency contacts (EC1 + EC2 with email)
    let ec1Name: String?
    let ec1Phone: String?
    let ec1Email: String?
    let ec1Relationship: String?
    let ec2Name: String?
    let ec2Phone: String?
    let ec2Email: String?
    let ec2Relationship: String?

    // Marketing / UTM tracking
    let marketingPhone: String?
    let conversionTime: Date?
    let utmSource: String?
    let utmMedium: String?
    let utmCampaign: String?
    let utmTerm: String?
    let utmContent: String?
    let campid: String?
    let adgid: String?

    // Click IDs
    let gbraid: String?
    let wbraid: String?
    let facebookLeadId: String?
    let facebookClickId: String?

    // Call tracking
    let missedCall: Bool?
    let lastMissedCallDatetime: Date?
    let landingUrlCtm: String?
    let metaChatUrl: String?
    let ctmCallId: String?

    // Lead scoring breakdown
    let scoreBreakdown: [String: Double]?

    // Business development
    let reasonForReferOut: String?
    let referredTo: String?
    let facilityBuckets: String?
    let didPtAdmit: Bool?

    // Soft delete
    let isDeleted: Bool?
    let deletedAt: Date?

    let createdAt: Date?
    let updatedAt: Date?

    var displayName: String {
        contactName ?? leadId ?? "Lead #\(id)"
    }
}

// MARK: - Lead Create Request

struct LeadCreateRequest: Codable, Sendable {
    var leadSource: String?
    var campaignId: Int?
    var campaignName: String?
    var status: String?
    var contactName: String?
    var contactPhone: String?
    var contactEmail: String?
    var contactAddress: String?
    var contactCity: String?
    var contactState: String?
    var contactZip: String?
    var notes: String?
    var facilityName: String?
    var isHotlist: Bool?
    var isForm: Bool?
    var formName: String?
    var emailOptIn: Bool?
    var disposition: String?
    var leadStatusFlag: String?
}

// MARK: - Meta Lead

struct MetaLeadsListResponse: Codable, Sendable {
    let leads: [MetaLead]?
    let items: [MetaLead]?
    let total: Int
    let page: Int?
    let pageSize: Int?
    let totalPages: Int?

    var allLeads: [MetaLead] { leads ?? items ?? [] }

    // Backend returns a bare array (List[PowerDialerLeadResponse]) — decode that form too
    init(from decoder: Decoder) throws {
        // Try bare array first
        if var container = try? decoder.unkeyedContainer() {
            var decoded: [MetaLead] = []
            while !container.isAtEnd {
                if let lead = try? container.decode(MetaLead.self) {
                    decoded.append(lead)
                }
            }
            self.items = decoded
            self.leads = nil
            self.total = decoded.count
            self.page = 1
            self.pageSize = decoded.count
            self.totalPages = 1
            return
        }
        // Fallback: keyed container (object with leads/items/total)
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.leads = try container.decodeIfPresent([MetaLead].self, forKey: .leads)
        self.items = try container.decodeIfPresent([MetaLead].self, forKey: .items)
        self.total = try container.decodeIfPresent(Int.self, forKey: .total) ?? 0
        self.page = try container.decodeIfPresent(Int.self, forKey: .page)
        self.pageSize = try container.decodeIfPresent(Int.self, forKey: .pageSize)
        self.totalPages = try container.decodeIfPresent(Int.self, forKey: .totalPages)
    }

    private enum CodingKeys: String, CodingKey {
        case leads, items, total, page, pageSize, totalPages
    }
}

struct MetaLead: Codable, Sendable, Identifiable {
    let id: Int
    let metaLeadId: String?
    let formId: String?
    let adId: String?
    let adsetId: String?
    let campaignId: String?
    let adName: String?
    let adsetName: String?
    let campaignName: String?
    let formName: String?
    let fullName: String?
    let phoneNumber: String?
    let state: String?
    let createdTime: Date?
    let platform: String?
    let facilityName: String?
    let dialerStatus: String?
    let createdAt: Date?
    let updatedAt: Date?

    // CRM enhancement fields
    let vobVerified: Bool?
    let admitted: Bool?
    let notes: String?
    let callNote: String?
    let hotlistNote: String?
    let rate: Double?
    let disposition: String?

    // Patient info
    let callerIsPatient: Bool?
    let patientName: String?
    let patientEmail: String?
    let patientGender: String?
    let patientDob: String?
    let patientAge: Int?
    let substanceUsage: String?
    let priorTreatment: String?

    // Address
    let contactAddress: String?
    let contactCity: String?
    let contactState: String?
    let contactZip: String?

    // Insurance
    let insuranceName: String?
    let policyNumber: String?
    let groupId: String?
    let primarySubscriber: String?
    let subscriberDob: String?
    let subscriberEmployer: String?
    let deductible: Double?
    let deductibleMet: Double?
    let deductibleRemaining: Double?
    let outOfPocketMax: Double?
    let oopMet: Double?
    let oopRemaining: Double?
    let copay: Double?
    let coinsurancePercent: Double?

    // Medical/Clinical
    let medicalIssues: String?
    let psychIssues: String?
    let currentMedications: String?
    let currentLegalIssues: String?

    // Treatment / Admit Alert
    let firstNameLastInitial: String?
    let projectedAdmitDatetime: Date?
    let projectedDischargePlan: String?
    let discussedTreatmentPlan: String?
    let howPtRemainingInsured: String?
    let needsFmlaCobra: String?
    let specialNotes: String?

    // Financial
    let fundsCollected: Double?
    let financialNotes: String?

    // Emergency contacts
    let ec1Name: String?
    let ec1Phone: String?
    let ec1Email: String?
    let ec1Relationship: String?
    let ec2Name: String?
    let ec2Phone: String?
    let ec2Email: String?
    let ec2Relationship: String?

    // Raw form responses from Meta Lead Ads form
    let formResponses: [String: JSONValue]?

    // Per-facility VOB flags (scattered boolean columns, 15 facilities)
    let liveVobMapleMoon: Bool?
    let liveVobMomentous: Bool?
    let liveVobQuest2recovery: Bool?
    let liveVobSparkToRecovery: Bool?
    let liveVobSimonds: Bool?
    let liveVobQuestBh: Bool?
    let liveVobForwardRecovery: Bool?
    let liveVobNewBeginnings: Bool?
    let liveVobBrightMission: Bool?
    let liveVobGoldenRoad: Bool?
    let liveVobNectar: Bool?
    let liveVobPathways: Bool?
    let liveVobWellnessHaven: Bool?
    let liveVobFlagler: Bool?
    let liveVobPrism: Bool?

    // Per-facility Admit Alert flags (scattered boolean columns, 17 facilities)
    let admitAlertMapleMoon: Bool?
    let admitAlertMomentous: Bool?
    let admitAlertQuest2recovery: Bool?
    let admitAlertSparkToRecovery: Bool?
    let admitAlertSimonds: Bool?
    let admitAlertQuestBh: Bool?
    let admitAlertForwardRecovery: Bool?
    let admitAlertNewBeginnings: Bool?
    let admitAlertBrightMission: Bool?
    let admitAlertGoldenRoad: Bool?
    let admitAlertNectar: Bool?
    let admitAlertPathways: Bool?
    let admitAlertWellnessHaven: Bool?
    let admitAlertFlagler: Bool?
    let admitAlertPrism: Bool?
    let admitAlertWestHollywood: Bool?
    let admitAlertMindfree: Bool?

    var displayName: String {
        fullName ?? "Meta Lead #\(id)"
    }

    // MARK: - Facility flag lookups

    func liveVob(_ facilityKey: String) -> Bool {
        switch facilityKey {
        case "maple_moon": return liveVobMapleMoon ?? false
        case "momentous": return liveVobMomentous ?? false
        case "quest2recovery": return liveVobQuest2recovery ?? false
        case "spark_to_recovery": return liveVobSparkToRecovery ?? false
        case "simonds": return liveVobSimonds ?? false
        case "quest_bh": return liveVobQuestBh ?? false
        case "forward_recovery": return liveVobForwardRecovery ?? false
        case "new_beginnings": return liveVobNewBeginnings ?? false
        case "bright_mission": return liveVobBrightMission ?? false
        case "golden_road": return liveVobGoldenRoad ?? false
        case "nectar": return liveVobNectar ?? false
        case "pathways": return liveVobPathways ?? false
        case "wellness_haven": return liveVobWellnessHaven ?? false
        case "flagler": return liveVobFlagler ?? false
        case "prism": return liveVobPrism ?? false
        default: return false
        }
    }

    func admitAlert(_ facilityKey: String) -> Bool {
        switch facilityKey {
        case "maple_moon": return admitAlertMapleMoon ?? false
        case "momentous": return admitAlertMomentous ?? false
        case "quest2recovery": return admitAlertQuest2recovery ?? false
        case "spark_to_recovery": return admitAlertSparkToRecovery ?? false
        case "simonds": return admitAlertSimonds ?? false
        case "quest_bh": return admitAlertQuestBh ?? false
        case "forward_recovery": return admitAlertForwardRecovery ?? false
        case "new_beginnings": return admitAlertNewBeginnings ?? false
        case "bright_mission": return admitAlertBrightMission ?? false
        case "golden_road": return admitAlertGoldenRoad ?? false
        case "nectar": return admitAlertNectar ?? false
        case "pathways": return admitAlertPathways ?? false
        case "wellness_haven": return admitAlertWellnessHaven ?? false
        case "flagler": return admitAlertFlagler ?? false
        case "prism": return admitAlertPrism ?? false
        case "west_hollywood": return admitAlertWestHollywood ?? false
        case "mindfree": return admitAlertMindfree ?? false
        default: return false
        }
    }

    static let vobFacilities: [(key: String, label: String)] = [
        ("maple_moon", "Maple Moon"),
        ("momentous", "Momentous Recovery Group"),
        ("quest2recovery", "Quest2Recovery"),
        ("spark_to_recovery", "Spark To Recovery"),
        ("simonds", "Simonds Recovery Centers"),
        ("quest_bh", "Quest BH"),
        ("forward_recovery", "Forward Recovery"),
        ("new_beginnings", "New Beginnings"),
        ("bright_mission", "Bright Mission Recovery"),
        ("golden_road", "Golden Road Recovery"),
        ("nectar", "Nectar Recovery"),
        ("pathways", "Pathways Recovery Center"),
        ("wellness_haven", "Wellness Haven Recovery"),
        ("flagler", "Flagler Health & Wellness"),
        ("prism", "PRISM"),
    ]

    static let admitAlertFacilities: [(key: String, label: String)] = vobFacilities + [
        ("west_hollywood", "West Hollywood ATC"),
        ("mindfree", "Mindfree Therapy Center"),
    ]

    var statusColor: String {
        switch dialerStatus?.lowercased() {
        case "new": return "blue"
        case "in_progress": return "cyan"
        case "attempted": return "amber"
        case "connected": return "purple"
        case "qualified": return "green"
        case "not_qualified": return "red"
        case "callback": return "orange"
        case "do_not_call": return "gray"
        default: return "gray"
        }
    }
}

struct MetaLeadStats: Codable, Sendable {
    let total: Int
    let byStatus: [String: Int]?
    let byFacility: [String: Int]?
    let today: Int?
}

// MARK: - BEN Eligibility (per-lead)

struct LeadBenEligibility: Codable, Sendable {
    let hasEligibility: Bool
    let patientId: String?
    let patientName: String?
    let latestCheckId: String?
    let latestCheckDate: String?
    let isActive: Bool?
    let coverageStatus: String?
    let payerName: String?
    let planName: String?
    let planType: String?
    let memberId: String?
    let groupNumber: String?
    let indDeductibleTotal: Double?
    let indDeductibleRemaining: Double?
    let indOopMax: Double?
    let indOopRemaining: Double?
    let copayAmount: Double?
    let coinsurancePercent: Double?
    let mhCopay: Double?
    let mhCoinsurancePercent: Double?
    let mhInpatientDaysRemaining: Int?
    let saCopay: Double?
    let saCoinsurancePercent: Double?
    let saDetoxDaysRemaining: Int?
    let residentialDaysRemaining: Int?
    let priorAuthRequired: Bool?
    let priorAuthPhone: String?
    let payerContactInfo: String?
    let payerNotes: String?
    let totalChecks: Int
}

// MARK: - Run VOB Check

struct RunVobCheckRequest: Codable, Sendable {
    let firstName: String
    let lastName: String
    let dateOfBirth: String       // YYYY-MM-DD
    let gender: String?           // M, F, U
    let payerId: String           // Stedi payer ID
    let payerName: String
    let memberId: String
    let groupNumber: String       // required by backend Pydantic schema
    let subscriberFirstName: String?
    let subscriberLastName: String?
    let subscriberDob: String?
    let subscriberRelationship: String?  // self, spouse, child, other
}

struct RunVobCheckResponse: Codable, Sendable {
    let success: Bool
    let patientId: String
    let checkId: String
    let isActive: Bool?
    let coverageStatus: String?
    let payerName: String?
    let planName: String?
    let indDeductibleRemaining: Double?
    let indOopRemaining: Double?
    let copayAmount: Double?
    let coinsurancePercent: Double?
    let priorAuthRequired: Bool?
    let errorMessage: String?
}

// MARK: - Notes

struct NotesListResponse: Codable, Sendable {
    let notes: [NoteResponse]
    let total: Int
    let hasMore: Bool?
}

struct NoteResponse: Codable, Sendable, Identifiable {
    let id: String
    let leadId: Int?
    let userId: Int?
    let userName: String?
    let userEmail: String?
    let content: String
    let noteType: String?
    let isPinned: Bool?
    let parentNoteId: String?
    let metadataJson: [String: JSONValue]?
    let createdAt: Date?
    let updatedAt: Date?
    let replies: [NoteResponse]?
}

// MARK: - Tasks

struct TasksListResponse: Codable, Sendable {
    let tasks: [TaskResponse]
    let total: Int
    let hasMore: Bool?
}

struct TaskResponse: Codable, Sendable, Identifiable {
    let id: Int
    let leadId: Int?
    let leadName: String?
    let taskText: String
    let description: String?
    let status: String?
    let bucket: String?
    let priority: String?
    let dueDate: String?
    let createdAt: Date?
    let updatedAt: Date?
    let completedAt: Date?
    let userId: Int?
    let userName: String?
    let assigneeId: Int?
    let assigneeName: String?
    let isOverdue: Bool?
}

struct TaskStats: Codable, Sendable {
    let totalOpen: Int?
    let overdue: Int?
    let dueToday: Int?
    let dueThisWeek: Int?
    let byPriority: [String: Int]?
}

// MARK: - Team

struct TeamMember: Codable, Sendable, Identifiable {
    let userId: Int
    let email: String
    let firstName: String?
    let lastName: String?
    let role: String?

    var id: Int { userId }
    var displayName: String {
        if let f = firstName, let l = lastName { return "\(f) \(l)" }
        return firstName ?? email
    }
}

// MARK: - Related Leads

struct RelatedLeadsResponse: Codable, Sendable {
    let relatedLeads: [RelatedLeadItem]
    let total: Int
}

struct RelatedLeadItem: Codable, Sendable, Identifiable {
    let id: Int
    let leadId: String?
    let contactName: String?
    let contactPhone: String?
    let status: String?
    let campaignName: String?
    let facilityName: String?
    let createdAt: String?
    let matchFields: [String]
    let matchScore: Int
}

// MARK: - SMS

struct SMSSendResponse: Codable, Sendable {
    let success: Bool
    let messageSid: String?
    let error: String?
    let noteId: String?
}

// JSONValue is defined in SSEClient.swift — reused here

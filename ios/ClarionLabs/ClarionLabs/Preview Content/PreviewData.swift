import Foundation

/// Mock data factories for SwiftUI previews
enum PreviewData {

    // MARK: - Auth

    static let tokenResponse = TokenResponse(
        accessToken: "mock_access_token",
        tokenType: "bearer",
        expiresIn: 604800,
        userId: "1",
        refreshToken: "mock_refresh_token",
        user: nil,
        userType: "saas"
    )

    static let userProfile = UserProfile(
        userId: "1",
        email: "ben@clarionlabs.ai",
        companyName: "ClarionLabs",
        firstName: "Ben",
        lastName: "Castro",
        role: "admin",
        isEmailVerified: true,
        subscriptionTier: "professional",
        subscriptionStatus: "active",
        trialEndsAt: nil,
        trialDaysRemaining: nil,
        isTrialExpired: false,
        createdAt: Date()
    )

    // MARK: - CRM

    static let sampleLeadList = LeadsListResponse(
        leads: [sampleLeadItem, sampleLeadItem2],
        total: 2,
        page: 1,
        pageSize: 50,
        totalPages: 1
    )

    static let sampleLeadItem = LeadListItem(
        id: 1,
        leadId: "LEAD-001",
        status: "New Lead",
        campaignName: "Competitor Campaign",
        campaignId: 1,
        adGroupName: "Brand Terms",
        leadSource: "Google Ads",
        leadCreatedAt: Date(),
        lastContactedAt: nil,
        vobVerified: false,
        admitted: false,
        contactName: "John Smith",
        contactPhone: "(555) 123-4567",
        leadScore: 75.0,
        facilityName: "Wellness Haven",
        completenessScore: 85.0,
        assignedToUserId: nil,
        nextFollowUpAt: nil,
        isManualEntry: false,
        leadStatusFlag: "none",
        disposition: nil,
        isHotlist: false,
        lastActivityAt: nil,
        isDeleted: false,
        deletedAt: nil
    )

    static let sampleLeadItem2 = LeadListItem(
        id: 2,
        leadId: "LEAD-002",
        status: "VOB Verified",
        campaignName: "Leads-Search",
        campaignId: 2,
        adGroupName: nil,
        leadSource: "Meta Ads",
        leadCreatedAt: Date.daysAgo(3),
        lastContactedAt: nil,
        vobVerified: true,
        admitted: false,
        contactName: "Jane Doe",
        contactPhone: "(555) 987-6543",
        leadScore: 92.0,
        facilityName: "Wellness Haven",
        completenessScore: 95.0,
        assignedToUserId: nil,
        nextFollowUpAt: nil,
        isManualEntry: false,
        leadStatusFlag: nil,
        disposition: nil,
        isHotlist: false,
        lastActivityAt: nil,
        isDeleted: false,
        deletedAt: nil
    )

    // MARK: - Notifications

    static let sampleNotification = AppNotification(
        id: 1,
        title: "Campaign Alert",
        message: "Competitor Campaign exceeded $500 daily spend threshold",
        notificationType: "cost",
        severity: "warning",
        isRead: false,
        relatedCampaignId: 123,
        extraData: nil,
        createdAt: Date(),
        readAt: nil
    )

    static let sampleNotificationStats = NotificationStats(
        total: 42,
        unread: 7,
        byType: ["cost": 3, "conversions": 2, "system": 2]
    )

    // MARK: - B.E.N.

    static let samplePatient = PatientResponse(
        id: "pat-123",
        firstName: "John",
        lastName: "Smith",
        dateOfBirth: "1985-03-15",
        gender: "M",
        ssnLastFour: "1234",
        phone: "(555) 123-4567",
        email: "john@example.com",
        addressLine1: "123 Main St",
        addressLine2: nil,
        city: "Los Angeles",
        state: "CA",
        zipCode: "90001",
        leadId: 1,
        organizationId: "org-123",
        createdAt: Date(),
        updatedAt: Date()
    )

    static let samplePayer = Payer(
        id: "payer-001",
        name: "Blue Cross Blue Shield",
        payerId: "BCBS001",
        stediId: "stedi-bcbs",
        portalUrl: nil,
        phone: "1-800-555-0001"
    )

    // MARK: - KPI Cards

    static let sampleKPICards: [KPICardData] = [
        KPICardData(title: "Total Spend", value: "$12,450", trend: 5.2, icon: "dollarsign.circle"),
        KPICardData(title: "Leads", value: "48", trend: -3.1, icon: "person.fill"),
        KPICardData(title: "CPA", value: "$259.38", trend: 8.4, icon: "chart.line.downtrend.xyaxis"),
        KPICardData(title: "Admissions", value: "12", subtitle: "25% admit rate", icon: "checkmark.circle"),
    ]
}

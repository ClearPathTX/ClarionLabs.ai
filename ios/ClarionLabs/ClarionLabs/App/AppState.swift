import SwiftUI

/// Root application state — injected into environment as @Observable.
/// Drives auth gating, tab badge counts, and deep linking.
@MainActor @Observable
final class AppState {
    // Auth
    var isAuthenticated = false
    var needsOrgSelection = false
    var currentUser: UserProfile?
    var userType: String = "saas" // "saas" or "internal"
    var isDemoUser = false

    var isSaaSUser: Bool { userType == "saas" }
    var isInternalUser: Bool { userType == "internal" }

    /// Mirrors web: `role === 'owner' || role === 'admin'`.
    /// Drives visibility of Billing, Team, and Organization settings.
    var isAdmin: Bool {
        guard let role = currentUser?.role?.lowercased() else { return false }
        return role == "owner" || role == "admin"
    }

    /// Web hides Facility/Connections/Preferences/Usage/SalesforceMapping from viewers.
    var isViewer: Bool {
        currentUser?.role?.lowercased() == "viewer"
    }

    var currentOrgName: String? {
        currentUser?.companyName
    }

    // Badges
    var unreadNotificationCount = 0
    var unreadMessageCount = 0

    // Navigation
    var selectedTab: AppTab = .dashboard
    var deepLinkPending: DeepLink?

    // Trial (from profile)
    var isTrialExpired: Bool {
        currentUser?.isTrialExpired ?? false
    }

    var trialDaysRemaining: Int? {
        currentUser?.trialDaysRemaining
    }

    // MARK: - Initialization

    private let tokenStore: TokenStore

    init(tokenStore: TokenStore) {
        self.tokenStore = tokenStore
        self.isAuthenticated = tokenStore.hasValidSession
    }

    // MARK: - Auth Actions

    func handleLogout() {
        isAuthenticated = false
        needsOrgSelection = false
        currentUser = nil
        userType = "saas"
        isDemoUser = false
        unreadNotificationCount = 0
        unreadMessageCount = 0
        selectedTab = .dashboard
        deepLinkPending = nil
    }

    // MARK: - Badge Totals

    var totalBadgeCount: Int {
        unreadNotificationCount + unreadMessageCount
    }
}

// MARK: - Tab Enum

enum AppTab: Int, CaseIterable, Sendable {
    case dashboard
    case crm
    case messages
    case analyst
    case ben
    case more

    var title: String {
        switch self {
        case .dashboard: return "Dashboard"
        case .crm: return "CRM"
        case .messages: return "Messages"
        case .analyst: return "Analyst"
        case .ben: return "B.E.N."
        case .more: return "More"
        }
    }

    var icon: String {
        switch self {
        case .dashboard: return "chart.bar.fill"
        case .crm: return "person.2.fill"
        case .messages: return "message.fill"
        case .analyst: return "brain"
        case .ben: return "cross.case.fill"
        case .more: return "ellipsis.circle.fill"
        }
    }
}

// MARK: - Deep Linking

enum DeepLink: Sendable, Equatable {
    case notification(id: Int)
    case lead(id: Int)
    case conversation(leadId: Int, channel: MessageChannel)
    case eligibilityCheck(id: String)
}

enum MessageChannel: Sendable, Equatable {
    case team
    case sms
    case messenger
}

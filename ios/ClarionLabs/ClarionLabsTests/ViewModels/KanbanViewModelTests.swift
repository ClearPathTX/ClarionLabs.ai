import XCTest
@testable import ClarionLabs

/// Tests for CRM-related enums and models
final class CRMModelTests: XCTestCase {

    // MARK: - KanbanColumn

    func testKanbanColumnCount() {
        XCTAssertEqual(KanbanColumn.allCases.count, 6)
    }

    func testKanbanColumnStatuses() {
        let statuses = KanbanColumn.allCases.map(\.status)
        XCTAssertEqual(statuses, ["new", "contacted", "vob", "qualified", "admitted", "lost"])
    }

    func testKanbanColumnTitles() {
        XCTAssertEqual(KanbanColumn.new.title, "New")
        XCTAssertEqual(KanbanColumn.vob.title, "VOB")
        XCTAssertEqual(KanbanColumn.admitted.title, "Admitted")
    }

    // MARK: - CRMViewMode

    func testViewModes() {
        XCTAssertEqual(CRMViewMode.list.rawValue, "list")
        XCTAssertEqual(CRMViewMode.kanban.rawValue, "kanban")
    }

    // MARK: - LeadDetailTab

    func testLeadDetailTabCount() {
        XCTAssertEqual(LeadDetailTab.allCases.count, 7) // details, calls, notes, tasks, vob, campaign, related
    }

    func testLeadDetailTabHasVOBAndCampaign() {
        XCTAssertTrue(LeadDetailTab.allCases.contains(.vob))
        XCTAssertTrue(LeadDetailTab.allCases.contains(.campaign))
    }

    // MARK: - APIEnvironment

    func testAPIEnvironments() {
        XCTAssertEqual(APIEnvironment.production.baseURL.absoluteString, "https://api.clarionlabs.ai")
        XCTAssertEqual(APIEnvironment.staging.baseURL.absoluteString, "https://api-staging.clarionlabs.ai")
    }

    func testAPIEnvironmentDisplayNames() {
        XCTAssertEqual(APIEnvironment.production.displayName, "Production")
        XCTAssertEqual(APIEnvironment.staging.displayName, "Staging")
    }

    // MARK: - CallNotesTab

    func testCallNotesTabCount() {
        XCTAssertEqual(CallNotesTab.allCases.count, 3)
    }

    // MARK: - Lead Statuses

    func testLeadStatusCount() {
        XCTAssertEqual(leadStatuses.count, 6)
        XCTAssertTrue(leadStatuses.contains("new"))
        XCTAssertTrue(leadStatuses.contains("lost"))
    }

    func testMetaLeadStatusCount() {
        XCTAssertEqual(metaLeadStatuses.count, 8)
    }

    // MARK: - Model Decoding

    func testLeadListItemDecoding() throws {
        let json = """
        {
            "id": 42,
            "lead_id": "L-42",
            "status": "new",
            "campaign_name": "Test Campaign",
            "contact_name": "John Doe",
            "vob_verified": true,
            "admitted": false
        }
        """.data(using: .utf8)!

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let lead = try decoder.decode(LeadListItem.self, from: json)

        XCTAssertEqual(lead.id, 42)
        XCTAssertEqual(lead.status, "new")
        XCTAssertEqual(lead.displayName, "John Doe")
        XCTAssertEqual(lead.vobVerified, true)
        XCTAssertEqual(lead.admitted, false)
    }

    func testNotificationStatsDecoding() throws {
        let json = """
        {"total": 15, "unread": 3, "by_type": {"lead": 5, "call": 10}}
        """.data(using: .utf8)!

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let stats = try decoder.decode(NotificationStats.self, from: json)

        XCTAssertEqual(stats.total, 15)
        XCTAssertEqual(stats.unread, 3)
        XCTAssertEqual(stats.byType?["lead"], 5)
    }

    func testAppNotificationDecoding() throws {
        let json = """
        {
            "id": 1,
            "title": "New Lead",
            "message": "A new lead was created",
            "notification_type": "lead",
            "severity": "warning",
            "is_read": false
        }
        """.data(using: .utf8)!

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let notification = try decoder.decode(AppNotification.self, from: json)

        XCTAssertEqual(notification.id, 1)
        XCTAssertEqual(notification.title, "New Lead")
        XCTAssertEqual(notification.isRead, false)
        XCTAssertEqual(notification.severityColor, "orange")
    }
}

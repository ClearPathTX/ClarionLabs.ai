import XCTest
@testable import ClarionLabs

final class DeepLinkRouterTests: XCTestCase {

    // MARK: - parsePayload

    func testParseNotificationPayload() {
        let payload: [AnyHashable: Any] = [
            "type": "notification",
            "notification_id": "42"
        ]
        guard case .notification(let id) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .notification")
        }
        XCTAssertEqual(id, 42)
    }

    func testParseLeadPayload() {
        let payload: [AnyHashable: Any] = ["type": "lead", "lead_id": "101"]
        guard case .lead(let id) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .lead")
        }
        XCTAssertEqual(id, 101)
    }

    func testParseSMSPayload() {
        let payload: [AnyHashable: Any] = ["type": "sms_message", "lead_id": "7"]
        guard case .conversation(let leadId, let channel) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .conversation")
        }
        XCTAssertEqual(leadId, 7)
        XCTAssertEqual(channel, .sms)
    }

    func testParseMessengerPayload() {
        let payload: [AnyHashable: Any] = ["type": "messenger_message", "lead_id": "99"]
        guard case .conversation(let leadId, let channel) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .conversation")
        }
        XCTAssertEqual(leadId, 99)
        XCTAssertEqual(channel, .messenger)
    }

    func testParseEligibilityPayload() {
        let payload: [AnyHashable: Any] = ["type": "eligibility_check", "check_id": "chk_abc"]
        guard case .eligibilityCheck(let id) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .eligibilityCheck")
        }
        XCTAssertEqual(id, "chk_abc")
    }

    func testParseReturnsNilForUnknownType() {
        let payload: [AnyHashable: Any] = ["type": "unknown_thing", "lead_id": "1"]
        XCTAssertNil(DeepLinkRouter.parsePayload(payload))
    }

    func testParseReturnsNilWhenTypeMissing() {
        let payload: [AnyHashable: Any] = ["lead_id": "1"]
        XCTAssertNil(DeepLinkRouter.parsePayload(payload))
    }

    func testParseReturnsNilWhenIdMissing() {
        let payload: [AnyHashable: Any] = ["type": "lead"]
        XCTAssertNil(DeepLinkRouter.parsePayload(payload))
    }

    func testParseReturnsNilForNonNumericId() {
        let payload: [AnyHashable: Any] = ["type": "lead", "lead_id": "not-a-number"]
        XCTAssertNil(DeepLinkRouter.parsePayload(payload))
    }

    // MARK: - Numeric (unquoted JSON) IDs

    func testParseAcceptsIntLeadId() {
        let payload: [AnyHashable: Any] = ["type": "lead", "lead_id": 42]
        guard case .lead(let id) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .lead")
        }
        XCTAssertEqual(id, 42)
    }

    func testParseAcceptsNSNumberNotificationId() {
        let payload: [AnyHashable: Any] = [
            "type": "notification",
            "notification_id": NSNumber(value: 7)
        ]
        guard case .notification(let id) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .notification")
        }
        XCTAssertEqual(id, 7)
    }

    func testParseAcceptsIntSMSLeadId() {
        let payload: [AnyHashable: Any] = ["type": "sms_message", "lead_id": 13]
        guard case .conversation(let leadId, let channel) = DeepLinkRouter.parsePayload(payload) else {
            return XCTFail("Expected .conversation")
        }
        XCTAssertEqual(leadId, 13)
        XCTAssertEqual(channel, .sms)
    }

    func testParseRejectsEmptyEligibilityCheckId() {
        let payload: [AnyHashable: Any] = ["type": "eligibility_check", "check_id": ""]
        XCTAssertNil(DeepLinkRouter.parsePayload(payload))
    }

    // MARK: - navigate

    @MainActor
    func testNavigateLeadSetsCRMTab() {
        let appState = AppState(tokenStore: TokenStore())
        appState.selectedTab = .dashboard

        DeepLinkRouter.navigate(to: .lead(id: 5), appState: appState)

        XCTAssertEqual(appState.selectedTab, .crm)
        XCTAssertEqual(appState.deepLinkPending, .lead(id: 5))
    }

    @MainActor
    func testNavigateNotificationSetsMoreTab() {
        let appState = AppState(tokenStore: TokenStore())

        DeepLinkRouter.navigate(to: .notification(id: 10), appState: appState)

        XCTAssertEqual(appState.selectedTab, .more)
        XCTAssertEqual(appState.deepLinkPending, .notification(id: 10))
    }

    @MainActor
    func testNavigateEligibilitySetsBENTab() {
        let appState = AppState(tokenStore: TokenStore())

        DeepLinkRouter.navigate(to: .eligibilityCheck(id: "abc"), appState: appState)

        XCTAssertEqual(appState.selectedTab, .ben)
        XCTAssertEqual(appState.deepLinkPending, .eligibilityCheck(id: "abc"))
    }

    @MainActor
    func testNavigateConversationSetsMoreTab() {
        let appState = AppState(tokenStore: TokenStore())

        DeepLinkRouter.navigate(to: .conversation(leadId: 3, channel: .sms), appState: appState)

        XCTAssertEqual(appState.selectedTab, .more)
        XCTAssertEqual(appState.deepLinkPending, .conversation(leadId: 3, channel: .sms))
    }
}

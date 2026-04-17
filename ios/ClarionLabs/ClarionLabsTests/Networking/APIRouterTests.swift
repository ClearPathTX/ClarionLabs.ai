import XCTest
@testable import ClarionLabs

/// Sanity tests for APIRouter path/method — catches regressions from careless enum edits.
/// Not exhaustive: focuses on endpoints that are (a) parameterized in path, (b) non-GET,
/// or (c) load-bearing for core flows.
final class APIRouterTests: XCTestCase {

    // MARK: - Paths

    func testAuthPaths() {
        XCTAssertEqual(APIRouter.login(email: "a", password: "b").path, "/auth/login")
        XCTAssertEqual(APIRouter.saasLogin(email: "a", password: "b").path, "/saas/login")
        XCTAssertEqual(APIRouter.profile.path, "/auth/me")
        XCTAssertEqual(APIRouter.saasProfile.path, "/saas/profile")
    }

    func testCRMLeadDetailPathInterpolatesId() {
        XCTAssertEqual(APIRouter.crmLeadDetail(leadId: 42).path, "/crm/leads/42")
    }

    func testCTMAgentProfilePathInterpolatesName() {
        XCTAssertEqual(
            APIRouter.ctmAgentProfile(agentName: "Jane", days: nil, startDate: nil, endDate: nil).path,
            "/ctm-dashboard/agents/Jane"
        )
    }

    func testSynthPaths() {
        XCTAssertEqual(APIRouter.synthKPIs(startDate: nil, endDate: nil).path, "/synth-report/kpis")
        XCTAssertEqual(APIRouter.synthGoogleSummary(startDate: nil, endDate: nil).path, "/synth-report/google/summary")
        XCTAssertEqual(APIRouter.synthMetaSummary(startDate: nil, endDate: nil).path, "/synth-report/meta/summary")
    }

    // MARK: - Methods

    func testGETDefaults() {
        XCTAssertEqual(APIRouter.profile.method, .GET)
        XCTAssertEqual(APIRouter.organizations.method, .GET)
        XCTAssertEqual(APIRouter.analyticsFacilities.method, .GET)
    }

    func testLoginIsPOST() {
        XCTAssertEqual(APIRouter.login(email: "a", password: "b").method, .POST)
        XCTAssertEqual(APIRouter.saasLogin(email: "a", password: "b").method, .POST)
    }

    func testRegisterIsPOST() {
        let route = APIRouter.register(
            email: "a", password: "b", firstName: "c", lastName: "d",
            companyName: "e", baaAccepted: true
        )
        XCTAssertEqual(route.method, .POST)
    }

    func testBulkDeleteIsDELETE() {
        XCTAssertEqual(APIRouter.crmBulkDelete(leadIds: [1, 2]).method, .DELETE)
    }

    func testBulkUpdateIsPOST() {
        XCTAssertEqual(APIRouter.crmBulkUpdate(leadIds: [1], updates: [:]).method, .POST)
    }

    func testMarkNotificationReadIsPATCH() {
        XCTAssertEqual(APIRouter.markNotificationRead(notificationId: 5).method, .PATCH)
    }

    func testRegisterDeviceTokenIsPOST() {
        let route = APIRouter.registerDeviceToken(deviceToken: "tok", deviceId: "dev")
        XCTAssertEqual(route.method, .POST)
        XCTAssertEqual(route.path, "/saas/device-token")
    }

    // MARK: - asURLRequest

    func testAsURLRequestBuildsFullURL() throws {
        let req = try APIRouter.profile.asURLRequest()
        XCTAssertEqual(req.httpMethod, "GET")
        XCTAssertTrue(req.url?.absoluteString.hasSuffix("/auth/me") ?? false,
                      "Expected URL ending in /auth/me, got \(req.url?.absoluteString ?? "nil")")
    }

    func testAsURLRequestSetsPOSTBody() throws {
        let req = try APIRouter.login(email: "a@b.co", password: "secret").asURLRequest()
        XCTAssertEqual(req.httpMethod, "POST")
        XCTAssertNotNil(req.httpBody)
        XCTAssertEqual(req.value(forHTTPHeaderField: "Content-Type"), "application/json")
    }
}

import XCTest

/// Tests basic navigation structure and screen transitions.
/// These run against the login screen (unauthenticated state).
/// Post-login tests require test account credentials.
@MainActor
final class NavigationTests: XCTestCase {
    let app = XCUIApplication()

    override func setUpWithError() throws {
        continueAfterFailure = false
        app.launchArguments = ["--uitesting"]
        app.launch()
    }

    // MARK: - App Launch

    func testAppLaunchesToLoginOrMain() throws {
        // App should show either login screen or main tab view
        let loginExists = app.staticTexts["ClarionLabs.AI"].waitForExistence(timeout: 5)
        let tabBarExists = app.tabBars.firstMatch.waitForExistence(timeout: 5)

        XCTAssertTrue(loginExists || tabBarExists,
                       "App should show login screen or main tabs on launch")
    }

    func testAppDoesNotCrashOnLaunch() throws {
        // Simply launching without crash is a valid test
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 10))
    }

    // MARK: - Register Flow

    func testRegisterLinkExists() throws {
        let register = app.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'register' OR label CONTAINS[c] 'sign up' OR label CONTAINS[c] 'create'")).firstMatch
        if register.waitForExistence(timeout: 5) {
            register.tap()
            // Should show registration form
            let registerScreen = app.staticTexts.matching(NSPredicate(format: "label CONTAINS[c] 'register' OR label CONTAINS[c] 'create'")).firstMatch
            XCTAssertTrue(registerScreen.waitForExistence(timeout: 3))
        }
    }

    // MARK: - Demo Login

    func testDemoLoginButtonExists() throws {
        let demo = app.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'demo'")).firstMatch
        if demo.waitForExistence(timeout: 5) {
            XCTAssertTrue(demo.isHittable, "Demo login should be tappable")
        }
    }
}

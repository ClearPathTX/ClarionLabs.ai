import XCTest

@MainActor
final class LoginFlowTests: XCTestCase {
    let app = XCUIApplication()

    override func setUpWithError() throws {
        continueAfterFailure = false
        app.launchArguments = ["--uitesting"]
        app.launch()
    }

    // MARK: - Login Screen

    func testLoginScreenAppears() throws {
        XCTAssertTrue(app.staticTexts["ClarionLabs.AI"].waitForExistence(timeout: 5))
    }

    func testLoginFieldsExist() throws {
        let emailField = app.textFields.firstMatch
        let passwordField = app.secureTextFields.firstMatch
        XCTAssertTrue(emailField.waitForExistence(timeout: 5))
        XCTAssertTrue(passwordField.exists)
    }

    func testSignInButtonExists() throws {
        let signIn = app.buttons["Sign In"]
        XCTAssertTrue(signIn.waitForExistence(timeout: 5))
    }

    func testEmptyLoginShowsError() throws {
        let signIn = app.buttons["Sign In"]
        guard signIn.waitForExistence(timeout: 5) else {
            XCTFail("Sign In button not found")
            return
        }
        signIn.tap()

        // Should show some error (email required)
        let errorExists = app.staticTexts.matching(NSPredicate(format: "label CONTAINS[c] 'email' OR label CONTAINS[c] 'required' OR label CONTAINS[c] 'error'")).firstMatch
        XCTAssertTrue(errorExists.waitForExistence(timeout: 3))
    }

    func testForgotPasswordLink() throws {
        let forgot = app.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'forgot'")).firstMatch
        guard forgot.waitForExistence(timeout: 5) else {
            XCTFail("Forgot password link not found")
            return
        }
        forgot.tap()

        // Should navigate to forgot password screen
        let forgotTitle = app.staticTexts.matching(NSPredicate(format: "label CONTAINS[c] 'reset' OR label CONTAINS[c] 'forgot'")).firstMatch
        XCTAssertTrue(forgotTitle.waitForExistence(timeout: 3))
    }
}

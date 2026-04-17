import SwiftUI

@Observable
final class RegisterViewModel {
    var email = ""
    var password = ""
    var confirmPassword = ""
    var firstName = ""
    var lastName = ""
    var companyName = ""
    var baaAccepted = false

    var isLoading = false
    var errorMessage: String?
    var showVerification = false

    private let authManager: AuthManager
    private let appState: AppState

    init(authManager: AuthManager, appState: AppState) {
        self.authManager = authManager
        self.appState = appState
    }

    var isFormValid: Bool {
        !email.trimmingCharacters(in: .whitespaces).isEmpty &&
        password.count >= 8 &&
        password == confirmPassword &&
        !firstName.trimmingCharacters(in: .whitespaces).isEmpty &&
        !lastName.trimmingCharacters(in: .whitespaces).isEmpty &&
        !companyName.trimmingCharacters(in: .whitespaces).isEmpty
    }

    var passwordError: String? {
        if !password.isEmpty && password.count < 8 {
            return "Password must be at least 8 characters"
        }
        if !confirmPassword.isEmpty && password != confirmPassword {
            return "Passwords don't match"
        }
        return nil
    }

    @MainActor
    func register() async {
        guard isFormValid else { return }

        isLoading = true
        errorMessage = nil

        do {
            _ = try await authManager.register(
                email: email.trimmingCharacters(in: .whitespaces),
                password: password,
                firstName: firstName.trimmingCharacters(in: .whitespaces),
                lastName: lastName.trimmingCharacters(in: .whitespaces),
                companyName: companyName.trimmingCharacters(in: .whitespaces),
                baaAccepted: baaAccepted
            )

            showVerification = true
            Haptics.success()
        } catch let error as APIError {
            errorMessage = error.errorDescription
            DebugLog.write("register API error: \(error)", tag: "AUTH")
            Haptics.error()
        } catch {
            errorMessage = "Unable to connect. Please check your internet connection."
            DebugLog.write("register network error: \(error)", tag: "AUTH")
            Haptics.error()
        }

        isLoading = false
    }
}

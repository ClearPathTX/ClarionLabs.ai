import SwiftUI

@Observable
final class LoginViewModel {
    var email = ""
    var password = ""
    var isLoading = false
    var errorMessage: String?
    var needsEmailVerification = false
    var verificationEmail = ""

    private let authManager: AuthManager
    private let appState: AppState
    private let apiClient: APIClient

    init(authManager: AuthManager, appState: AppState, apiClient: APIClient) {
        self.authManager = authManager
        self.appState = appState
        self.apiClient = apiClient
    }

    var isFormValid: Bool {
        !email.trimmingCharacters(in: .whitespaces).isEmpty &&
        !password.isEmpty
    }

    @MainActor
    func login() async {
        guard isFormValid else {
            errorMessage = "Please enter a valid email and password (8+ characters)."
            return
        }

        isLoading = true
        errorMessage = nil

        do {
            let trimmedEmail = email.trimmingCharacters(in: .whitespaces)
            let tokenResponse = try await authManager.login(
                email: trimmedEmail,
                password: password
            )

            // Ensure email is stored for fallback profile
            authManager.tokenStore.userEmail = trimmedEmail

            // Build profile from available data
            let profile = try await authManager.fetchProfile()
            appState.currentUser = profile
            appState.userType = authManager.userType
            appState.isAuthenticated = true
            Haptics.success()
        } catch let error as APIError {
            switch error {
            case .emailNotVerified:
                verificationEmail = email
                needsEmailVerification = true
            case .accountLocked:
                errorMessage = "Account locked due to too many failed attempts. Please try again later."
            default:
                errorMessage = error.errorDescription
                DebugLog.write("login API error: \(error)", tag: "AUTH")
            }
            Haptics.error()
        } catch {
            errorMessage = "Unable to connect: \(error.localizedDescription)"
            DebugLog.write("login network error: \(error)", tag: "AUTH")
            Haptics.error()
        }

        isLoading = false
    }

    @MainActor
    func demoLogin() async {
        isLoading = true
        errorMessage = nil

        do {
            let response = try await authManager.demoLogin()
            authManager.tokenStore.userEmail = "demo@clarionlabs.ai"
            appState.currentUser = UserProfile(
                userId: response.userId,
                email: "demo@clarionlabs.ai",
                companyName: "Serenity Springs Recovery",
                firstName: "Demo",
                lastName: "User",
                role: "client",
                isEmailVerified: true,
                subscriptionTier: "professional",
                subscriptionStatus: "active",
                trialEndsAt: nil,
                trialDaysRemaining: nil,
                isTrialExpired: false,
                createdAt: nil
            )
            appState.userType = "saas"
            appState.isDemoUser = true
            appState.isAuthenticated = true
            Haptics.success()
        } catch let error as APIError {
            errorMessage = error.errorDescription ?? "Demo environment unavailable"
            DebugLog.write("demoLogin API error: \(error)", tag: "AUTH")
            Haptics.error()
        } catch {
            errorMessage = "Demo environment unavailable. Please try again later."
            DebugLog.write("demoLogin network error: \(error)", tag: "AUTH")
            Haptics.error()
        }

        isLoading = false
    }
}

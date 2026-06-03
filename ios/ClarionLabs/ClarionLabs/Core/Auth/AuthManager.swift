import Foundation

/// Orchestrates login, registration, token refresh, and logout flows.
/// Supports both internal (/auth/login) and SaaS (/saas/login) user types.
@Observable
final class AuthManager: @unchecked Sendable {
    let tokenStore: TokenStore
    private let apiClient: APIClient

    /// Tracks which login method succeeded
    var userType: String = "saas"

    var isAuthenticated: Bool { tokenStore.hasValidSession }

    init(tokenStore: TokenStore, apiClient: APIClient) {
        self.tokenStore = tokenStore
        self.apiClient = apiClient
    }

    // MARK: - Login (tries /saas/login first, falls back to /auth/login for internal users)

    func login(email: String, password: String) async throws -> TokenResponse {
        // Try SaaS login first (uses SHA256+bcrypt verification)
        do {
            let response: TokenResponse = try await apiClient.request(
                .saasLogin(email: email, password: password)
            )
            userType = "saas"
            storeTokens(response)
            return response
        } catch let saasError as APIError {
            switch saasError {
            // SaaS-specific errors — user IS a SaaS user, don't fall through
            case .emailNotVerified, .accountLocked:
                throw saasError
            // 401/404 = not a SaaS user → fall through to internal login
            case .unauthorized, .notFound:
                break
            // Forbidden with "not a SaaS user" context → fall through
            case .forbidden:
                break
            // Server errors (500, timeout, network) — don't fall through,
            // surface the real error instead of silently trying internal login
            case .serverError, .networkError, .timeout:
                throw saasError
            default:
                break
            }
        }

        // Fall back to /auth/login for internal users (uses raw bcrypt)
        let response: TokenResponse = try await apiClient.request(
            .login(email: email, password: password)
        )
        userType = response.userType ?? "internal"
        storeTokens(response)
        return response
    }

    // MARK: - Demo Login (SaaS sandbox)

    func demoLogin() async throws -> DemoLoginResponse {
        let response: DemoLoginResponse = try await apiClient.request(.saasDemoLogin)
        userType = "saas"
        tokenStore.accessToken = response.accessToken
        tokenStore.refreshToken = response.refreshToken
        tokenStore.userId = response.userId
        if let expiresIn = response.expiresIn {
            tokenStore.tokenExpiresAt = Date().addingTimeInterval(TimeInterval(expiresIn))
        }
        return response
    }

    // MARK: - Register (SaaS only)

    func register(
        email: String,
        password: String,
        firstName: String,
        lastName: String,
        companyName: String,
        baaAccepted: Bool = false
    ) async throws -> TokenResponse {
        let response: TokenResponse = try await apiClient.request(
            .register(
                email: email,
                password: password,
                firstName: firstName,
                lastName: lastName,
                companyName: companyName,
                baaAccepted: baaAccepted
            )
        )
        userType = "saas"
        storeTokens(response)
        return response
    }

    // MARK: - Profile

    /// Fetch the current user's profile.
    ///
    /// On 401/403 the stored session is cleared so callers can route to login.
    /// On transient failures (network/timeout/5xx) we keep the session and
    /// return a profile built from stored credentials so the user isn't kicked
    /// out of the app over a blip — the next real API call will force a refresh
    /// or logout as needed.
    func fetchProfile() async throws -> UserProfile {
        if userType == "saas" {
            do {
                let profile: UserProfile = try await apiClient.request(.saasProfile)
                tokenStore.userEmail = profile.email
                return profile
            } catch let apiError as APIError {
                switch apiError {
                case .unauthorized, .forbidden:
                    DebugLog.write("fetchProfile(saas) auth failed — clearing session: \(apiError)", tag: "AUTH")
                    tokenStore.clearAll()
                    throw apiError
                case .networkError, .timeout, .serverError:
                    DebugLog.write("fetchProfile(saas) transient error — using store fallback: \(apiError)", tag: "AUTH")
                    return buildProfileFromStore()
                case .cancelled:
                    // Superseded request — not a real failure. Pass through
                    // a store fallback so the caller doesn't mistake it for auth loss.
                    return buildProfileFromStore()
                case .notFound,
                     .validationError,
                     .paymentRequired,
                     .accountLocked,
                     .tooManyRequests,
                     .emailNotVerified,
                     .decodingError,
                     .invalidURL,
                     .unknown:
                    DebugLog.write("fetchProfile(saas) unexpected error: \(apiError)", tag: "AUTH")
                    throw apiError
                }
            }
        } else {
            // Internal users — /auth/me returns a minimal shape; build from stored login data
            return buildProfileFromStore()
        }
    }

    private func buildProfileFromStore() -> UserProfile {
        let email = tokenStore.userEmail ?? ""
        let namePart = email.components(separatedBy: "@").first ?? email
        return UserProfile(
            userId: tokenStore.userId ?? "0",
            email: email,
            companyName: userType == "saas" ? nil : "ClarionLabs",
            firstName: namePart,
            lastName: nil,
            role: userType == "saas" ? "client" : "admin",
            isEmailVerified: true,
            subscriptionTier: userType == "saas" ? "standard" : "enterprise",
            subscriptionStatus: "active",
            trialEndsAt: nil,
            trialDaysRemaining: nil,
            isTrialExpired: false,
            createdAt: nil
        )
    }

    // MARK: - Password

    func forgotPassword(email: String) async throws {
        try await apiClient.requestVoid(.forgotPassword(email: email))
    }

    func resetPassword(token: String, newPassword: String) async throws {
        try await apiClient.requestVoid(.resetPassword(token: token, newPassword: newPassword))
    }

    // MARK: - Email Verification

    func resendVerification(email: String) async throws {
        try await apiClient.requestVoid(.resendVerification(email: email))
    }

    // MARK: - Logout

    func logout() async {
        if userType == "saas" {
            let currentRefreshToken = tokenStore.refreshToken
            try? await apiClient.requestVoid(.logout(refreshToken: currentRefreshToken))
        }
        clearLocalState()
    }

    func localLogout() {
        clearLocalState()
    }

    /// Wipe every per-user surface so the next sign-in on this device
    /// can't inherit cached responses, profile data, or auth state.
    /// Reason for the wipe-all prefix: ResponseCache keys are full URLs
    /// (cross-tenant), so a narrow prefix would still leak across orgs.
    private func clearLocalState() {
        apiClient.invalidateCache(prefix: "")
        tokenStore.clearAll()
        userType = "saas"
    }

    // MARK: - Private

    private func storeTokens(_ response: TokenResponse) {
        tokenStore.accessToken = response.accessToken
        tokenStore.refreshToken = response.refreshToken

        // User ID from SaaS response or internal user dict
        if let userId = response.userId {
            tokenStore.userId = userId
        } else if let user = response.user, let id = user.id {
            tokenStore.userId = String(id)
        }

        // Email from internal user dict
        if let user = response.user, let email = user.email {
            tokenStore.userEmail = email
        }

        if let expiresIn = response.expiresIn {
            tokenStore.tokenExpiresAt = Date().addingTimeInterval(TimeInterval(expiresIn))
        }
    }
}

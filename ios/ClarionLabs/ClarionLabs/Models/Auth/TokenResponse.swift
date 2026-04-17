import Foundation

/// Unified token response — handles both /auth/login and /saas/login shapes
struct TokenResponse: Codable, Sendable {
    let accessToken: String
    let tokenType: String?
    let expiresIn: Int?

    // SaaS login fields
    let userId: String?
    let refreshToken: String?

    // Internal login fields
    let user: LoginUser?
    let userType: String?  // "internal" or "saas"
}

/// User info embedded in /auth/login response
struct LoginUser: Codable, Sendable {
    let id: Int?
    let email: String?
    let fullName: String?
    let isActive: Bool?
    let role: String?
}

/// Response from POST /saas/demo-login
struct DemoLoginResponse: Codable, Sendable {
    let accessToken: String
    let tokenType: String?
    let userId: String
    let expiresIn: Int?
    let refreshToken: String?
    let isDemo: Bool?
}

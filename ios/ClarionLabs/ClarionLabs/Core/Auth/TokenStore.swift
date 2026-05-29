import Foundation

/// Keychain-backed store for auth tokens and org selection.
/// Thread-safe via nonisolated(unsafe) — all access goes through KeychainService which is atomic.
final class TokenStore: @unchecked Sendable {
    private let keychain: KeychainService

    private enum Keys {
        static let accessToken = "access_token"
        static let refreshToken = "refresh_token"
        static let organizationId = "organization_id"
        static let selectedFacilityId = "selected_facility_id"
        static let userId = "user_id"
        static let userEmail = "user_email"
        static let tokenExpiresAt = "token_expires_at"
    }

    init(keychain: KeychainService = KeychainService()) {
        self.keychain = keychain
    }

    // MARK: - Access Token

    var accessToken: String? {
        get { keychain.loadString(forKey: Keys.accessToken) }
        set {
            if let newValue {
                keychain.save(newValue, forKey: Keys.accessToken)
            } else {
                keychain.delete(forKey: Keys.accessToken)
            }
        }
    }

    // MARK: - Refresh Token

    var refreshToken: String? {
        get { keychain.loadString(forKey: Keys.refreshToken) }
        set {
            if let newValue {
                keychain.save(newValue, forKey: Keys.refreshToken)
            } else {
                keychain.delete(forKey: Keys.refreshToken)
            }
        }
    }

    // MARK: - Organization ID

    var organizationId: String? {
        get { keychain.loadString(forKey: Keys.organizationId) }
        set {
            if let newValue {
                keychain.save(newValue, forKey: Keys.organizationId)
            } else {
                keychain.delete(forKey: Keys.organizationId)
            }
        }
    }

    // MARK: - Selected Facility (internal users only)

    /// Active facility scope picked by an internal user. SaaS users leave
    /// this nil — their org's facilities are RLS-scoped at the DB layer.
    /// Read by AuthInterceptor and injected as X-Facility-Id per request so
    /// any future backend route can read it without re-plumbing each call.
    var selectedFacilityId: String? {
        get { keychain.loadString(forKey: Keys.selectedFacilityId) }
        set {
            if let newValue {
                keychain.save(newValue, forKey: Keys.selectedFacilityId)
            } else {
                keychain.delete(forKey: Keys.selectedFacilityId)
            }
        }
    }

    // MARK: - User Info

    var userId: String? {
        get { keychain.loadString(forKey: Keys.userId) }
        set {
            if let newValue {
                keychain.save(newValue, forKey: Keys.userId)
            } else {
                keychain.delete(forKey: Keys.userId)
            }
        }
    }

    var userEmail: String? {
        get { keychain.loadString(forKey: Keys.userEmail) }
        set {
            if let newValue {
                keychain.save(newValue, forKey: Keys.userEmail)
            } else {
                keychain.delete(forKey: Keys.userEmail)
            }
        }
    }

    // MARK: - Token Expiry

    var tokenExpiresAt: Date? {
        get {
            guard let string = keychain.loadString(forKey: Keys.tokenExpiresAt),
                  let interval = TimeInterval(string) else { return nil }
            return Date(timeIntervalSince1970: interval)
        }
        set {
            if let newValue {
                keychain.save(String(newValue.timeIntervalSince1970), forKey: Keys.tokenExpiresAt)
            } else {
                keychain.delete(forKey: Keys.tokenExpiresAt)
            }
        }
    }

    var isTokenExpired: Bool {
        guard let expiresAt = tokenExpiresAt else { return true }
        // Consider expired if less than 5 minutes remaining
        return expiresAt.timeIntervalSinceNow < 300
    }

    var hasValidSession: Bool {
        accessToken != nil && refreshToken != nil
    }

    // MARK: - Clear

    func clearAll() {
        keychain.deleteAll()
    }
}

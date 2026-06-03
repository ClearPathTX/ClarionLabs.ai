import SwiftUI

/// Owns the user's currently-selected facility scope.
///
/// SaaS users have one facility implied by their org and ignore this entirely.
/// Internal/staff users see multiple facilities and need a picker. The
/// selection is persisted across launches so power users don't have to re-pick
/// every time.
///
/// The picked facility name is exposed as an `X-Facility-Id` request header by
/// `AuthInterceptor` — backends that read the header scope queries to it;
/// backends that don't, ignore it. This makes the iOS work forward-compatible
/// with the multi-facility backend rollout.
@MainActor @Observable
final class FacilityContext {
    /// All facilities visible to the current user. Empty until `bootstrap()` runs.
    private(set) var available: [AnalyticsFacility] = []

    /// Active scope. `nil` means "all facilities" (the default for internal
    /// users who haven't picked one yet, and for SaaS users always).
    private(set) var current: AnalyticsFacility?

    /// Tracks whether the user has explicitly chosen a facility. Used to
    /// distinguish "haven't loaded yet" from "loaded but all-facilities mode."
    private(set) var hasMadeSelection = false

    private(set) var isLoading = false
    private(set) var loadError: String?

    private let apiClient: APIClient
    private let tokenStore: TokenStore

    /// UserDefaults key for the persisted selection. Stored as the facility
    /// name (the same string used as the API identifier).
    private let persistenceKey = "selected_facility_id"

    init(apiClient: APIClient, tokenStore: TokenStore) {
        self.apiClient = apiClient
        self.tokenStore = tokenStore
    }

    /// Restore selection from disk and fetch the available list. Safe to
    /// call multiple times — the network fetch deduplicates internally.
    ///
    /// IMPORTANT: the persisted facility id is applied to the auth header
    /// BEFORE the network fetch resolves. Without this, the first batch of
    /// requests after sign-in (CRM list, dashboards) would fly out without
    /// X-Facility-Id and the user would briefly see cross-facility data
    /// scoped only when bootstrap finished.
    func bootstrap(userType: String) async {
        let persisted = UserDefaults.standard.string(forKey: persistenceKey)

        // Apply the header synchronously so concurrent first-load requests
        // pick it up immediately. Skip for SaaS users — their RLS handles it.
        if let persisted, userType == "internal" {
            tokenStore.selectedFacilityId = persisted
        }

        await refreshAvailable(userType: userType)

        if let persisted, let match = available.first(where: { $0.name == persisted }) {
            current = match
            hasMadeSelection = true
            // header was already set synchronously above
        } else if persisted != nil, !available.isEmpty, loadError == nil {
            // We loaded the list cleanly AND the persisted facility isn't in
            // it — the user lost access, was moved, or the facility was
            // renamed. Drop the stale header. We require `!available.isEmpty`
            // and `loadError == nil` to avoid wiping a valid selection just
            // because the network blipped on this fetch.
            tokenStore.selectedFacilityId = nil
            UserDefaults.standard.removeObject(forKey: persistenceKey)
        }
    }

    /// Re-fetch the visible facility list from the backend.
    func refreshAvailable(userType: String) async {
        // SaaS users get exactly their own org's facilities through standard
        // RLS — the picker would always show a list of one. Skip the network
        // call entirely so we don't churn for them.
        guard userType == "internal" else { return }

        isLoading = true
        defer { isLoading = false }
        do {
            available = try await apiClient.request(.analyticsFacilities)
            loadError = nil
        } catch let api as APIError where api.isCancellation {
            return
        } catch {
            DebugLog.write("FacilityContext refresh FAILED: \(error)", tag: "FACILITY")
            loadError = error.localizedDescription
        }
    }

    /// User-initiated selection. Persists the choice and updates the auth
    /// header for subsequent requests. Flushes the response cache so the
    /// next render doesn't show data scoped to the previous facility.
    func selectFacility(_ facility: AnalyticsFacility?) {
        let didChange = facility?.name != current?.name
        current = facility
        hasMadeSelection = facility != nil

        if let facility {
            UserDefaults.standard.set(facility.name, forKey: persistenceKey)
            tokenStore.selectedFacilityId = facility.name
        } else {
            UserDefaults.standard.removeObject(forKey: persistenceKey)
            tokenStore.selectedFacilityId = nil
        }

        if didChange {
            apiClient.invalidateCache(prefix: "")
            NotificationCenter.default.post(name: .facilityDidChange, object: facility)
        }
    }

    /// Wipe everything. Called on logout so the next user doesn't inherit
    /// the previous user's selection.
    func clearOnLogout() {
        current = nil
        available = []
        hasMadeSelection = false
        loadError = nil
        UserDefaults.standard.removeObject(forKey: persistenceKey)
    }
}

extension Notification.Name {
    /// Posted when the user picks a new facility. Object is the new
    /// `AnalyticsFacility?` (nil means "all facilities"). Views that cache
    /// their own state should observe and refetch.
    static let facilityDidChange = Notification.Name("facilityDidChange")
}

// MARK: - Environment plumbing

private struct FacilityContextKey: EnvironmentKey {
    static let defaultValue: FacilityContext? = nil
}

extension EnvironmentValues {
    var facilityContext: FacilityContext? {
        get { self[FacilityContextKey.self] }
        set { self[FacilityContextKey.self] = newValue }
    }
}

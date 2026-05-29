import SwiftUI
import SwiftData

@main
struct ClarionLabsApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) var appDelegate

    // Core services — created once at app launch
    private let tokenStore: TokenStore
    private let apiClient: APIClient
    private let authManager: AuthManager
    private let sseClient: SSEClient
    private let appState: AppState
    private let facilityContext: FacilityContext

    init() {
        let tokenStore = TokenStore()
        let apiClient = APIClient(tokenStore: tokenStore)
        let authManager = AuthManager(tokenStore: tokenStore, apiClient: apiClient)
        let sseClient = SSEClient(tokenStore: tokenStore)
        let appState = AppState(tokenStore: tokenStore)
        let facilityContext = FacilityContext(apiClient: apiClient, tokenStore: tokenStore)

        self.tokenStore = tokenStore
        self.apiClient = apiClient
        self.authManager = authManager
        self.sseClient = sseClient
        self.appState = appState
        self.facilityContext = facilityContext

        // Wire up auth failure callback
        let state = appState
        let facility = facilityContext
        apiClient.onAuthFailure = { @Sendable in
            Task { @MainActor in
                facility.clearOnLogout()
                state.handleLogout()
            }
        }
    }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(appState)
                .environment(apiClient)
                .environment(authManager)
                .environment(facilityContext)
                .environment(\.sseClient, sseClient)
        }
        .modelContainer(for: CachedResponse.self)
    }
}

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

    init() {
        let tokenStore = TokenStore()
        let apiClient = APIClient(tokenStore: tokenStore)
        let authManager = AuthManager(tokenStore: tokenStore, apiClient: apiClient)
        let sseClient = SSEClient(tokenStore: tokenStore)
        let appState = AppState(tokenStore: tokenStore)

        self.tokenStore = tokenStore
        self.apiClient = apiClient
        self.authManager = authManager
        self.sseClient = sseClient
        self.appState = appState

        // Wire up auth failure callback
        let state = appState
        apiClient.onAuthFailure = { @Sendable in
            Task { @MainActor in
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
                .environment(\.sseClient, sseClient)
        }
        .modelContainer(for: CachedResponse.self)
    }
}

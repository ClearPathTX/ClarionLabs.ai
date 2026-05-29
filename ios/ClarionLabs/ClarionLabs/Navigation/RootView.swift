import SwiftUI
import UserNotifications
import os

private let pushLog = Logger(subsystem: "com.clarionlabs.ios", category: "Push")

/// Root view that gates between auth flow and main app
struct RootView: View {
    @Environment(AppState.self) private var appState
    @Environment(AuthManager.self) private var authManager
    @Environment(APIClient.self) private var apiClient
    @Environment(FacilityContext.self) private var facilityContext

    /// APNs token cached locally until we have a valid session to register it with.
    /// Without this queue, an APNs callback before login → unauthenticated POST →
    /// silently dropped → user never receives pushes.
    @State private var pendingDeviceToken: String?
    @State private var registeredDeviceToken: String?

    /// Pending deep link captured before authentication completed. Replayed
    /// once isAuthenticated flips true, otherwise the user lands on a tab
    /// they didn't choose.
    @State private var pendingDeepLink: DeepLink?

    var body: some View {
        Group {
            if appState.isAuthenticated {
                MainTabView()
            } else {
                LoginView()
            }
        }
        .animation(.easeInOut(duration: 0.3), value: appState.isAuthenticated)
        .task {
            // On launch, if we have stored tokens, validate them
            if authManager.isAuthenticated && appState.currentUser == nil {
                await restoreSession()
            }
        }
        .onChange(of: appState.isAuthenticated) { _, isAuth in
            if isAuth {
                requestPushNotifications()
                flushPendingDeviceToken()
                flushPendingDeepLink()
                Task { await facilityContext.bootstrap(userType: appState.userType) }
            } else {
                // Logged out — drop the cached token so the *next* user's
                // login flushes a fresh registration even on the same token.
                registeredDeviceToken = nil
                facilityContext.clearOnLogout()
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: .didReceiveAPNsToken)) { notification in
            guard let token = notification.userInfo?["token"] as? String else { return }
            pendingDeviceToken = token
            if appState.isAuthenticated {
                flushPendingDeviceToken()
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: .didTapPushNotification)) { notification in
            guard let userInfo = notification.userInfo,
                  let link = DeepLinkRouter.parsePayload(userInfo) else { return }
            if appState.isAuthenticated {
                DeepLinkRouter.navigate(to: link, appState: appState)
            } else {
                pendingDeepLink = link
            }
        }
    }

    private func restoreSession() async {
        do {
            let profile = try await authManager.fetchProfile()
            appState.currentUser = profile
            appState.userType = authManager.userType
            appState.isAuthenticated = true
            // `.onChange(of: isAuthenticated)` doesn't fire when the value
            // was already true at launch, so bootstrap explicitly here too.
            await facilityContext.bootstrap(userType: authManager.userType)
        } catch {
            // Token expired or invalid — clear everything silently, show login
            authManager.localLogout()
            appState.isAuthenticated = false
            appState.currentUser = nil
            facilityContext.clearOnLogout()
        }
    }

    // MARK: - Push Notifications

    private func requestPushNotifications() {
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .badge, .sound]) { granted, error in
            if granted {
                DispatchQueue.main.async {
                    UIApplication.shared.registerForRemoteNotifications()
                }
            }
            if let error {
                pushLog.error("Authorization error: \(error.localizedDescription, privacy: .public)")
            }
        }
    }

    private func flushPendingDeviceToken() {
        guard let token = pendingDeviceToken else { return }
        guard registeredDeviceToken != token else { return }
        Task {
            await registerDeviceToken(token)
            await MainActor.run { registeredDeviceToken = token }
        }
    }

    private func flushPendingDeepLink() {
        guard let link = pendingDeepLink else { return }
        pendingDeepLink = nil
        DeepLinkRouter.navigate(to: link, appState: appState)
    }

    private func registerDeviceToken(_ token: String) async {
        let deviceId = UIDevice.current.identifierForVendor?.uuidString ?? UUID().uuidString
        do {
            try await apiClient.requestVoid(
                .registerDeviceToken(deviceToken: token, deviceId: deviceId)
            )
            pushLog.info("Device token registered with backend")
        } catch {
            pushLog.error("Failed to register device token: \(error.localizedDescription, privacy: .public)")
        }
    }
}

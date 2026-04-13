import SwiftUI
import UserNotifications

/// Root view that gates between auth flow and main app
struct RootView: View {
    @Environment(AppState.self) private var appState
    @Environment(AuthManager.self) private var authManager
    @Environment(APIClient.self) private var apiClient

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
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: .didReceiveAPNsToken)) { notification in
            if let token = notification.userInfo?["token"] as? String {
                Task { await registerDeviceToken(token) }
            }
        }
    }

    private func restoreSession() async {
        do {
            let profile = try await authManager.fetchProfile()
            appState.currentUser = profile
            appState.userType = authManager.userType
            appState.isAuthenticated = true
        } catch {
            // Token expired or invalid — clear everything silently, show login
            authManager.localLogout()
            appState.isAuthenticated = false
            appState.currentUser = nil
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
                print("[Push] Authorization error: \(error.localizedDescription)")
            }
        }
    }

    private func registerDeviceToken(_ token: String) async {
        let deviceId = UIDevice.current.identifierForVendor?.uuidString ?? UUID().uuidString
        do {
            try await apiClient.requestVoid(
                .registerDeviceToken(deviceToken: token, deviceId: deviceId)
            )
            print("[Push] Device token registered with backend")
        } catch {
            print("[Push] Failed to register device token: \(error.localizedDescription)")
        }
    }
}

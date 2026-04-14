import SwiftUI

@MainActor @Observable
final class SettingsViewModel {
    var profile: UserProfile?
    var isLoading = false
    var loadError: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) { self.apiClient = apiClient }

    func loadProfile() async {
        isLoading = true
        do {
            profile = try await apiClient.request(.saasProfile)
            loadError = nil
        } catch {
            DebugLog.write("saasProfile FAILED, trying fallback: \(error)", tag: "SETTINGS")
            do {
                profile = try await apiClient.request(.profile)
                loadError = nil
            } catch let fallbackError {
                DebugLog.write("profile fallback FAILED: \(fallbackError)", tag: "SETTINGS")
                loadError = fallbackError.localizedDescription
            }
        }
        isLoading = false
    }
}

struct SettingsView: View {
    @Environment(APIClient.self) private var apiClient
    @Environment(AppState.self) private var appState
    @Environment(AuthManager.self) private var authManager
    @State private var viewModel: SettingsViewModel?
    @State private var showChangePassword = false
    @State private var showLogoutConfirm = false
    @State private var showEnvironmentRestart = false

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                content(vm)
            } else {
                ProgressView().tint(Color.clCyan)
            }
        }
        .navigationTitle("Settings")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task {
            if viewModel == nil {
                let vm = SettingsViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.loadProfile()
            }
        }
    }

    @ViewBuilder
    private func content(_ vm: SettingsViewModel) -> some View {
        List {
            if let loadError = vm.loadError {
                Section {
                    ErrorBanner(
                        message: "Couldn't load profile: \(loadError)",
                        onRetry: { Task { await vm.loadProfile() } }
                    ) {
                        vm.loadError = nil
                    }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
                }
            }

            // Profile
            Section("Account") {
                if let profile = vm.profile {
                    profileRow("Name", "\(profile.firstName ?? "") \(profile.lastName ?? "")")
                    profileRow("Email", profile.email)
                    if let org = profile.companyName {
                        profileRow("Organization", org)
                    }
                    if let role = profile.role {
                        profileRow("Role", role.capitalized)
                    }
                } else if vm.loadError != nil {
                    Button {
                        Task { await vm.loadProfile() }
                    } label: {
                        Label("Retry", systemImage: "arrow.clockwise")
                            .foregroundStyle(Color.clCyan)
                    }
                }
            }
            .listRowBackground(Color.clSurface)

            // Subscription
            if let profile = vm.profile {
                Section("Subscription") {
                    if let days = profile.trialDaysRemaining, days > 0 {
                        HStack {
                            Image(systemName: "clock")
                                .foregroundStyle(Color.clWarning)
                            Text("Trial: \(days) days remaining")
                                .foregroundStyle(Color.clWarning)
                        }
                    }
                    if let tier = profile.subscriptionTier {
                        profileRow("Plan", tier.capitalized)
                    }
                }
                .listRowBackground(Color.clSurface)
            }

            // Organization — mirrors web SaaSUnifiedSettings tabs.
            // Role gating: viewers hidden from Connections/Facility/Preferences/Usage;
            // Team + Billing are admin-only.
            Section("Organization") {
                if !appState.isViewer {
                    NavigationLink {
                        ConnectionsView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "link")
                                .foregroundStyle(Color.clCyan)
                            Text("Connections")
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }

                    NavigationLink {
                        FacilityConfigView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "cross.case")
                                .foregroundStyle(Color.clCyan)
                            Text("Facility / B.E.N.")
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }

                    NavigationLink {
                        PreferencesView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "slider.horizontal.3")
                                .foregroundStyle(Color.clCyan)
                            Text("Preferences")
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }

                    NavigationLink {
                        UsageView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "chart.bar.fill")
                                .foregroundStyle(Color.clCyan)
                            Text("Usage")
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }
                }

                NavigationLink {
                    TeamManagementView()
                } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "person.2")
                            .foregroundStyle(Color.clCyan)
                        Text("Team Management")
                            .foregroundStyle(Color.clTextPrimary)
                    }
                }
            }
            .listRowBackground(Color.clSurface)

            // Admin — Billing + Invitations (owner/admin only)
            if appState.isAdmin {
                Section("Admin") {
                    NavigationLink {
                        BillingView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "creditcard")
                                .foregroundStyle(Color.clCyan)
                            Text("Billing")
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }

                    NavigationLink {
                        InvitationsView()
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "envelope")
                                .foregroundStyle(Color.clCyan)
                            Text("Invitations")
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }
                }
                .listRowBackground(Color.clSurface)
            }

            // Security
            Section("Security") {
                Button {
                    showChangePassword = true
                } label: {
                    HStack {
                        Image(systemName: "lock")
                            .foregroundStyle(Color.clCyan)
                        Text("Change Password")
                            .foregroundStyle(Color.clTextPrimary)
                    }
                }
            }
            .listRowBackground(Color.clSurface)

            // Developer
            Section("Developer") {
                HStack {
                    Image(systemName: "server.rack")
                        .foregroundStyle(APIEnvironment.current == .staging ? Color.clWarning : Color.clGreen)
                    Picker("Environment", selection: Binding(
                        get: { APIEnvironment.current },
                        set: { newEnv in
                            APIEnvironment.current = newEnv
                            showEnvironmentRestart = true
                        }
                    )) {
                        ForEach(APIEnvironment.allCases, id: \.self) { env in
                            Text(env.displayName).tag(env)
                        }
                    }
                    .foregroundStyle(Color.clTextPrimary)
                }
            }
            .listRowBackground(Color.clSurface)

            // App Info
            Section("App") {
                profileRow("Version", Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0")
                profileRow("Build", Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "1")
                profileRow("Environment", APIEnvironment.current.displayName)
            }
            .listRowBackground(Color.clSurface)

            // Logout
            Section {
                Button {
                    showLogoutConfirm = true
                } label: {
                    HStack {
                        Image(systemName: "rectangle.portrait.and.arrow.right")
                            .foregroundStyle(Color.clError)
                        Text("Sign Out")
                            .foregroundStyle(Color.clError)
                    }
                }
            }
            .listRowBackground(Color.clSurface)
        }
        .scrollContentBackground(.hidden)
        .sheet(isPresented: $showChangePassword) {
            ChangePasswordView(apiClient: apiClient)
        }
        .alert("Sign Out", isPresented: $showLogoutConfirm) {
            Button("Cancel", role: .cancel) {}
            Button("Sign Out", role: .destructive) {
                Task {
                    await authManager.logout()
                    appState.handleLogout()
                }
            }
        } message: {
            Text("Are you sure you want to sign out?")
        }
        .alert("Environment Changed", isPresented: $showEnvironmentRestart) {
            Button("Sign Out & Switch") {
                Task {
                    await authManager.logout()
                    appState.handleLogout()
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Switching to \(APIEnvironment.current.displayName). You'll need to sign in again.")
        }
    }

    @ViewBuilder
    private func profileRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
            Spacer()
            Text(value)
                .font(.subheadline)
                .foregroundStyle(Color.clTextPrimary)
        }
    }
}

// MARK: - Change Password

struct ChangePasswordView: View {
    let apiClient: APIClient
    @Environment(\.dismiss) private var dismiss
    @State private var currentPassword = ""
    @State private var newPassword = ""
    @State private var confirmPassword = ""
    @State private var error: String?
    @State private var isSaving = false

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    Section {
                        SecureField("Current Password", text: $currentPassword)
                            .foregroundStyle(Color.clTextPrimary)
                        SecureField("New Password", text: $newPassword)
                            .foregroundStyle(Color.clTextPrimary)
                        SecureField("Confirm Password", text: $confirmPassword)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                    .listRowBackground(Color.clSurface)

                    if let error {
                        Text(error)
                            .foregroundStyle(Color.clError)
                            .font(.caption)
                            .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("Change Password")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Save") { Task { await save() } }
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clCyan)
                        .disabled(isSaving || newPassword.isEmpty || newPassword != confirmPassword)
                }
            }
        }
    }

    private func save() async {
        guard newPassword == confirmPassword else {
            error = "Passwords don't match"
            return
        }
        isSaving = true
        do {
            try await apiClient.requestVoid(.changePassword(currentPassword: currentPassword, newPassword: newPassword))
            Haptics.success()
            dismiss()
        } catch {
            self.error = error.localizedDescription
        }
        isSaving = false
    }
}

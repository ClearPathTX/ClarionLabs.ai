import SwiftUI

/// Main 5-tab navigation with dark theme styling
struct MainTabView: View {
    @Environment(AppState.self) private var appState
    @Environment(APIClient.self) private var apiClient

    var body: some View {
        @Bindable var state = appState

        Group {
            if appState.isInternalUser {
                internalTabView
            } else {
                saasTabView
            }
        }
        .task {
            await pollNotifications()
        }
    }

    // MARK: - Notification Polling (30s interval)

    private func pollNotifications() async {
        while !Task.isCancelled {
            do {
                let stats: NotificationStats = try await apiClient.request(.notificationStats)
                appState.unreadNotificationCount = stats.unread
            } catch {
                // Silently ignore — badge just won't update this cycle
            }
            try? await Task.sleep(for: .seconds(30))
        }
    }

    // MARK: - SaaS User Tabs (Command Center hub + limited features)

    @ViewBuilder
    private var saasTabView: some View {
        @Bindable var state = appState
        TabView(selection: $state.selectedTab) {
            CommandCenterView()
                .tabItem { Label("Dashboard", systemImage: "chart.bar.fill") }
                .tag(AppTab.dashboard)

            CRMLeadListView()
                .tabItem { Label("CRM", systemImage: "person.2.fill") }
                .tag(AppTab.crm)

            BENTabView()
                .tabItem { Label("B.E.N.", systemImage: "cross.case.fill") }
                .tag(AppTab.ben)

            MoreView()
                .tabItem { Label("More", systemImage: "ellipsis.circle.fill") }
                .tag(AppTab.more)
                .badge(appState.unreadNotificationCount)
        }
        .tint(Color.clCyan)
        .preferredColorScheme(.dark)
    }

    // MARK: - Internal User Tabs (full access, all features)

    @ViewBuilder
    private var internalTabView: some View {
        @Bindable var state = appState
        TabView(selection: $state.selectedTab) {
            InternalDashboardView()
                .tabItem { Label("Home", systemImage: "house.fill") }
                .tag(AppTab.dashboard)

            CRMLeadListView()
                .tabItem { Label("CRM", systemImage: "person.2.fill") }
                .tag(AppTab.crm)

            NavigationStack {
                AnalystChatView()
            }
            .tabItem { Label("Analyst", systemImage: "brain") }
            .tag(AppTab.analyst)

            BENTabView()
                .tabItem { Label("B.E.N.", systemImage: "cross.case.fill") }
                .tag(AppTab.ben)

            InternalMoreView()
                .tabItem { Label("More", systemImage: "ellipsis.circle.fill") }
                .tag(AppTab.more)
                .badge(appState.unreadNotificationCount)
        }
        .tint(Color.clWarning)
        .preferredColorScheme(.dark)
    }
}

// MARK: - Placeholder Views (replaced in later phases)

struct DashboardTabPlaceholder: View {
    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                VStack(spacing: 16) {
                    Image(systemName: "chart.bar.fill")
                        .font(.system(size: 48))
                        .foregroundStyle(LinearGradient.clPrimaryGradient)
                        .shadow(color: Color.clCyan.opacity(0.5), radius: 15)
                    Text("Dashboard")
                        .font(.title2)
                        .fontWeight(.bold)
                        .foregroundStyle(Color.clTextPrimary)
                    Text("SynthReport, CTM, and Google Ads")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            .navigationTitle("Dashboard")
            .toolbarColorScheme(.dark, for: .navigationBar)
        }
    }
}

struct CRMTabPlaceholder: View {
    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                VStack(spacing: 16) {
                    Image(systemName: "person.2.fill")
                        .font(.system(size: 48))
                        .foregroundStyle(LinearGradient.clPrimaryGradient)
                        .shadow(color: Color.clCyan.opacity(0.5), radius: 15)
                    Text("CRM")
                        .font(.title2)
                        .fontWeight(.bold)
                        .foregroundStyle(Color.clTextPrimary)
                    Text("Lead management coming soon")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            .navigationTitle("CRM")
            .toolbarColorScheme(.dark, for: .navigationBar)
        }
    }
}

struct MessagesTabPlaceholder: View {
    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                VStack(spacing: 16) {
                    Image(systemName: "message.fill")
                        .font(.system(size: 48))
                        .foregroundStyle(LinearGradient.clPrimaryGradient)
                        .shadow(color: Color.clCyan.opacity(0.5), radius: 15)
                    Text("Messages")
                        .font(.title2)
                        .fontWeight(.bold)
                        .foregroundStyle(Color.clTextPrimary)
                    Text("Team, SMS & Messenger")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            .navigationTitle("Messages")
            .toolbarColorScheme(.dark, for: .navigationBar)
        }
    }
}

struct BENTabPlaceholder: View {
    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                VStack(spacing: 16) {
                    Image(systemName: "cross.case.fill")
                        .font(.system(size: 48))
                        .foregroundStyle(LinearGradient.clPrimaryGradient)
                        .shadow(color: Color.clCyan.opacity(0.5), radius: 15)
                    Text("B.E.N.")
                        .font(.title2)
                        .fontWeight(.bold)
                        .foregroundStyle(Color.clTextPrimary)
                    Text("Insurance eligibility navigator")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            .navigationTitle("B.E.N.")
            .toolbarColorScheme(.dark, for: .navigationBar)
        }
    }
}

enum MoreDestination: Hashable {
    case notifications(focusId: Int?)
    case messages
}

struct MoreView: View {
    @Environment(AppState.self) private var appState
    @Environment(AuthManager.self) private var authManager
    @State private var destination: MoreDestination?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    Section {
                        NavigationLink {
                            AnalystChatView()
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "brain")
                                    .foregroundStyle(Color.clCyan)
                                Text("AI Analyst")
                                    .foregroundStyle(Color.clTextPrimary)
                            }
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            NotificationListView()
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "bell")
                                    .foregroundStyle(Color.clCyan)
                                Text("Notifications")
                                    .foregroundStyle(Color.clTextPrimary)
                                Spacer()
                                if appState.unreadNotificationCount > 0 {
                                    Text("\(appState.unreadNotificationCount)")
                                        .font(.caption2)
                                        .fontWeight(.bold)
                                        .foregroundStyle(.white)
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 2)
                                        .background(Color.clPrimary)
                                        .clipShape(Capsule())
                                }
                            }
                        }
                        .listRowBackground(Color.clSurface)
                    }

                    Section {
                        NavigationLink {
                            DataSyncDashboardView()
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "arrow.triangle.2.circlepath")
                                    .foregroundStyle(Color.clCyan)
                                Text("Data Sync")
                                    .foregroundStyle(Color.clTextPrimary)
                            }
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            SettingsView()
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "gear")
                                    .foregroundStyle(Color.clCyan)
                                Text("Settings")
                                    .foregroundStyle(Color.clTextPrimary)
                            }
                        }
                        .listRowBackground(Color.clSurface)
                    }

                    Section {
                        Button {
                            Task {
                                await authManager.logout()
                                appState.handleLogout()
                            }
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "rectangle.portrait.and.arrow.right")
                                    .foregroundStyle(Color.clError)
                                Text("Sign Out")
                                    .foregroundStyle(Color.clError)
                            }
                        }
                        .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("More")
            .toolbarColorScheme(.dark, for: .navigationBar)
            .navigationDestination(item: $destination) { dest in
                switch dest {
                case .notifications(let focusId): NotificationListView(focusId: focusId)
                case .messages: EmptyView() // SaaS users don't have Messages
                }
            }
            .task { consumeDeepLink() }
            .onChange(of: appState.deepLinkPending) { _, _ in consumeDeepLink() }
        }
    }

    private func consumeDeepLink() {
        guard let pending = appState.deepLinkPending else { return }
        switch pending {
        case .notification(let id):
            destination = .notifications(focusId: id)
            appState.deepLinkPending = nil
        case .conversation:
            // SaaS users have no messaging surface — clear the pending link
            // instead of leaving it to haunt a future screen.
            appState.deepLinkPending = nil
        default:
            break
        }
    }
}

// MARK: - Internal More View (extra tools for internal users)

struct InternalMoreView: View {
    @Environment(AppState.self) private var appState
    @Environment(AuthManager.self) private var authManager
    @State private var destination: MoreDestination?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    Section("Communication") {
                        NavigationLink {
                            MessagesTabView()
                        } label: {
                            moreRow("Messages", icon: "message.fill", color: .blue)
                        }
                        .listRowBackground(Color.clSurface)
                    }

                    Section("Dashboards") {
                        NavigationLink {
                            DashboardPickerView(initialDashboard: .synthReport)
                        } label: {
                            moreRow("SynthReport", icon: "chart.pie", color: .clGreen)
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            DashboardPickerView(initialDashboard: .ctm)
                        } label: {
                            moreRow("CTM Dashboard", icon: "phone.fill", color: .cyan)
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            DashboardPickerView(initialDashboard: .googleAds)
                        } label: {
                            moreRow("Google Ads", icon: "magnifyingglass", color: .clPrimary)
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            DashboardPickerView(initialDashboard: .metaAds)
                        } label: {
                            moreRow("Meta Ads", icon: "f.cursive.circle", color: .purple)
                        }
                        .listRowBackground(Color.clSurface)
                    }

                    Section("System") {
                        NavigationLink {
                            DataSyncDashboardView()
                        } label: {
                            moreRow("Data Sync", icon: "arrow.triangle.2.circlepath", color: .clCyan)
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            NotificationListView()
                        } label: {
                            HStack {
                                moreRow("Notifications", icon: "bell.fill", color: .yellow)
                                Spacer()
                                if appState.unreadNotificationCount > 0 {
                                    Text("\(appState.unreadNotificationCount)")
                                        .font(.caption2)
                                        .fontWeight(.bold)
                                        .foregroundStyle(.white)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(Color.clWarning)
                                        .clipShape(Capsule())
                                }
                            }
                        }
                        .listRowBackground(Color.clSurface)

                        NavigationLink {
                            SettingsView()
                        } label: {
                            moreRow("Settings", icon: "gear", color: .gray)
                        }
                        .listRowBackground(Color.clSurface)
                    }

                    Section {
                        Button {
                            Task {
                                await authManager.logout()
                                appState.handleLogout()
                            }
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: "rectangle.portrait.and.arrow.right")
                                    .foregroundStyle(Color.clError)
                                Text("Sign Out")
                                    .foregroundStyle(Color.clError)
                            }
                        }
                        .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("More")
            .toolbarColorScheme(.dark, for: .navigationBar)
            .navigationDestination(item: $destination) { dest in
                switch dest {
                case .notifications(let focusId): NotificationListView(focusId: focusId)
                case .messages: MessagesTabView()
                }
            }
            .task { consumeDeepLink() }
            .onChange(of: appState.deepLinkPending) { _, _ in consumeDeepLink() }
        }
    }

    private func consumeDeepLink() {
        guard let pending = appState.deepLinkPending else { return }
        switch pending {
        case .notification(let id):
            destination = .notifications(focusId: id)
            appState.deepLinkPending = nil
        case .conversation:
            destination = .messages
            // Leave deepLinkPending — MessagesTabView will consume it
        default:
            break
        }
    }

    @ViewBuilder
    private func moreRow(_ title: String, icon: String, color: Color) -> some View {
        HStack(spacing: 12) {
            Image(systemName: icon)
                .foregroundStyle(color)
                .frame(width: 20)
            Text(title)
                .foregroundStyle(Color.clTextPrimary)
        }
    }
}

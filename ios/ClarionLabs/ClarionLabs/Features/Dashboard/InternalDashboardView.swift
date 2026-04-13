import SwiftUI

/// Internal user dashboard — full feature access, no subscription limits.
/// Internal users see everything: all dashboards, CRM, Auto-Dialer, Database, etc.
struct InternalDashboardView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 20) {
                        welcomeHeader

                        // Quick access — dashboards
                        sectionHeader("Dashboards", icon: "chart.bar.fill")

                        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                            NavigationLink { DashboardPickerView(initialDashboard: .synthReport) } label: {
                                internalCard(title: "SynthReport", icon: "chart.pie", color: .clGreen)
                            }
                            NavigationLink { DashboardPickerView(initialDashboard: .googleAds) } label: {
                                internalCard(title: "Google Ads", icon: "magnifyingglass", color: .clPrimary)
                            }
                            NavigationLink { DashboardPickerView(initialDashboard: .metaAds) } label: {
                                internalCard(title: "Meta Ads", icon: "f.cursive.circle", color: .purple)
                            }
                            NavigationLink { DashboardPickerView(initialDashboard: .ctm) } label: {
                                internalCard(title: "CTM", icon: "phone.fill", color: .cyan)
                            }
                        }

                        // Tools
                        sectionHeader("Tools", icon: "wrench.and.screwdriver.fill")

                        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                            NavigationLink { AnalystChatView() } label: {
                                internalCard(title: "AI Analyst", icon: "brain", color: .clCyan)
                            }
                            NavigationLink { CRMLeadListView() } label: {
                                internalCard(title: "CRM", icon: "person.2.fill", color: .orange)
                            }
                            NavigationLink { BENTabView() } label: {
                                internalCard(title: "B.E.N.", icon: "cross.case.fill", color: .pink)
                            }
                            NavigationLink { MessagesTabView() } label: {
                                internalCard(title: "Messages", icon: "message.fill", color: .blue)
                            }
                        }

                        // Admin
                        sectionHeader("Admin", icon: "shield.fill")

                        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                            NavigationLink { NotificationListView() } label: {
                                internalCard(title: "Notifications", icon: "bell.fill", color: .yellow)
                            }
                            NavigationLink { SettingsView() } label: {
                                internalCard(title: "Settings", icon: "gear", color: .gray)
                            }
                        }
                    }
                    .padding(16)
                }
            }
            .navigationTitle("ClarionLabs")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    NavigationLink {
                        SettingsView()
                    } label: {
                        Circle()
                            .fill(Color.clWarning)
                            .frame(width: 32, height: 32)
                            .overlay(
                                Text(appState.currentUser?.initials ?? "A")
                                    .font(.caption2)
                                    .fontWeight(.bold)
                                    .foregroundStyle(.white)
                            )
                    }
                }
            }
        }
    }

    // MARK: - Welcome

    private var welcomeHeader: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    Image(systemName: "shield.checkered")
                        .foregroundStyle(Color.clWarning)
                        .font(.caption)
                    Text("INTERNAL")
                        .font(.caption2)
                        .fontWeight(.bold)
                        .tracking(1)
                        .foregroundStyle(Color.clWarning)
                }
                Text(appState.currentUser?.displayName ?? "Admin")
                    .font(.title2)
                    .fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)
            }
            Spacer()
        }
    }

    // MARK: - Section Header

    @ViewBuilder
    private func sectionHeader(_ title: String, icon: String) -> some View {
        HStack(spacing: 6) {
            Image(systemName: icon)
                .font(.caption)
                .foregroundStyle(Color.clTextTertiary)
            Text(title)
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clTextSecondary)
            Spacer()
        }
    }

    // MARK: - Internal Card

    @ViewBuilder
    private func internalCard(title: String, icon: String, color: Color) -> some View {
        HStack(spacing: 10) {
            Image(systemName: icon)
                .font(.system(size: 16))
                .foregroundStyle(color)
                .frame(width: 32, height: 32)
                .background(color.opacity(0.15))
                .clipShape(RoundedRectangle(cornerRadius: 8))

            Text(title)
                .font(.subheadline)
                .fontWeight(.medium)
                .foregroundStyle(Color.clTextPrimary)

            Spacer()

            Image(systemName: "chevron.right")
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }
}

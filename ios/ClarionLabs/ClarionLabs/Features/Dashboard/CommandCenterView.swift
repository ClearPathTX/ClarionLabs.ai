import SwiftUI

struct CommandCenterView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 20) {
                        // Trial banner (if applicable)
                        trialBanner

                        // Welcome header
                        welcomeHeader

                        // AI Analyst — hero card
                        NavigationLink {
                            AnalystChatView()
                        } label: {
                            heroCard
                        }

                        // Analytics & Data section
                        sectionHeader("Analytics & Data", icon: "chart.bar.xaxis")

                        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                            featureLink(
                                destination: DashboardPickerView(initialDashboard: .googleAds),
                                title: "Google Ads",
                                subtitle: "Real-time KPIs & metrics",
                                icon: "magnifyingglass",
                                gradientColors: [Color(red: 0.06, green: 0.36, blue: 0.93), Color(red: 0.2, green: 0.52, blue: 1.0)]
                            )

                            featureLink(
                                destination: DashboardPickerView(initialDashboard: .metaAds),
                                title: "Meta Ads",
                                subtitle: "Facebook & Instagram",
                                icon: "f.cursive.circle",
                                gradientColors: [Color(red: 0.35, green: 0.15, blue: 0.85), Color(red: 0.55, green: 0.3, blue: 0.95)]
                            )

                            featureLink(
                                destination: DashboardPickerView(initialDashboard: .ctm),
                                title: "CTM",
                                subtitle: "Call tracking analytics",
                                icon: "phone.fill",
                                gradientColors: [Color(red: 0.0, green: 0.55, blue: 0.55), Color(red: 0.0, green: 0.75, blue: 0.75)]
                            )

                            featureLink(
                                destination: DashboardPickerView(initialDashboard: .synthReport),
                                title: "SynthReport",
                                subtitle: "Unified performance",
                                icon: "chart.pie",
                                gradientColors: [Color(red: 0.1, green: 0.6, blue: 0.35), Color(red: 0.15, green: 0.8, blue: 0.5)]
                            )
                        }

                        // Modules section
                        sectionHeader("Modules", icon: "square.grid.2x2")

                        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                            featureLink(
                                destination: CRMLeadListView(),
                                title: "CRM",
                                subtitle: "Lead management",
                                icon: "person.2.fill",
                                gradientColors: [Color(red: 0.85, green: 0.4, blue: 0.08), Color(red: 0.95, green: 0.55, blue: 0.15)]
                            )

                            featureLink(
                                destination: BENTabView(),
                                title: "B.E.N.",
                                subtitle: "Insurance eligibility",
                                icon: "cross.case.fill",
                                gradientColors: [Color(red: 0.75, green: 0.15, blue: 0.4), Color(red: 0.9, green: 0.3, blue: 0.55)]
                            )
                        }
                    }
                    .padding(16)
                    .padding(.bottom, 20)
                }
            }
            .navigationTitle("Command Center")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    NavigationLink {
                        SettingsView()
                    } label: {
                        profileAvatar
                    }
                }
            }
        }
    }

    // MARK: - Trial Banner

    @ViewBuilder
    private var trialBanner: some View {
        if let days = appState.currentUser?.trialDaysRemaining, days > 0 {
            HStack(spacing: 8) {
                Image(systemName: "clock.fill")
                    .font(.caption)
                Text("Trial: \(days) days remaining")
                    .font(.caption)
                    .fontWeight(.medium)
                Spacer()
                Text("Upgrade")
                    .font(.caption)
                    .fontWeight(.bold)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(Color.white.opacity(0.2))
                    .clipShape(Capsule())
            }
            .foregroundStyle(.white)
            .padding(12)
            .background(
                LinearGradient(
                    colors: [Color.clWarning, Color.clWarning.opacity(0.8)],
                    startPoint: .leading,
                    endPoint: .trailing
                )
            )
            .clipShape(RoundedRectangle(cornerRadius: 10))
        } else if appState.currentUser?.isTrialExpired == true {
            HStack(spacing: 8) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.caption)
                Text("Trial expired")
                    .font(.caption)
                    .fontWeight(.medium)
                Spacer()
                Text("Upgrade")
                    .font(.caption)
                    .fontWeight(.bold)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(Color.white.opacity(0.2))
                    .clipShape(Capsule())
            }
            .foregroundStyle(.white)
            .padding(12)
            .background(Color.clError)
            .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    // MARK: - Welcome Header

    private var welcomeHeader: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text("Welcome back,")
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextSecondary)
                Text(displayName)
                    .font(.title2)
                    .fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)
                if let org = appState.currentOrgName, !org.isEmpty {
                    HStack(spacing: 4) {
                        Image(systemName: "building.2.fill")
                            .font(.caption2)
                        Text(org)
                            .font(.caption)
                    }
                    .foregroundStyle(Color.clCyan)
                }
            }
            Spacer()
        }
    }

    private var displayName: String {
        if let user = appState.currentUser {
            if let first = user.firstName, !first.isEmpty {
                if let last = user.lastName, !last.isEmpty {
                    return "\(first) \(last)"
                }
                return first
            }
            // Fall back to email prefix
            return user.email.components(separatedBy: "@").first ?? user.email
        }
        return "User"
    }

    // MARK: - Hero Card (AI Analyst)

    private var heroCard: some View {
        HStack(spacing: 16) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 6) {
                    Image(systemName: "brain")
                        .font(.caption)
                    Text("AI-POWERED")
                        .font(.caption2)
                        .fontWeight(.bold)
                        .tracking(1)
                }
                .foregroundStyle(Color.clCyan)

                Text("Clarion")
                    .font(.title)
                    .fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)

                Text("Conversational AI for instant campaign insights")
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
                    .lineLimit(2)
            }

            Spacer()

            ZStack {
                // Outer glow
                Circle()
                    .fill(
                        RadialGradient(
                            colors: [Color.clCyan.opacity(0.25), Color.clPrimary.opacity(0.08), .clear],
                            center: .center,
                            startRadius: 5,
                            endRadius: 45
                        )
                    )
                    .frame(width: 90, height: 90)

                // Inner glow
                Circle()
                    .fill(Color.clCyan.opacity(0.1))
                    .frame(width: 56, height: 56)

                Image(systemName: "brain")
                    .font(.system(size: 28))
                    .foregroundStyle(LinearGradient.clPrimaryGradient)
            }
        }
        .padding(20)
        .background(
            RoundedRectangle(cornerRadius: 16)
                .fill(
                    LinearGradient(
                        colors: [Color.clSurface, Color.clNavy700.opacity(0.5)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 16)
                        .stroke(
                            LinearGradient(
                                colors: [Color.clCyan.opacity(0.5), Color.clPrimary.opacity(0.3), Color.clCyan.opacity(0.1)],
                                startPoint: .topLeading,
                                endPoint: .bottomTrailing
                            ),
                            lineWidth: 1.5
                        )
                )
                .shadow(color: Color.clCyan.opacity(0.15), radius: 12, y: 4)
        )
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

    // MARK: - Feature Card with NavigationLink

    @ViewBuilder
    private func featureLink<D: View>(destination: D, title: String, subtitle: String, icon: String, gradientColors: [Color]) -> some View {
        NavigationLink {
            destination
        } label: {
            featureCard(title: title, subtitle: subtitle, icon: icon, gradientColors: gradientColors)
        }
    }

    @ViewBuilder
    private func featureCard(title: String, subtitle: String, icon: String, gradientColors: [Color]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            ZStack {
                Circle()
                    .fill(LinearGradient(colors: gradientColors, startPoint: .topLeading, endPoint: .bottomTrailing))
                    .frame(width: 42, height: 42)
                    .shadow(color: gradientColors[0].opacity(0.4), radius: 6, y: 2)

                Image(systemName: icon)
                    .font(.system(size: 18))
                    .foregroundStyle(.white)
            }

            Text(title)
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clTextPrimary)

            Text(subtitle)
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
                .lineLimit(2)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .background(
            RoundedRectangle(cornerRadius: 14)
                .fill(Color.clSurface)
                .overlay(
                    RoundedRectangle(cornerRadius: 14)
                        .stroke(
                            LinearGradient(
                                colors: [gradientColors[0].opacity(0.3), Color.clBorder.opacity(0.3)],
                                startPoint: .topLeading,
                                endPoint: .bottomTrailing
                            ),
                            lineWidth: 1
                        )
                )
                .shadow(color: gradientColors[0].opacity(0.08), radius: 8, y: 3)
        )
    }

    // MARK: - Profile Avatar

    private var profileAvatar: some View {
        let initials = appState.currentUser?.initials ?? String(displayName.prefix(1)).uppercased()
        return Circle()
            .fill(LinearGradient.clPrimaryGradient)
            .frame(width: 32, height: 32)
            .overlay(
                Text(initials)
                    .font(.caption2)
                    .fontWeight(.bold)
                    .foregroundStyle(.white)
            )
    }
}

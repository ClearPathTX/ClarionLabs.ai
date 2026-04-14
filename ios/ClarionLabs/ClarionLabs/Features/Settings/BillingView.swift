import SwiftUI
import SafariServices

/// Admin-only billing screen. Mirrors web SaaSAdminConsole billing tab:
/// subscription status + "Manage Billing" button that opens Stripe's hosted
/// Customer Portal in a SafariView, plus a history list.
struct BillingView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var subscription: SubscriptionStatus?
    @State private var history: [BillingEvent] = []
    @State private var isLoading = true
    @State private var loadError: String?
    @State private var portalURL: URL?
    @State private var portalError: String?
    @State private var isOpeningPortal = false

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if isLoading {
                ProgressView().tint(Color.clCyan)
            } else {
                content
            }
        }
        .navigationTitle("Billing")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await load() }
        .refreshable { await load() }
        .sheet(item: $portalURL) { url in
            SafariView(url: url)
                .ignoresSafeArea()
        }
    }

    @ViewBuilder
    private var content: some View {
        List {
            if let loadError {
                Section {
                    Text(loadError)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }
                .listRowBackground(Color.clError.opacity(0.1))
            }

            if let sub = subscription {
                Section("Current Plan") {
                    row("Plan", sub.subscriptionTier.capitalized)
                    row("Status", sub.subscriptionStatus.capitalized, color: statusColor(sub.subscriptionStatus))
                    if let renew = sub.currentPeriodEnd {
                        row("Renews", renew.formatted(date: .abbreviated, time: .omitted))
                    }
                    if sub.cancelAtPeriodEnd {
                        row("Cancels at period end", "Yes", color: Color.clWarning)
                    }
                }
                .listRowBackground(Color.clSurface)
            }

            Section {
                Button {
                    Task { await openPortal() }
                } label: {
                    HStack {
                        Image(systemName: "creditcard")
                            .foregroundStyle(Color.clCyan)
                        Text(isOpeningPortal ? "Opening Stripe Portal…" : "Manage Billing in Stripe")
                            .foregroundStyle(Color.clTextPrimary)
                        Spacer()
                        if isOpeningPortal {
                            ProgressView().scaleEffect(0.8)
                        } else {
                            Image(systemName: "arrow.up.right.square")
                                .foregroundStyle(Color.clTextSecondary)
                        }
                    }
                }
                .disabled(isOpeningPortal)
                if let portalError {
                    Text(portalError)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }
            } footer: {
                Text("Update card, download invoices, or cancel in Stripe's hosted portal.")
                    .foregroundStyle(Color.clTextTertiary)
            }
            .listRowBackground(Color.clSurface)

            if !history.isEmpty {
                Section("Billing History") {
                    ForEach(history) { event in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(event.eventType.replacingOccurrences(of: "_", with: " ").capitalized)
                                    .font(.subheadline)
                                    .foregroundStyle(Color.clTextPrimary)
                                Text(event.createdAt.formatted(date: .abbreviated, time: .shortened))
                                    .font(.caption2)
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                            Spacer()
                            VStack(alignment: .trailing, spacing: 2) {
                                Text(event.amountDollars)
                                    .font(.subheadline)
                                    .foregroundStyle(Color.clTextPrimary)
                                if let status = event.status {
                                    Text(status.capitalized)
                                        .font(.caption2)
                                        .foregroundStyle(statusColor(status))
                                }
                            }
                        }
                    }
                }
                .listRowBackground(Color.clSurface)
            }
        }
        .scrollContentBackground(.hidden)
    }

    @ViewBuilder
    private func row(_ label: String, _ value: String, color: Color = .clTextPrimary) -> some View {
        HStack {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
            Spacer()
            Text(value)
                .font(.subheadline)
                .foregroundStyle(color)
        }
    }

    private func statusColor(_ status: String) -> Color {
        switch status.lowercased() {
        case "active", "succeeded", "paid", "trialing": return .clGreen
        case "past_due", "failed", "unpaid": return .clError
        case "canceled", "cancelled": return .clTextSecondary
        default: return .clTextPrimary
        }
    }

    private func load() async {
        isLoading = true
        loadError = nil
        async let subTask: SubscriptionStatus? = try? await apiClient.request(.billingSubscription)
        async let histTask: [BillingEvent] = (try? await apiClient.request(.billingHistory)) ?? []
        let (sub, hist) = await (subTask, histTask)
        subscription = sub
        history = hist
        if sub == nil {
            loadError = "Couldn't load subscription. You may not have a billing account yet."
        }
        isLoading = false
    }

    private func openPortal() async {
        isOpeningPortal = true
        portalError = nil
        do {
            let returnURL = "https://www.clarionlabs.ai/saas/settings"
            let response: PortalSessionResponse = try await apiClient.request(
                .billingCustomerPortal(returnUrl: returnURL)
            )
            if let url = URL(string: response.portalUrl) {
                portalURL = url
            } else {
                portalError = "Invalid portal URL."
            }
        } catch {
            portalError = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isOpeningPortal = false
    }
}

// MARK: - URL Identifiable (for .sheet(item:))

extension URL: @retroactive Identifiable {
    public var id: String { absoluteString }
}

// MARK: - SafariView

struct SafariView: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> SFSafariViewController {
        let config = SFSafariViewController.Configuration()
        config.entersReaderIfAvailable = false
        let vc = SFSafariViewController(url: url, configuration: config)
        vc.preferredControlTintColor = UIColor(Color.clCyan)
        return vc
    }

    func updateUIViewController(_ uiViewController: SFSafariViewController, context: Context) {}
}

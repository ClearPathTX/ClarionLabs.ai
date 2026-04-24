import SwiftUI

/// Admin-only pending invitations screen. Mirrors web SaaSTeamManagement invitations tab.
struct InvitationsView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var invitations: [OrgInvitation] = []
    @State private var isLoading = true
    @State private var loadError: String?
    @State private var showInviteSheet = false
    @State private var revokingId: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            if isLoading && invitations.isEmpty {
                ProgressView().tint(Color.clCyan)
            } else {
                content
            }
        }
        .navigationTitle("Invitations")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    showInviteSheet = true
                } label: {
                    Image(systemName: "plus")
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
        .task { await load() }
        .refreshable { await load() }
        .sheet(isPresented: $showInviteSheet) {
            InviteSheet(onInvited: {
                Task { await load() }
            })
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

            if invitations.isEmpty {
                Section {
                    VStack(spacing: 8) {
                        Image(systemName: "envelope.open")
                            .font(.largeTitle)
                            .foregroundStyle(Color.clTextSecondary)
                        Text("No pending invitations")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 32)
                }
                .listRowBackground(Color.clSurface)
            } else {
                Section("Pending") {
                    ForEach(invitations) { inv in
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(inv.email)
                                    .font(.subheadline)
                                    .foregroundStyle(Color.clTextPrimary)
                                HStack(spacing: 6) {
                                    Text(inv.role?.capitalized ?? "Member")
                                        .font(.caption2)
                                        .foregroundStyle(Color.clCyan)
                                    if let expires = inv.expiresAtDate {
                                        Text("• expires \(expires, format: .dateTime.month().day())")
                                            .font(.caption2)
                                            .foregroundStyle(Color.clTextSecondary)
                                    }
                                }
                            }
                            Spacer()
                            Button(role: .destructive) {
                                Task { await revoke(inv) }
                            } label: {
                                if revokingId == inv.id {
                                    ProgressView().scaleEffect(0.8)
                                } else {
                                    Image(systemName: "xmark.circle")
                                        .foregroundStyle(Color.clError)
                                }
                            }
                            .buttonStyle(.borderless)
                        }
                    }
                }
                .listRowBackground(Color.clSurface)
            }
        }
        .scrollContentBackground(.hidden)
    }

    private func load() async {
        isLoading = true
        loadError = nil
        do {
            invitations = try await apiClient.request(.teamInvitations)
        } catch {
            loadError = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isLoading = false
    }

    private func revoke(_ inv: OrgInvitation) async {
        revokingId = inv.id
        do {
            try await apiClient.requestVoid(.teamRevokeInvitation(invitationId: inv.id))
            invitations.removeAll { $0.id == inv.id }
            Haptics.success()
        } catch {
            loadError = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        revokingId = nil
    }
}

// MARK: - Invite Sheet

private struct InviteSheet: View {
    let onInvited: () -> Void
    @Environment(APIClient.self) private var apiClient
    @Environment(\.dismiss) private var dismiss
    @State private var email = ""
    @State private var role = "member"
    @State private var isSending = false
    @State private var error: String?

    private let roles = ["admin", "member", "viewer"]

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                List {
                    Section("Invite") {
                        TextField("Email", text: $email)
                            .keyboardType(.emailAddress)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .foregroundStyle(Color.clTextPrimary)
                        Picker("Role", selection: $role) {
                            ForEach(roles, id: \.self) { r in
                                Text(r.capitalized).tag(r)
                            }
                        }
                        .foregroundStyle(Color.clTextPrimary)
                    }
                    .listRowBackground(Color.clSurface)

                    if let error {
                        Text(error)
                            .font(.caption)
                            .foregroundStyle(Color.clError)
                            .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("Invite Member")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Send") { Task { await send() } }
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clCyan)
                        .disabled(isSending || !isValidEmail(email))
                }
            }
        }
    }

    private func isValidEmail(_ s: String) -> Bool {
        s.contains("@") && s.contains(".")
    }

    private func send() async {
        isSending = true
        error = nil
        do {
            let _: OrgInvitation = try await apiClient.request(.teamInvite(email: email, role: role))
            Haptics.success()
            onInvited()
            dismiss()
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isSending = false
    }
}

import SwiftUI

@MainActor @Observable
final class TeamManagementViewModel {
    var members: [OrgMember] = []
    var invitations: [OrgInvitation] = []
    var isLoading = false
    var error: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) { self.apiClient = apiClient }

    func load() async {
        isLoading = true
        error = nil

        do {
            members = try await apiClient.request(.teamMembers)
        } catch {
            self.error = error.localizedDescription
        }
        do {
            invitations = try await apiClient.request(.teamInvitations)
        } catch {
            DebugLog.write("teamInvitations FAILED: \(error)", tag: "TEAM")
            // Non-critical: members may still load. Only surface if members also failed.
            if self.error == nil {
                self.error = "Couldn't load invitations: \(error.localizedDescription)"
            }
        }

        isLoading = false
    }

    func invite(email: String, role: String) async {
        do {
            let _: OrgInvitation = try await apiClient.request(.teamInvite(email: email, role: role))
            Haptics.success()
            await load()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func revokeInvitation(_ id: String) async {
        do {
            try await apiClient.requestVoid(.teamRevokeInvitation(invitationId: id))
            invitations.removeAll { $0.id == id }
            Haptics.medium()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func updateRole(memberId: String, newRole: String) async {
        do {
            try await apiClient.requestVoid(.teamUpdateRole(memberId: memberId, role: newRole))
            if let idx = members.firstIndex(where: { $0.id == memberId }) {
                await load() // Reload to get updated data
            }
            Haptics.success()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func removeMember(_ id: String) async {
        do {
            try await apiClient.requestVoid(.teamRemoveMember(memberId: id))
            members.removeAll { $0.id == id }
            Haptics.medium()
        } catch {
            self.error = error.localizedDescription
        }
    }
}

struct TeamManagementView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: TeamManagementViewModel?
    @State private var showInvite = false
    @State private var inviteEmail = ""
    @State private var inviteRole = "member"
    @State private var memberToRemove: OrgMember?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                content(vm)
            } else {
                ProgressView().tint(Color.clCyan)
            }
        }
        .navigationTitle("Team")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    showInvite = true
                } label: {
                    Image(systemName: "person.badge.plus")
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
        .alert("Invite Team Member", isPresented: $showInvite) {
            TextField("Email address", text: $inviteEmail)
                .textInputAutocapitalization(.never)
                .keyboardType(.emailAddress)
            Button("Cancel", role: .cancel) { inviteEmail = "" }
            Button("Invite") {
                guard !inviteEmail.isEmpty else { return }
                Task {
                    await viewModel?.invite(email: inviteEmail, role: inviteRole)
                    inviteEmail = ""
                }
            }
        }
        .alert("Remove Member", isPresented: Binding(
            get: { memberToRemove != nil },
            set: { if !$0 { memberToRemove = nil } }
        )) {
            Button("Cancel", role: .cancel) {}
            Button("Remove", role: .destructive) {
                if let m = memberToRemove {
                    Task { await viewModel?.removeMember(m.id) }
                }
            }
        } message: {
            Text("Remove \(memberToRemove?.displayName ?? "this member") from the team?")
        }
        .task {
            if viewModel == nil {
                let vm = TeamManagementViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.load()
            }
        }
    }

    @ViewBuilder
    private func content(_ vm: TeamManagementViewModel) -> some View {
        List {
            if let error = vm.error {
                Section {
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }
                .listRowBackground(Color.clError.opacity(0.1))
            }

            // Members
            Section("Members (\(vm.members.count))") {
                if vm.isLoading && vm.members.isEmpty {
                    ForEach(0..<3, id: \.self) { _ in LeadRowSkeleton() }
                        .listRowBackground(Color.clSurface)
                } else {
                    ForEach(vm.members) { member in
                        memberRow(member, vm: vm)
                            .listRowBackground(Color.clSurface)
                    }
                }
            }

            // Pending Invitations
            if !vm.invitations.isEmpty {
                Section("Pending Invitations") {
                    ForEach(vm.invitations) { invite in
                        invitationRow(invite, vm: vm)
                            .listRowBackground(Color.clSurface)
                    }
                }
            }
        }
        .scrollContentBackground(.hidden)
        .refreshable { await vm.load() }
    }

    @ViewBuilder
    private func memberRow(_ member: OrgMember, vm: TeamManagementViewModel) -> some View {
        HStack(spacing: 12) {
            // Avatar
            Circle()
                .fill(Color.clCyan.opacity(0.2))
                .frame(width: 36, height: 36)
                .overlay(
                    Text(String(member.displayName.prefix(1)).uppercased())
                        .font(.subheadline)
                        .fontWeight(.bold)
                        .foregroundStyle(Color.clCyan)
                )

            VStack(alignment: .leading, spacing: 2) {
                Text(member.displayName)
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                if let email = member.email {
                    Text(email)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }

            Spacer()

            if let role = member.role {
                Text(role.capitalized)
                    .font(.caption2)
                    .fontWeight(.bold)
                    .foregroundStyle(role == "owner" ? Color.clWarning : Color.clCyan)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background((role == "owner" ? Color.clWarning : Color.clCyan).opacity(0.12))
                    .clipShape(Capsule())
            }
        }
        .swipeActions(edge: .trailing) {
            if member.role != "owner" {
                Button(role: .destructive) {
                    memberToRemove = member
                } label: {
                    Label("Remove", systemImage: "trash")
                }
            }
        }
    }

    @ViewBuilder
    private func invitationRow(_ invite: OrgInvitation, vm: TeamManagementViewModel) -> some View {
        HStack(spacing: 12) {
            Image(systemName: "envelope.badge")
                .foregroundStyle(Color.clWarning)

            VStack(alignment: .leading, spacing: 2) {
                Text(invite.email)
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextPrimary)
                if let date = invite.expiresAtDate {
                    Text("Expires \(date.formatted(.dateTime.month(.abbreviated).day()))")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }

            Spacer()

            Text(invite.role?.capitalized ?? "Member")
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
        }
        .swipeActions(edge: .trailing) {
            Button(role: .destructive) {
                Task { await vm.revokeInvitation(invite.id) }
            } label: {
                Label("Revoke", systemImage: "xmark")
            }
        }
    }
}

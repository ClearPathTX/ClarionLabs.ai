import SwiftUI

/// Facility / B.E.N. configuration. Mirrors web SaaSUnifiedSettings "Facility" tab.
/// Admin-only write; viewers hidden. Hits GET/PUT /saas/settings, editing the `facility` subtree.
struct FacilityConfigView: View {
    @Environment(AppState.self) private var appState
    @Environment(APIClient.self) private var apiClient
    @State private var facility: FacilitySettings = FacilitySettings()
    @State private var isLoading = true
    @State private var isSaving = false
    @State private var loadError: String?
    @State private var saveMessage: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            if isLoading {
                ProgressView().tint(Color.clCyan)
            } else {
                content
            }
        }
        .navigationTitle("Facility")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            if appState.isAdmin {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Save") { Task { await save() } }
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clCyan)
                        .disabled(isSaving)
                }
            }
        }
        .task { await load() }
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

            if let saveMessage {
                Section {
                    Text(saveMessage)
                        .font(.caption)
                        .foregroundStyle(Color.clGreen)
                }
                .listRowBackground(Color.clGreen.opacity(0.1))
            }

            Section("Provider IDs") {
                field("NPI (10 digits)", text: Binding(
                    get: { facility.npi ?? "" },
                    set: { facility.npi = $0.isEmpty ? nil : $0 }
                ))
                field("Taxonomy Code", text: Binding(
                    get: { facility.taxonomy ?? "" },
                    set: { facility.taxonomy = $0.isEmpty ? nil : $0 }
                ))
                field("EIN / Tax ID", text: Binding(
                    get: { facility.ein ?? "" },
                    set: { facility.ein = $0.isEmpty ? nil : $0 }
                ))
            }
            .listRowBackground(Color.clSurface)

            Section("Address") {
                field("Address line 1", text: Binding(
                    get: { facility.address1 ?? "" },
                    set: { facility.address1 = $0.isEmpty ? nil : $0 }
                ))
                field("Address line 2", text: Binding(
                    get: { facility.address2 ?? "" },
                    set: { facility.address2 = $0.isEmpty ? nil : $0 }
                ))
                field("City", text: Binding(
                    get: { facility.city ?? "" },
                    set: { facility.city = $0.isEmpty ? nil : $0 }
                ))
                field("State", text: Binding(
                    get: { facility.state ?? "" },
                    set: { facility.state = $0.isEmpty ? nil : $0 }
                ))
                field("ZIP", text: Binding(
                    get: { facility.zip ?? "" },
                    set: { facility.zip = $0.isEmpty ? nil : $0 }
                ))
            }
            .listRowBackground(Color.clSurface)

            if !appState.isAdmin {
                Section {
                    Text("Only owners and admins can edit these values.")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
                .listRowBackground(Color.clSurface)
            }
        }
        .scrollContentBackground(.hidden)
        .disabled(!appState.isAdmin || isSaving)
    }

    @ViewBuilder
    private func field(_ label: String, text: Binding<String>) -> some View {
        HStack {
            Text(label)
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
                .frame(width: 120, alignment: .leading)
            TextField("", text: text)
                .foregroundStyle(Color.clTextPrimary)
                .autocorrectionDisabled()
        }
    }

    private func load() async {
        isLoading = true
        loadError = nil
        do {
            let response: OrgSettingsResponse = try await apiClient.request(.saasOrgSettings)
            facility = response.settings.facility ?? FacilitySettings()
        } catch {
            loadError = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isLoading = false
    }

    private func save() async {
        isSaving = true
        saveMessage = nil
        loadError = nil
        let update = OrgSettingsUpdate(settings: OrgSettings(facility: facility, preferences: nil, organization: nil))
        do {
            try await apiClient.requestVoid(.saasUpdateOrgSettings(body: update))
            saveMessage = "Saved."
            Haptics.success()
        } catch {
            loadError = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isSaving = false
    }
}

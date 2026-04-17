import SwiftUI

/// Preferences. Mirrors web SaaSUnifiedSettings "Preferences" tab — hidden from viewers.
/// Edits the `preferences` subtree of /saas/settings.
struct PreferencesView: View {
    @Environment(AppState.self) private var appState
    @Environment(APIClient.self) private var apiClient
    @State private var prefs: PreferencesSettings = PreferencesSettings()
    @State private var isLoading = true
    @State private var isSaving = false
    @State private var loadError: String?
    @State private var saveMessage: String?

    private let rangeOptions = [7, 14, 30, 60, 90]
    private let refreshOptions: [Int] = [0, 30, 60, 300]
    private let exportFormats = ["csv", "xlsx", "json"]

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            if isLoading {
                ProgressView().tint(Color.clCyan)
            } else {
                content
            }
        }
        .navigationTitle("Preferences")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button("Save") { Task { await save() } }
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
                    .disabled(isSaving)
            }
        }
        .task { await load() }
    }

    @ViewBuilder
    private var content: some View {
        List {
            if let loadError {
                Text(loadError)
                    .font(.caption)
                    .foregroundStyle(Color.clError)
                    .listRowBackground(Color.clError.opacity(0.1))
            }
            if let saveMessage {
                Text(saveMessage)
                    .font(.caption)
                    .foregroundStyle(Color.clGreen)
                    .listRowBackground(Color.clGreen.opacity(0.1))
            }

            Section("Defaults") {
                Picker("Default date range", selection: Binding(
                    get: { prefs.defaultDateRangeDays ?? 30 },
                    set: { prefs.defaultDateRangeDays = $0 }
                )) {
                    ForEach(rangeOptions, id: \.self) { d in
                        Text("\(d) days").tag(d)
                    }
                }
                .foregroundStyle(Color.clTextPrimary)

                Picker("Auto-refresh", selection: Binding(
                    get: { prefs.autoRefreshSeconds ?? 0 },
                    set: { prefs.autoRefreshSeconds = $0 }
                )) {
                    Text("Off").tag(0)
                    Text("30 s").tag(30)
                    Text("1 min").tag(60)
                    Text("5 min").tag(300)
                }
                .foregroundStyle(Color.clTextPrimary)

                Picker("Export format", selection: Binding(
                    get: { prefs.exportFormat ?? "csv" },
                    set: { prefs.exportFormat = $0 }
                )) {
                    ForEach(exportFormats, id: \.self) { f in
                        Text(f.uppercased()).tag(f)
                    }
                }
                .foregroundStyle(Color.clTextPrimary)
            }
            .listRowBackground(Color.clSurface)

            Section("Notifications") {
                Toggle("Email digest", isOn: Binding(
                    get: { prefs.emailDigestEnabled ?? false },
                    set: { prefs.emailDigestEnabled = $0 }
                ))
                .tint(Color.clCyan)
                .foregroundStyle(Color.clTextPrimary)
            }
            .listRowBackground(Color.clSurface)
        }
        .scrollContentBackground(.hidden)
        .disabled(isSaving)
    }

    private func load() async {
        isLoading = true
        loadError = nil
        do {
            let response: OrgSettingsResponse = try await apiClient.request(.saasOrgSettings)
            prefs = response.settings.preferences ?? PreferencesSettings()
        } catch {
            loadError = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isLoading = false
    }

    private func save() async {
        isSaving = true
        saveMessage = nil
        let update = OrgSettingsUpdate(settings: OrgSettings(facility: nil, preferences: prefs, organization: nil))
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

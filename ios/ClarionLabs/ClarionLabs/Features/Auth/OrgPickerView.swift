import SwiftUI

/// Placeholder — org selection not needed for single-org SaaS users.
/// Backend auto-resolves org via TenantContext.
struct OrgPickerView: View {
    @Environment(AppState.self) private var appState

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                VStack(spacing: 16) {
                    ProgressView()
                        .tint(Color.clCyan)
                    Text("Loading organization...")
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            .navigationTitle("Organizations")
        }
    }
}

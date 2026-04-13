import SwiftUI

enum BENTabType: String, CaseIterable {
    case patients = "Patients"
    case checks = "Checks"
    case payers = "Payers"
}

struct BENTabView: View {
    @Environment(AppState.self) private var appState
    @State private var selectedTab: BENTabType = .patients
    @State private var deepLinkedCheckId: String?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                VStack(spacing: 0) {
                    HStack(spacing: 0) {
                        ForEach(BENTabType.allCases, id: \.self) { tab in
                            Button {
                                Haptics.selection()
                                selectedTab = tab
                            } label: {
                                VStack(spacing: 6) {
                                    Text(tab.rawValue)
                                        .font(.subheadline)
                                        .fontWeight(selectedTab == tab ? .semibold : .regular)
                                        .foregroundStyle(selectedTab == tab ? Color.clCyan : Color.clTextSecondary)
                                    Rectangle()
                                        .fill(selectedTab == tab ? Color.clCyan : Color.clear)
                                        .frame(height: 2)
                                }
                            }
                            .frame(maxWidth: .infinity)
                        }
                    }
                    .padding(.horizontal, 16)
                    .background(Color.clSurface.opacity(0.5))

                    Group {
                        switch selectedTab {
                        case .patients:
                            PatientListView()
                        case .checks:
                            EligibilityCheckListView()
                        case .payers:
                            PayerSearchView()
                        }
                    }
                }
            }
            .navigationTitle("B.E.N.")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .navigationDestination(item: $deepLinkedCheckId) { checkId in
                EligibilityResultView(checkId: checkId)
            }
            .task { consumeDeepLink() }
            .onChange(of: appState.deepLinkPending) { _, _ in consumeDeepLink() }
        }
    }

    private func consumeDeepLink() {
        guard let pending = appState.deepLinkPending,
              case .eligibilityCheck(let id) = pending else { return }
        selectedTab = .checks
        deepLinkedCheckId = id
        appState.deepLinkPending = nil
    }
}

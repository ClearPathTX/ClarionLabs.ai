import SwiftUI

struct PayerItem: Codable, Sendable, Identifiable {
    let id: String?
    let payerName: String?
    let payerId: String?

    var computedId: String { id ?? payerId ?? UUID().uuidString }
}

// MARK: - Payer Search

struct PayerSearchView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var query = ""
    @State private var payers: [PayerItem] = []

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").foregroundStyle(Color.clTextTertiary)
                TextField("Search payers...", text: $query)
                    .foregroundStyle(Color.clTextPrimary)
            }
            .padding(10)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .padding(16)

            if payers.isEmpty {
                EmptyStateView(icon: "building.2", title: "Search Payers", subtitle: "Type at least 2 characters to search")
                    .frame(maxHeight: .infinity)
            } else {
                List {
                    ForEach(payers, id: \.computedId) { payer in
                        HStack {
                            Text(payer.payerName ?? "Unknown")
                                .foregroundStyle(Color.clTextPrimary)
                            Spacer()
                            if let pid = payer.payerId {
                                Text(pid).font(.caption).foregroundStyle(Color.clTextTertiary)
                            }
                        }
                        .listRowBackground(Color.clSurface)
                    }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)
            }
        }
        .task(id: query) { await debouncedSearch() }
    }

    private func debouncedSearch() async {
        guard query.count >= 2 else { payers = []; return }
        do {
            try await Task.sleep(for: .milliseconds(250))
        } catch {
            return // cancelled by next keystroke
        }
        do {
            payers = try await apiClient.request(.benPayerSearch(query: query, limit: 20))
        } catch {
            DebugLog.write("payer search FAILED: \(error)", tag: "BEN")
        }
    }
}

import SwiftUI

/// Multi-select facility/campaign filter for Google Ads dashboard.
struct GoogleFacilityPickerSheet: View {
    let facilities: [AnalyticsFacility]
    @Binding var selected: Set<String>
    let onApply: () async -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: Set<String> = []

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Button {
                        draft.removeAll()
                    } label: {
                        HStack {
                            Text("All Facilities").foregroundStyle(Color.clTextPrimary)
                            Spacer()
                            if draft.isEmpty {
                                Image(systemName: "checkmark")
                                    .foregroundStyle(Color.clCyan)
                            }
                        }
                    }
                }
                Section("Facilities") {
                    ForEach(facilities) { f in
                        Button {
                            if draft.contains(f.name) { draft.remove(f.name) }
                            else { draft.insert(f.name) }
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(f.name).foregroundStyle(Color.clTextPrimary)
                                    Text("\(f.campaignIds.count) campaign\(f.campaignIds.count == 1 ? "" : "s")")
                                        .font(.caption2)
                                        .foregroundStyle(Color.clTextTertiary)
                                }
                                Spacer()
                                if draft.contains(f.name) {
                                    Image(systemName: "checkmark")
                                        .foregroundStyle(Color.clCyan)
                                }
                            }
                        }
                    }
                }
            }
            .navigationTitle("Filter Facilities")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Apply") {
                        selected = draft
                        dismiss()
                        Task { await onApply() }
                    }
                    .fontWeight(.semibold)
                }
            }
            .onAppear { draft = selected }
        }
    }
}

import SwiftUI

struct MetaAccountPickerSheet: View {
    let accounts: [MetaAccount]
    @Binding var selected: String?
    let onApply: () async -> Void

    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Button {
                        selected = nil
                        dismiss()
                        Task { await onApply() }
                    } label: {
                        HStack {
                            Text("All Accounts").foregroundStyle(Color.clTextPrimary)
                            Spacer()
                            if selected == nil {
                                Image(systemName: "checkmark").foregroundStyle(Color.clCyan)
                            }
                        }
                    }
                }
                Section("Ad Accounts") {
                    ForEach(accounts) { a in
                        Button {
                            selected = a.accountId
                            dismiss()
                            Task { await onApply() }
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(a.name).foregroundStyle(Color.clTextPrimary)
                                    HStack(spacing: 6) {
                                        if let c = a.campaignCount, c > 0 {
                                            Text("\(c) campaigns")
                                        }
                                        if let s = a.totalSpend, s > 0 {
                                            Text("·").foregroundStyle(Color.clTextTertiary)
                                            Text(SynthFormat.currency(s))
                                        }
                                    }
                                    .font(.caption2)
                                    .foregroundStyle(Color.clTextTertiary)
                                }
                                Spacer()
                                if selected == a.accountId {
                                    Image(systemName: "checkmark").foregroundStyle(Color.clCyan)
                                }
                            }
                        }
                    }
                }
            }
            .navigationTitle("Select Account")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
            }
        }
    }
}

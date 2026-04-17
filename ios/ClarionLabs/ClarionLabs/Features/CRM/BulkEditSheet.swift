import SwiftUI

struct BulkEditSheet: View {
    let selectedCount: Int
    let onApply: (BulkEditRequest) async -> Void
    @Environment(\.dismiss) private var dismiss

    @State private var enableStatus = false
    @State private var enableVob = false
    @State private var enableAdmitted = false
    @State private var enableRate = false
    @State private var enableNote = false

    @State private var status = "new"
    @State private var vobVerified = true
    @State private var admitted = false
    @State private var rateText = ""
    @State private var noteText = ""

    @State private var isSaving = false
    @State private var localError: String?

    private var anyEnabled: Bool {
        enableStatus || enableVob || enableAdmitted || enableRate || enableNote
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    if let localError {
                        Section {
                            ErrorBanner(message: localError) { self.localError = nil }
                                .listRowBackground(Color.clear)
                                .listRowInsets(EdgeInsets())
                        }
                    }

                    Section {
                        Text("Only enabled fields will be updated. Applies to \(selectedCount) lead\(selectedCount == 1 ? "" : "s").")
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                    }
                    .listRowBackground(Color.clear)

                    // Status
                    Section {
                        Toggle("Update Status", isOn: $enableStatus)
                            .tint(Color.clCyan)
                        if enableStatus {
                            Picker("Status", selection: $status) {
                                ForEach(leadStatuses, id: \.self) { s in
                                    Text(s.capitalized).tag(s)
                                }
                            }
                        }
                    }
                    .listRowBackground(Color.clSurface)

                    // VOB Verified
                    Section {
                        Toggle("Update VOB Verified", isOn: $enableVob)
                            .tint(Color.clCyan)
                        if enableVob {
                            Picker("VOB", selection: $vobVerified) {
                                Text("Verified").tag(true)
                                Text("Not Verified").tag(false)
                            }
                            .pickerStyle(.segmented)
                        }
                    }
                    .listRowBackground(Color.clSurface)

                    // Admitted
                    Section {
                        Toggle("Update Admitted", isOn: $enableAdmitted)
                            .tint(Color.clCyan)
                        if enableAdmitted {
                            Picker("Admitted", selection: $admitted) {
                                Text("Admitted").tag(true)
                                Text("Not Admitted").tag(false)
                            }
                            .pickerStyle(.segmented)
                        }
                    }
                    .listRowBackground(Color.clSurface)

                    // Rate
                    Section {
                        Toggle("Update Rate", isOn: $enableRate)
                            .tint(Color.clCyan)
                        if enableRate {
                            HStack {
                                Text("$").foregroundStyle(Color.clTextSecondary)
                                TextField("0", text: $rateText)
                                    .keyboardType(.decimalPad)
                                    .foregroundStyle(Color.clTextPrimary)
                            }
                        }
                    }
                    .listRowBackground(Color.clSurface)

                    // Add Note
                    Section {
                        Toggle("Append Note", isOn: $enableNote)
                            .tint(Color.clCyan)
                        if enableNote {
                            TextField("Note to append", text: $noteText, axis: .vertical)
                                .lineLimit(3...6)
                                .foregroundStyle(Color.clTextPrimary)
                        }
                    }
                    .listRowBackground(Color.clSurface)
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("Bulk Edit")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Apply") {
                        Task { await apply() }
                    }
                    .fontWeight(.semibold)
                    .foregroundStyle(anyEnabled && !isSaving ? Color.clCyan : Color.clTextTertiary)
                    .disabled(!anyEnabled || isSaving)
                }
            }
        }
        .presentationDetents([.medium, .large])
    }

    private func apply() async {
        guard anyEnabled else {
            localError = "Enable at least one field to update."
            return
        }
        var edit = BulkEditRequest()
        if enableStatus { edit.status = status }
        if enableVob { edit.vobVerified = vobVerified }
        if enableAdmitted { edit.admitted = admitted }
        if enableRate {
            guard let rate = Double(rateText.replacingOccurrences(of: ",", with: "")), rate >= 0 else {
                localError = "Rate must be a valid non-negative number."
                return
            }
            edit.rate = rate
        }
        if enableNote {
            let trimmed = noteText.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else {
                localError = "Note can't be empty if enabled."
                return
            }
            edit.addNote = trimmed
        }

        isSaving = true
        await onApply(edit)
        isSaving = false
        dismiss()
    }
}

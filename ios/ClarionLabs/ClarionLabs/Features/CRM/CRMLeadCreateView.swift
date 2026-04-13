import SwiftUI

struct CRMLeadCreateView: View {
    let apiClient: APIClient
    let onCreated: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var contactName = ""
    @State private var contactPhone = ""
    @State private var contactEmail = ""
    @State private var leadSource = "manual"
    @State private var status = "new"
    @State private var facilityName = ""
    @State private var notes = ""
    @State private var contactAddress = ""
    @State private var contactCity = ""
    @State private var contactState = ""
    @State private var contactZip = ""
    @State private var isSaving = false
    @State private var error: String?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    Section("Contact Information") {
                        field("Full Name", text: $contactName, icon: "person")
                        field("Phone", text: $contactPhone, icon: "phone", keyboard: .phonePad)
                        field("Email", text: $contactEmail, icon: "envelope", keyboard: .emailAddress)
                    }
                    .listRowBackground(Color.clSurface)

                    Section("Address") {
                        field("Address", text: $contactAddress, icon: "house")
                        field("City", text: $contactCity, icon: "building.2")
                        field("State", text: $contactState, icon: "map")
                        field("ZIP", text: $contactZip, icon: "number", keyboard: .numberPad)
                    }
                    .listRowBackground(Color.clSurface)

                    Section("Lead Details") {
                        Picker("Status", selection: $status) {
                            ForEach(leadStatuses, id: \.self) { s in
                                Text(s.capitalized).tag(s)
                            }
                        }
                        .listRowBackground(Color.clSurface)

                        field("Source", text: $leadSource, icon: "arrow.triangle.branch")
                        field("Facility", text: $facilityName, icon: "building")
                    }
                    .listRowBackground(Color.clSurface)

                    Section("Notes") {
                        TextEditor(text: $notes)
                            .frame(minHeight: 60)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                    .listRowBackground(Color.clSurface)

                    if let error {
                        Section {
                            Text(error)
                                .foregroundStyle(Color.clError)
                                .font(.caption)
                        }
                        .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("New Lead")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Create") {
                        Task { await createLead() }
                    }
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
                    .disabled(isSaving || contactName.isEmpty)
                }
            }
        }
    }

    @ViewBuilder
    private func field(_ placeholder: String, text: Binding<String>, icon: String, keyboard: UIKeyboardType = .default) -> some View {
        HStack(spacing: 10) {
            Image(systemName: icon)
                .foregroundStyle(Color.clTextTertiary)
                .frame(width: 20)
            TextField(placeholder, text: text)
                .foregroundStyle(Color.clTextPrimary)
                .keyboardType(keyboard)
                .autocorrectionDisabled()
        }
    }

    private func createLead() async {
        isSaving = true
        error = nil

        let body = LeadCreateRequest(
            leadSource: leadSource,
            status: status,
            contactName: contactName.isEmpty ? nil : contactName,
            contactPhone: contactPhone.isEmpty ? nil : contactPhone,
            contactEmail: contactEmail.isEmpty ? nil : contactEmail,
            contactAddress: contactAddress.isEmpty ? nil : contactAddress,
            contactCity: contactCity.isEmpty ? nil : contactCity,
            contactState: contactState.isEmpty ? nil : contactState,
            contactZip: contactZip.isEmpty ? nil : contactZip,
            notes: notes.isEmpty ? nil : notes,
            facilityName: facilityName.isEmpty ? nil : facilityName
        )

        do {
            let _: LeadDetail = try await apiClient.request(.crmCreateLead(body: body))
            Haptics.success()
            onCreated()
            dismiss()
        } catch {
            self.error = error.localizedDescription
            isSaving = false
        }
    }
}

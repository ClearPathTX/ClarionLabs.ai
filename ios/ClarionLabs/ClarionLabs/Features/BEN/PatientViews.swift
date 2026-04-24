import SwiftUI

// MARK: - Patient List

struct PatientListView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var patients: [PatientItem] = []
    @State private var isLoading = true
    @State private var showCreate = false
    @State private var loadError: String?

    var body: some View {
        Group {
            if isLoading && patients.isEmpty {
                PatientListSkeleton()
            } else if let loadError, patients.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Patients",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { await load() }
                }
            } else if patients.isEmpty {
                EmptyStateView(icon: "person.crop.rectangle.stack", title: "No Patients", subtitle: "Add a patient to run eligibility checks")
            } else {
                List {
                    ForEach(patients) { patient in
                        NavigationLink {
                            PatientDetailView(patientId: patient.id)
                        } label: {
                            PatientRow(patient: patient)
                        }
                        .listRowBackground(Color.clSurface)
                        .listRowSeparatorTint(Color.clBorder)
                    }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)
            }
        }
        .refreshable { await load() }
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    Haptics.light()
                    showCreate = true
                } label: {
                    Image(systemName: "plus.circle.fill")
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
        .sheet(isPresented: $showCreate) {
            PatientCreateView(apiClient: apiClient) { await load() }
        }
        .task { await load() }
    }

    private func load() async {
        isLoading = true
        do {
            patients = try await apiClient.request(.benPatients(skip: nil, limit: 100))
            loadError = nil
        } catch {
            DebugLog.write("PatientList load FAILED: \(error)", tag: "BEN")
            loadError = error.localizedDescription
        }
        isLoading = false
    }
}

struct PatientItem: Codable, Sendable, Identifiable {
    let id: String
    let firstName: String?
    let lastName: String?
    let dateOfBirth: String?
    let gender: String?
    let phone: String?
    let email: String?
    let createdAt: Date?

    var displayName: String {
        if let f = firstName, let l = lastName { return "\(f) \(l)" }
        return firstName ?? "Unknown"
    }
}

struct PatientRow: View {
    let patient: PatientItem

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(patient.displayName)
                .font(.subheadline)
                .fontWeight(.medium)
                .foregroundStyle(Color.clTextPrimary)
            HStack(spacing: 12) {
                if let dob = patient.dateOfBirth {
                    Label(dob, systemImage: "calendar")
                        .font(.caption).foregroundStyle(Color.clTextSecondary)
                }
                if let gender = patient.gender {
                    Text(gender.capitalized)
                        .font(.caption).foregroundStyle(Color.clTextSecondary)
                }
            }
        }
        .padding(.vertical, 4)
    }
}

// MARK: - Patient Detail

struct PatientDetailView: View {
    let patientId: String
    @Environment(APIClient.self) private var apiClient
    @State private var patient: PatientItem?
    @State private var isLoading = true
    @State private var loadError: String?

    private func load() async {
        do {
            patient = try await apiClient.request(.benPatientDetail(patientId: patientId))
            loadError = nil
        } catch {
            DebugLog.write("PatientDetail load FAILED: \(error)", tag: "BEN")
            loadError = error.localizedDescription
        }
        isLoading = false
    }

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            if let patient {
                ScrollView {
                    VStack(spacing: 16) {
                        sectionCard("Patient Info") {
                            row("Name", patient.displayName)
                            row("DOB", patient.dateOfBirth)
                            row("Gender", patient.gender?.capitalized)
                            row("Phone", patient.phone)
                            row("Email", patient.email)
                        }

                        NavigationLink {
                            RunEligibilityCheckView(patientId: patientId)
                        } label: {
                            HStack {
                                Image(systemName: "checkmark.shield")
                                Text("Run Eligibility Check")
                            }
                            .font(.subheadline)
                            .fontWeight(.semibold)
                            .foregroundStyle(.white)
                            .frame(maxWidth: .infinity)
                            .padding(14)
                            .background(LinearGradient.clPrimaryGradient)
                            .clipShape(RoundedRectangle(cornerRadius: 12))
                        }
                    }
                    .padding(16)
                }
            } else if isLoading {
                PatientDetailSkeleton()
            } else if let loadError {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Patient",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { isLoading = true; await load() }
                }
            }
        }
        .navigationTitle(patient?.displayName ?? "Patient")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await load() }
    }

    @ViewBuilder
    private func sectionCard(_ title: String, @ViewBuilder content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(.subheadline).fontWeight(.semibold).foregroundStyle(Color.clCyan)
            VStack(spacing: 8) { content() }
                .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.clSurface).clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    @ViewBuilder
    private func row(_ label: String, _ value: String?) -> some View {
        if let value, !value.isEmpty {
            HStack {
                Text(label).font(.caption).foregroundStyle(Color.clTextSecondary).frame(width: 80, alignment: .leading)
                Text(value).font(.subheadline).foregroundStyle(Color.clTextPrimary)
                Spacer()
            }
        }
    }
}

// MARK: - Patient Create

struct PatientCreateView: View {
    let apiClient: APIClient
    let onCreated: () async -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var firstName = ""
    @State private var lastName = ""
    @State private var dob = ""
    @State private var gender = ""
    @State private var phone = ""
    @State private var email = ""
    @State private var isSaving = false
    @State private var saveError: String?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                List {
                    if let saveError {
                        Section {
                            ErrorBanner(message: saveError) { self.saveError = nil }
                                .listRowBackground(Color.clear)
                                .listRowInsets(EdgeInsets())
                        }
                    }
                    Section("Patient Information") {
                        TextField("First Name", text: $firstName).foregroundStyle(Color.clTextPrimary)
                        TextField("Last Name", text: $lastName).foregroundStyle(Color.clTextPrimary)
                        TextField("Date of Birth (YYYY-MM-DD)", text: $dob).foregroundStyle(Color.clTextPrimary)
                        Picker("Gender", selection: $gender) {
                            Text("Select").tag("")
                            Text("Male").tag("male")
                            Text("Female").tag("female")
                            Text("Other").tag("other")
                        }
                        TextField("Phone", text: $phone).foregroundStyle(Color.clTextPrimary).keyboardType(.phonePad)
                        TextField("Email", text: $email).foregroundStyle(Color.clTextPrimary).keyboardType(.emailAddress)
                    }
                    .listRowBackground(Color.clSurface)
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("New Patient")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }.foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Save") { Task { await save() } }
                        .fontWeight(.semibold).foregroundStyle(Color.clCyan)
                        .disabled(!canSave || isSaving)
                }
            }
        }
    }

    private static let dobFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        f.locale = Locale(identifier: "en_US_POSIX")
        return f
    }()

    private var canSave: Bool {
        guard !firstName.isEmpty, !lastName.isEmpty, dob.count == 10 else { return false }
        return Self.dobFormatter.date(from: dob) != nil
    }

    private func save() async {
        guard canSave else { return }
        isSaving = true
        let body = PatientCreateRequest(
            firstName: firstName, lastName: lastName,
            dateOfBirth: dob,
            gender: gender.isEmpty ? nil : gender,
            phone: phone.isEmpty ? nil : phone,
            email: email.isEmpty ? nil : email
        )
        do {
            let _: PatientItem = try await apiClient.request(.benCreatePatient(body: body))
            Haptics.success()
            await onCreated()
            dismiss()
        } catch {
            DebugLog.write("PatientCreate save FAILED: \(error)", tag: "BEN")
            Haptics.error()
            saveError = "Couldn't save patient: \(error.localizedDescription)"
        }
        isSaving = false
    }
}

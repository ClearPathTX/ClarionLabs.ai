import SwiftUI

enum BENTabType: String, CaseIterable {
    case patients = "Patients"
    case checks = "Checks"
    case payers = "Payers"
}

struct BENTabView: View {
    @State private var selectedTab: BENTabType = .patients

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
        }
    }
}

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
                        .disabled(firstName.isEmpty || lastName.isEmpty || isSaving)
                }
            }
        }
    }

    private func save() async {
        isSaving = true
        let body = PatientCreateRequest(
            firstName: firstName, lastName: lastName,
            dateOfBirth: dob.isEmpty ? "1990-01-01" : dob,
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

// MARK: - Eligibility Check List

struct EligibilityCheckListView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var checks: [EligibilityCheckItem] = []
    @State private var isLoading = true
    @State private var loadError: String?

    var body: some View {
        Group {
            if isLoading && checks.isEmpty {
                EligibilityCheckListSkeleton()
            } else if let loadError, checks.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Checks",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { await load() }
                }
            } else if checks.isEmpty {
                EmptyStateView(icon: "checkmark.shield", title: "No Checks", subtitle: "Run an eligibility check from a patient profile")
            } else {
                List {
                    ForEach(checks) { check in
                        NavigationLink {
                            EligibilityResultView(checkId: check.id)
                        } label: {
                            EligibilityCheckRow(check: check)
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
        .task { await load() }
    }

    private func load() async {
        isLoading = true
        do {
            let response: EligibilityChecksResponse = try await apiClient.request(
                .benEligibilityChecks(skip: nil, limit: 50, status: nil, patientId: nil, payerName: nil)
            )
            checks = response.checks
            loadError = nil
        } catch {
            DebugLog.write("EligibilityCheckList load FAILED: \(error)", tag: "BEN")
            loadError = error.localizedDescription
        }
        isLoading = false
    }
}

struct EligibilityChecksResponse: Codable, Sendable {
    let checks: [EligibilityCheckItem]
    let total: Int?
}

struct EligibilityCheckItem: Codable, Sendable, Identifiable {
    let id: String
    let patientName: String?
    let payerName: String?
    let status: String?
    let coverageStatus: String?
    let createdAt: Date?
}

struct EligibilityCheckRow: View {
    let check: EligibilityCheckItem

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(check.patientName ?? "Unknown")
                    .font(.subheadline).fontWeight(.medium).foregroundStyle(Color.clTextPrimary)
                Spacer()
                if let status = check.coverageStatus {
                    Text(status.capitalized)
                        .font(.caption2).fontWeight(.semibold)
                        .foregroundStyle(status == "active" ? Color.clGreen : Color.clError)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(status == "active" ? Color.clGreen.opacity(0.2) : Color.clError.opacity(0.2))
                        .clipShape(Capsule())
                }
            }
            HStack {
                if let payer = check.payerName {
                    Text(payer).font(.caption).foregroundStyle(Color.clTextSecondary)
                }
                Spacer()
                if let date = check.createdAt {
                    Text(date.formatted(.dateTime.month(.abbreviated).day()))
                        .font(.caption2).foregroundStyle(Color.clTextTertiary)
                }
            }
        }
        .padding(.vertical, 4)
    }
}

// MARK: - Eligibility Result View

struct EligibilityResultView: View {
    let checkId: String
    @Environment(APIClient.self) private var apiClient
    @State private var result: EligibilityCheckDetail?
    @State private var isLoading = true
    @State private var loadError: String?
    @State private var exportError: String?

    private func load() async {
        do {
            result = try await apiClient.request(.benCheckDetail(checkId: checkId))
            loadError = nil
        } catch {
            DebugLog.write("EligibilityResult load FAILED: \(error)", tag: "BEN")
            loadError = error.localizedDescription
        }
        isLoading = false
    }

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            if let result {
                ScrollView {
                    VStack(spacing: 16) {
                        // Coverage status
                        HStack {
                            Image(systemName: result.coverageStatus == "active" ? "checkmark.shield.fill" : "xmark.shield.fill")
                                .font(.title)
                                .foregroundStyle(result.coverageStatus == "active" ? Color.clGreen : Color.clError)
                            Text(result.coverageStatus?.capitalized ?? "Unknown")
                                .font(.title2).fontWeight(.bold)
                                .foregroundStyle(Color.clTextPrimary)
                        }
                        .padding(16)
                        .frame(maxWidth: .infinity)
                        .background(Color.clSurface)
                        .clipShape(RoundedRectangle(cornerRadius: 12))

                        // Plan Info
                        if let planName = result.planName {
                            infoCard("Plan Information") {
                                infoRow("Plan", planName)
                                infoRow("Payer", result.payerName)
                                infoRow("Group #", result.groupNumber)
                                infoRow("Member ID", result.memberId)
                            }
                        }

                        // Benefits
                        if result.deductible != nil || result.copay != nil || result.coinsurance != nil {
                            infoCard("Benefits") {
                                if let d = result.deductible { infoRow("Deductible", "$\(Int(d))") }
                                if let d = result.deductibleRemaining { infoRow("Remaining", "$\(Int(d))") }
                                if let c = result.copay { infoRow("Copay", "$\(Int(c))") }
                                if let c = result.coinsurance { infoRow("Coinsurance", "\(Int(c))%") }
                                if let oop = result.outOfPocketMax { infoRow("OOP Max", "$\(Int(oop))") }
                                if let oop = result.outOfPocketRemaining { infoRow("OOP Remaining", "$\(Int(oop))") }
                            }
                        }
                    }
                    .padding(16)
                }
            } else if isLoading {
                EligibilityResultSkeleton()
            } else if let loadError {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Result",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { isLoading = true; await load() }
                }
            }
        }
        .navigationTitle("Eligibility Result")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Button { Haptics.light(); Task { await export("pdf") } } label: { Label("Export PDF", systemImage: "doc") }
                    Button { Haptics.light(); Task { await export("csv") } } label: { Label("Export CSV", systemImage: "tablecells") }
                } label: {
                    Image(systemName: "square.and.arrow.up").foregroundStyle(Color.clCyan)
                }
            }
        }
        .task { await load() }
        .alert("Export Failed", isPresented: Binding(
            get: { exportError != nil },
            set: { if !$0 { exportError = nil } }
        )) {
            Button("OK") { exportError = nil }
        } message: {
            Text(exportError ?? "")
        }
    }

    @ViewBuilder
    private func infoCard(_ title: String, @ViewBuilder content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(.subheadline).fontWeight(.semibold).foregroundStyle(Color.clCyan)
            VStack(spacing: 8) { content() }
                .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.clSurface).clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    @ViewBuilder
    private func infoRow(_ label: String, _ value: String?) -> some View {
        if let value, !value.isEmpty {
            HStack {
                Text(label).font(.caption).foregroundStyle(Color.clTextSecondary).frame(width: 100, alignment: .leading)
                Text(value).font(.subheadline).foregroundStyle(Color.clTextPrimary)
                Spacer()
            }
        }
    }

    private func export(_ format: String) async {
        do {
            let route: APIRouter = format == "pdf" ? .benExportPDF(checkId: checkId) : .benExportCSV(checkId: checkId)
            _ = try await apiClient.requestData(route)
            // In production, share via UIActivityViewController
        } catch {
            DebugLog.write("export \(format) FAILED: \(error)", tag: "BEN")
            Haptics.error()
            exportError = error.localizedDescription
        }
    }
}

struct EligibilityCheckDetail: Codable, Sendable {
    let id: String?
    let patientName: String?
    let payerName: String?
    let coverageStatus: String?
    let planName: String?
    let groupNumber: String?
    let memberId: String?
    let deductible: Double?
    let deductibleRemaining: Double?
    let copay: Double?
    let coinsurance: Double?
    let outOfPocketMax: Double?
    let outOfPocketRemaining: Double?
    let createdAt: Date?
}

// MARK: - Run Eligibility Check

struct RunEligibilityCheckView: View {
    let patientId: String
    @Environment(APIClient.self) private var apiClient
    @Environment(\.dismiss) private var dismiss
    @State private var memberId = ""
    @State private var payerSearch = ""
    @State private var selectedPayer: String?
    @State private var payers: [PayerItem] = []
    @State private var isChecking = false
    @State private var result: EligibilityCheckDetail?
    @State private var runError: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let result {
                EligibilityResultView(checkId: result.id ?? "")
            } else {
                List {
                    if let runError {
                        Section {
                            ErrorBanner(message: runError) { self.runError = nil }
                                .listRowBackground(Color.clear)
                                .listRowInsets(EdgeInsets())
                        }
                    }
                    Section("Insurance Info") {
                        TextField("Member ID", text: $memberId)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                    .listRowBackground(Color.clSurface)

                    Section("Payer") {
                        TextField("Search payer...", text: $payerSearch)
                            .foregroundStyle(Color.clTextPrimary)
                            .onChange(of: payerSearch) { _, q in
                                guard q.count >= 2 else { return }
                                Task { await searchPayers(q) }
                            }

                        ForEach(payers) { payer in
                            Button {
                                Haptics.selection()
                                selectedPayer = payer.payerName
                                payerSearch = payer.payerName ?? ""
                            } label: {
                                HStack {
                                    Text(payer.payerName ?? "")
                                        .foregroundStyle(Color.clTextPrimary)
                                    Spacer()
                                    if selectedPayer == payer.payerName {
                                        Image(systemName: "checkmark").foregroundStyle(Color.clCyan)
                                    }
                                }
                            }
                        }
                    }
                    .listRowBackground(Color.clSurface)

                    Section {
                        Button {
                            Haptics.medium()
                            Task { await runCheck() }
                        } label: {
                            HStack {
                                if isChecking {
                                    ProgressView().tint(.white)
                                }
                                Text("Run Eligibility Check")
                                    .fontWeight(.semibold)
                            }
                            .foregroundStyle(.white)
                            .frame(maxWidth: .infinity)
                            .padding(12)
                            .background(memberId.isEmpty ? Color.clTextTertiary : Color.clCyan)
                            .clipShape(RoundedRectangle(cornerRadius: 10))
                        }
                        .disabled(memberId.isEmpty || isChecking)
                    }
                    .listRowBackground(Color.clBackground)
                }
                .scrollContentBackground(.hidden)
            }
        }
        .navigationTitle("Eligibility Check")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
    }

    private func searchPayers(_ query: String) async {
        do {
            payers = try await apiClient.request(.benPayerSearch(query: query, limit: 10))
        } catch {
            DebugLog.write("searchPayers FAILED: \(error)", tag: "BEN")
        }
    }

    private func runCheck() async {
        isChecking = true
        // Use SmartVerify which accepts memberId directly instead of requiring policyId
        let body = SmartVerifyRequest(
            firstName: "", lastName: "",
            dateOfBirth: "", memberId: memberId,
            payerName: selectedPayer
        )
        do {
            let response: SmartVerifyResponse = try await apiClient.request(.benSmartVerify(body: body))
            if let checkId = response.checkId {
                result = try await apiClient.request(.benCheckDetail(checkId: checkId))
            }
            Haptics.success()
            runError = nil
        } catch {
            DebugLog.write("runCheck FAILED: \(error)", tag: "BEN")
            Haptics.error()
            runError = "Couldn't run check: \(error.localizedDescription)"
        }
        isChecking = false
    }
}

struct PayerItem: Codable, Sendable, Identifiable {
    let id: String?
    let payerName: String?
    let payerId: String?

    var computedId: String { id ?? payerId ?? UUID().uuidString }
}

extension PayerItem {
    // Use payerName as stable ID for ForEach
    struct IDWrapper: Identifiable {
        let id: String
        let item: PayerItem
    }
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
                    .onChange(of: query) { _, q in
                        guard q.count >= 2 else { payers = []; return }
                        Task {
                            do {
                                payers = try await apiClient.request(.benPayerSearch(query: q, limit: 20))
                            } catch {
                                DebugLog.write("payer search FAILED: \(error)", tag: "BEN")
                            }
                        }
                    }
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
    }
}

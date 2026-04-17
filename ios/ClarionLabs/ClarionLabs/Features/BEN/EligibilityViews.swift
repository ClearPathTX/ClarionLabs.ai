import SwiftUI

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

                        if let planName = result.planName {
                            infoCard("Plan Information") {
                                infoRow("Plan", planName)
                                infoRow("Payer", result.payerName)
                                infoRow("Group #", result.groupNumber)
                                infoRow("Member ID", result.memberId)
                            }
                        }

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
    @State private var patient: PatientItem?
    @State private var patientLoadError: String?
    @State private var memberId = ""
    @State private var payerSearch = ""
    @State private var selectedPayer: String?
    @State private var payers: [PayerItem] = []
    @State private var isChecking = false
    @State private var resultCheckId: String?
    @State private var runError: String?

    private var canSubmit: Bool {
        !memberId.isEmpty && selectedPayer != nil && patient != nil && !isChecking
    }

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            List {
                if let runError {
                    Section {
                        ErrorBanner(message: runError) { self.runError = nil }
                            .listRowBackground(Color.clear)
                            .listRowInsets(EdgeInsets())
                    }
                }
                if let patientLoadError {
                    Section {
                        ErrorBanner(
                            message: "Couldn't load patient: \(patientLoadError)",
                            onRetry: { Task { await loadPatient() } }
                        ) {
                            self.patientLoadError = nil
                        }
                        .listRowBackground(Color.clear)
                        .listRowInsets(EdgeInsets())
                    }
                }
                if let patient {
                    Section("Patient") {
                        HStack {
                            Text(patient.displayName).foregroundStyle(Color.clTextPrimary)
                            Spacer()
                            if let dob = patient.dateOfBirth {
                                Text(dob).font(.caption).foregroundStyle(Color.clTextSecondary)
                            }
                        }
                    }
                    .listRowBackground(Color.clSurface)
                }

                Section("Insurance Info") {
                    TextField("Member ID", text: $memberId)
                        .foregroundStyle(Color.clTextPrimary)
                        .autocorrectionDisabled()
                }
                .listRowBackground(Color.clSurface)

                Section("Payer") {
                    TextField("Search payer...", text: $payerSearch)
                        .foregroundStyle(Color.clTextPrimary)
                        .autocorrectionDisabled()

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
                        .background(canSubmit ? Color.clCyan : Color.clTextTertiary)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                    }
                    .disabled(!canSubmit)
                }
                .listRowBackground(Color.clBackground)
            }
            .scrollContentBackground(.hidden)
        }
        .navigationTitle("Eligibility Check")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .navigationDestination(item: $resultCheckId) { checkId in
            EligibilityResultView(checkId: checkId)
        }
        .task { await loadPatient() }
        .task(id: payerSearch) { await debouncedPayerSearch() }
    }

    private func loadPatient() async {
        do {
            patient = try await apiClient.request(.benPatientDetail(patientId: patientId))
            patientLoadError = nil
        } catch {
            DebugLog.write("RunEligibilityCheck loadPatient FAILED: \(error)", tag: "BEN")
            patientLoadError = error.localizedDescription
        }
    }

    private func debouncedPayerSearch() async {
        guard payerSearch.count >= 2 else { payers = []; return }
        do {
            try await Task.sleep(for: .milliseconds(250))
        } catch {
            return
        }
        do {
            payers = try await apiClient.request(.benPayerSearch(query: payerSearch, limit: 10))
        } catch {
            DebugLog.write("searchPayers FAILED: \(error)", tag: "BEN")
        }
    }

    private func runCheck() async {
        guard let patient else { return }
        isChecking = true
        let body = SmartVerifyRequest(
            firstName: patient.firstName ?? "",
            lastName: patient.lastName ?? "",
            dateOfBirth: patient.dateOfBirth ?? "",
            memberId: memberId,
            payerName: selectedPayer
        )
        do {
            let response: SmartVerifyResponse = try await apiClient.request(.benSmartVerify(body: body))
            guard let checkId = response.checkId else {
                Haptics.error()
                runError = "Server didn't return a check ID. Try again."
                isChecking = false
                return
            }
            resultCheckId = checkId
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

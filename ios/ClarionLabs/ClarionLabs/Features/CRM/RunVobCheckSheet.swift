import SwiftUI

struct RunVobCheckSheet: View {
    let leadId: Int
    let lead: LeadDetail

    @Environment(APIClient.self) private var apiClient
    @Environment(\.dismiss) private var dismiss

    // Patient
    @State private var firstName: String = ""
    @State private var lastName: String = ""
    @State private var dob: String = ""   // YYYY-MM-DD
    @State private var gender: String = "U"

    // Payer / member
    @State private var payerName: String = ""
    @State private var payerId: String = ""
    @State private var memberId: String = ""
    @State private var groupNumber: String = ""

    // Subscriber
    @State private var subscriberRelationship: String = "self"
    @State private var subscriberFirstName: String = ""
    @State private var subscriberLastName: String = ""
    @State private var subscriberDob: String = ""

    // State
    @State private var isSubmitting = false
    @State private var result: RunVobCheckResponse?
    @State private var errorMessage: String?

    private let relationships = ["self", "spouse", "child", "other"]
    private let genders = [("U", "Unknown"), ("M", "Male"), ("F", "Female")]

    var body: some View {
        NavigationStack {
            Form {
                if let r = result {
                    resultSection(r)
                }

                Section("Patient") {
                    TextField("First Name", text: $firstName)
                    TextField("Last Name", text: $lastName)
                    TextField("DOB (YYYY-MM-DD)", text: $dob)
                        .keyboardType(.numbersAndPunctuation)
                        .autocorrectionDisabled()
                    Picker("Gender", selection: $gender) {
                        ForEach(genders, id: \.0) { code, label in
                            Text(label).tag(code)
                        }
                    }
                }

                Section("Insurance") {
                    TextField("Payer Name", text: $payerName)
                    TextField("Stedi Payer ID", text: $payerId)
                        .autocorrectionDisabled()
                    TextField("Member ID", text: $memberId)
                        .autocorrectionDisabled()
                    TextField("Group # *", text: $groupNumber)
                        .autocorrectionDisabled()
                }

                Section("Subscriber") {
                    Picker("Relationship", selection: $subscriberRelationship) {
                        ForEach(relationships, id: \.self) { r in
                            Text(r.capitalized).tag(r)
                        }
                    }
                    if subscriberRelationship != "self" {
                        TextField("Subscriber First Name", text: $subscriberFirstName)
                        TextField("Subscriber Last Name", text: $subscriberLastName)
                        TextField("Subscriber DOB (YYYY-MM-DD)", text: $subscriberDob)
                            .keyboardType(.numbersAndPunctuation)
                            .autocorrectionDisabled()
                    }
                }

                if let err = errorMessage {
                    Section {
                        Text(err)
                            .font(.caption)
                            .foregroundStyle(Color.clError)
                    }
                }
            }
            .navigationTitle("Run VOB Check")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button {
                        Task { await submit() }
                    } label: {
                        if isSubmitting {
                            ProgressView().controlSize(.small)
                        } else {
                            Text("Run Check").fontWeight(.semibold)
                        }
                    }
                    .disabled(!isValid || isSubmitting)
                }
            }
            .onAppear { prefill() }
        }
    }

    // MARK: - Result

    @ViewBuilder
    private func resultSection(_ r: RunVobCheckResponse) -> some View {
        Section {
            HStack(spacing: 10) {
                Image(systemName: r.isActive == true ? "checkmark.shield.fill" : (r.success ? "exclamationmark.shield" : "xmark.shield"))
                    .font(.title2)
                    .foregroundStyle(r.isActive == true ? Color.clGreen : (r.success ? Color.clWarning : Color.clError))
                VStack(alignment: .leading, spacing: 2) {
                    Text(r.isActive == true ? "Coverage Active" : (r.success ? (r.coverageStatus ?? "Completed") : "Check Failed"))
                        .font(.headline)
                        .foregroundStyle(Color.clTextPrimary)
                    if let p = r.planName ?? r.payerName {
                        Text(p).font(.caption).foregroundStyle(Color.clTextSecondary)
                    }
                }
                Spacer()
            }
            if r.success {
                resultRow("Deductible Remaining", currency(r.indDeductibleRemaining))
                resultRow("OOP Remaining", currency(r.indOopRemaining))
                resultRow("Copay", currency(r.copayAmount))
                resultRow("Coinsurance", r.coinsurancePercent.map { String(format: "%.0f%%", $0) })
                if let pa = r.priorAuthRequired {
                    resultRow("Prior Auth", pa ? "Required" : "Not Required")
                }
                resultRow("Check ID", r.checkId)
            }
            if let msg = r.errorMessage, !msg.isEmpty {
                Text(msg)
                    .font(.caption)
                    .foregroundStyle(Color.clError)
            }
        } header: {
            Text("Result")
        }
    }

    private func resultRow(_ label: String, _ value: String?) -> some View {
        HStack {
            Text(label).font(.caption).foregroundStyle(Color.clTextSecondary)
            Spacer()
            Text(value ?? "—")
                .font(.caption).fontWeight(.medium)
                .foregroundStyle(Color.clTextPrimary)
        }
    }

    private func currency(_ v: Double?) -> String? {
        guard let v else { return nil }
        return SynthFormat.currency(v)
    }

    // MARK: - Prefill & submit

    private func prefill() {
        if firstName.isEmpty, lastName.isEmpty {
            if let name = lead.patientName, !name.isEmpty {
                let parts = name.split(separator: " ", maxSplits: 1).map(String.init)
                firstName = parts.first ?? ""
                lastName = parts.count > 1 ? parts[1] : ""
            } else if let fli = lead.firstNameLastInitial {
                // "John D." → firstName "John"
                firstName = fli.split(separator: " ").first.map(String.init) ?? fli
            }
        }
        if dob.isEmpty, let d = lead.patientDob, !d.isEmpty { dob = String(d.prefix(10)) }
        if gender == "U", let g = lead.patientGender, !g.isEmpty {
            let upper = g.uppercased()
            if upper.hasPrefix("M") { gender = "M" }
            else if upper.hasPrefix("F") { gender = "F" }
        }
        if payerName.isEmpty {
            payerName = lead.insuranceCompany ?? lead.insuranceName ?? ""
        }
        if memberId.isEmpty {
            memberId = lead.insuranceMemberId ?? lead.policyNumber ?? ""
        }
        if groupNumber.isEmpty {
            groupNumber = lead.insuranceGroupNumber ?? lead.groupId ?? ""
        }
        if let rel = lead.subscriberRelationship?.lowercased(), !rel.isEmpty, relationships.contains(rel) {
            subscriberRelationship = rel
        }
        if subscriberDob.isEmpty, let d = lead.subscriberDob, !d.isEmpty {
            subscriberDob = String(d.prefix(10))
        }
        if let name = lead.subscriberName, !name.isEmpty, subscriberFirstName.isEmpty {
            let parts = name.split(separator: " ", maxSplits: 1).map(String.init)
            subscriberFirstName = parts.first ?? ""
            subscriberLastName = parts.count > 1 ? parts[1] : ""
        }
    }

    private var isValid: Bool {
        !firstName.isEmpty && !lastName.isEmpty && !dob.isEmpty &&
        !payerName.isEmpty && !payerId.isEmpty && !memberId.isEmpty &&
        !groupNumber.isEmpty
    }

    @MainActor
    private func submit() async {
        guard !isSubmitting, isValid else { return }
        isSubmitting = true
        errorMessage = nil
        defer { isSubmitting = false }

        let body = RunVobCheckRequest(
            firstName: firstName,
            lastName: lastName,
            dateOfBirth: dob,
            gender: gender,
            payerId: payerId,
            payerName: payerName,
            memberId: memberId,
            groupNumber: groupNumber,
            subscriberFirstName: subscriberRelationship == "self" ? nil : (subscriberFirstName.isEmpty ? nil : subscriberFirstName),
            subscriberLastName: subscriberRelationship == "self" ? nil : (subscriberLastName.isEmpty ? nil : subscriberLastName),
            subscriberDob: subscriberRelationship == "self" ? nil : (subscriberDob.isEmpty ? nil : subscriberDob),
            subscriberRelationship: subscriberRelationship
        )

        do {
            let r: RunVobCheckResponse = try await apiClient.request(
                .crmRunVobCheck(leadId: leadId, body: body)
            )
            self.result = r
            Haptics.success()
        } catch {
            DebugLog.write("crmRunVobCheck FAILED: \(error)", tag: "CRM_VOB")
            errorMessage = (error as? APIError)?.errorDescription ?? "VOB check failed. \(error.localizedDescription)"
            Haptics.error()
        }
    }
}

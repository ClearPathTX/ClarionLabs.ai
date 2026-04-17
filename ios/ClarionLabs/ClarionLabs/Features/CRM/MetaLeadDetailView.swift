import SwiftUI

enum MetaLeadTab: String, CaseIterable {
    case details = "Details"
    case activity = "Activity"
    case chatter = "Chatter"

    var icon: String {
        switch self {
        case .details: return "doc.text"
        case .activity: return "clock"
        case .chatter: return "bubble.left.and.bubble.right"
        }
    }
}

struct MetaLeadDetailView: View {
    let leadId: Int
    @Environment(APIClient.self) private var apiClient
    @State private var lead: MetaLead?
    @State private var isLoading = true
    @State private var loadError: String?
    @State private var toggleError: String?
    @State private var showEdit = false
    @State private var activeTab: MetaLeadTab = .details

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if isLoading && lead == nil {
                ProgressView()
                    .tint(Color.clCyan)
            } else if let lead {
                content(lead)
            } else if let loadError {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Lead",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { await loadLead() }
                }
            }
        }
        .navigationTitle(lead?.displayName ?? "Meta Lead")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    Haptics.light()
                    showEdit = true
                } label: {
                    Image(systemName: "pencil.circle.fill")
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
        .sheet(isPresented: $showEdit) {
            if let lead {
                MetaLeadEditSheet(lead: lead, apiClient: apiClient) { updated in
                    self.lead = updated
                }
            }
        }
        .task { await loadLead() }
    }

    @ViewBuilder
    private func content(_ lead: MetaLead) -> some View {
        ScrollView {
            VStack(spacing: 16) {
                if let err = toggleError {
                    ErrorBanner(message: err) { toggleError = nil }
                }
                // KPI badges
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 10) {
                        kpiBadge(title: "VOB", value: lead.vobVerified == true ? "Verified" : "N/A",
                                 icon: "checkmark.shield", color: lead.vobVerified == true ? Color.clGreen : Color.clTextTertiary)
                        kpiBadge(title: "Admitted", value: lead.admitted == true ? "Yes" : "No",
                                 icon: "heart.fill", color: lead.admitted == true ? Color.clGreen : Color.clTextTertiary)
                        if let status = lead.dialerStatus {
                            kpiBadge(title: "Status", value: status.replacingOccurrences(of: "_", with: " ").capitalized,
                                     icon: "circle.fill", color: .cyan)
                        }
                        if let rate = lead.rate, rate > 0 {
                            kpiBadge(title: "Rate", value: "$\(Int(rate))/day", icon: "dollarsign.circle", color: .clCyan)
                        }
                    }
                    .padding(.horizontal, 16)
                }
                .padding(.top, 8)

                // Tabs (parity with web details/activity/chatter)
                tabBar

                switch activeTab {
                case .details:
                    detailsTab(lead)
                case .activity:
                    comingSoonCard(
                        icon: "clock",
                        title: "Activity Timeline",
                        subtitle: "Activity tracking coming soon..."
                    )
                case .chatter:
                    comingSoonCard(
                        icon: "bubble.left.and.bubble.right",
                        title: "Chatter",
                        subtitle: "Team collaboration coming soon..."
                    )
                }
            }
            .padding(16)
        }
    }

    @ViewBuilder
    private var tabBar: some View {
        HStack(spacing: 4) {
            ForEach(MetaLeadTab.allCases, id: \.self) { tab in
                Button {
                    Haptics.light()
                    withAnimation(.easeInOut(duration: 0.15)) { activeTab = tab }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: tab.icon).font(.caption)
                        Text(tab.rawValue).font(.caption).fontWeight(.semibold)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .frame(maxWidth: .infinity)
                    .foregroundStyle(activeTab == tab ? Color.clCyan : Color.clTextSecondary)
                    .background(activeTab == tab ? Color.clCyan.opacity(0.12) : Color.clear)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(4)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    @ViewBuilder
    private func detailsTab(_ lead: MetaLead) -> some View {
        VStack(spacing: 16) {
            // Contact Info
            sectionCard(title: "Contact") {
                row("Name", lead.fullName)
                row("Phone", lead.phoneNumber)
                row("State", lead.state)
                row("Platform", lead.platform)
            }

            // Campaign Info
            sectionCard(title: "Campaign") {
                row("Campaign", lead.campaignName)
                row("Ad Set", lead.adsetName)
                row("Ad", lead.adName)
                row("Form", lead.formName)
                row("Facility", lead.facilityName)
                if let date = lead.createdTime ?? lead.createdAt {
                    row("Created", date.formatted(.dateTime.month(.abbreviated).day().year()))
                }
            }

            // Call + Hotlist Notes (short-form per-lead notes from web)
            if (lead.callNote?.isEmpty == false) || (lead.hotlistNote?.isEmpty == false) {
                sectionCard(title: "Notes") {
                    if let call = lead.callNote, !call.isEmpty {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Call Note").font(.caption2).foregroundStyle(Color.clTextTertiary)
                            Text(call).font(.subheadline).foregroundStyle(Color.clTextPrimary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    if let hot = lead.hotlistNote, !hot.isEmpty {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Hotlist Note").font(.caption2).foregroundStyle(Color.clTextTertiary)
                            Text(hot).font(.subheadline).foregroundStyle(Color.clTextPrimary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }

            // Patient Info
            if lead.patientName != nil || lead.patientGender != nil || lead.substanceUsage != nil || lead.patientEmail != nil {
                sectionCard(title: "Patient Information") {
                    row("Caller is Pt", lead.callerIsPatient.map { $0 ? "Yes" : "No" })
                    row("Name", lead.patientName)
                    row("Email", lead.patientEmail)
                    row("Gender", lead.patientGender)
                    row("DOB", lead.patientDob)
                    row("Age", lead.patientAge.map(String.init))
                    row("Substance", lead.substanceUsage)
                    row("Prior Tx", lead.priorTreatment)
                }
            }

            // Address
            if lead.contactAddress != nil || lead.contactCity != nil || lead.contactZip != nil {
                sectionCard(title: "Address") {
                    row("Address", lead.contactAddress)
                    row("City", lead.contactCity)
                    row("State", lead.contactState ?? lead.state)
                    row("ZIP", lead.contactZip)
                }
            }

            // Emergency Contacts
            if lead.ec1Name != nil || lead.ec2Name != nil {
                sectionCard(title: "Emergency Contacts") {
                    if lead.ec1Name != nil {
                        HStack(spacing: 4) {
                            Image(systemName: "1.circle.fill").font(.caption2).foregroundStyle(Color.clCyan)
                            Text("Primary").font(.caption).fontWeight(.semibold).foregroundStyle(Color.clTextSecondary)
                        }
                        row("Name", lead.ec1Name)
                        row("Phone", lead.ec1Phone)
                        row("Email", lead.ec1Email)
                        row("Relation", lead.ec1Relationship)
                    }
                    if lead.ec2Name != nil {
                        HStack(spacing: 4) {
                            Image(systemName: "2.circle.fill").font(.caption2).foregroundStyle(Color.clCyan)
                            Text("Secondary").font(.caption).fontWeight(.semibold).foregroundStyle(Color.clTextSecondary)
                        }
                        .padding(.top, 6)
                        row("Name", lead.ec2Name)
                        row("Phone", lead.ec2Phone)
                        row("Email", lead.ec2Email)
                        row("Relation", lead.ec2Relationship)
                    }
                }
            }

            // Insurance
            if lead.insuranceName != nil || lead.policyNumber != nil || lead.primarySubscriber != nil {
                sectionCard(title: "Insurance") {
                    row("Subscriber", lead.primarySubscriber)
                    row("Sub DOB", lead.subscriberDob)
                    row("Sub Employer", lead.subscriberEmployer)
                    row("Insurance", lead.insuranceName)
                    row("Policy #", lead.policyNumber)
                    row("Group ID", lead.groupId)
                }
            }

            // Financials
            if lead.deductible != nil || lead.copay != nil || lead.fundsCollected != nil || lead.outOfPocketMax != nil {
                sectionCard(title: "Financials") {
                    row("Deductible", formatCurrency(lead.deductible))
                    row("OOP Max", formatCurrency(lead.outOfPocketMax))
                    row("Ded Met", formatCurrency(lead.deductibleMet))
                    row("OOP Met", formatCurrency(lead.oopMet))
                    row("Ded Rem", formatCurrency(lead.deductibleRemaining))
                    row("OOP Rem", formatCurrency(lead.oopRemaining))
                    row("Co-Ins %", lead.coinsurancePercent.map { String(format: "%.0f%%", $0) })
                    row("Co-Pay", formatCurrency(lead.copay))
                    row("Collected", formatCurrency(lead.fundsCollected))
                    row("Notes", lead.financialNotes)
                }
            }

            // VOB by Facility
            sectionCard(title: "Live VOB by Facility") {
                facilityGrid(
                    facilities: MetaLead.vobFacilities,
                    isChecked: { lead.liveVob($0) },
                    onToggle: { key, newValue in
                        await toggleVob(key: key, value: newValue)
                    }
                )
            }

            // Admit Alert by Facility
            sectionCard(title: "Admit Alert by Facility") {
                facilityGrid(
                    facilities: MetaLead.admitAlertFacilities,
                    isChecked: { lead.admitAlert($0) },
                    onToggle: { key, newValue in
                        await toggleAdmitAlert(key: key, value: newValue)
                    }
                )
            }

            // Clinical
            if lead.medicalIssues != nil || lead.psychIssues != nil || lead.currentMedications != nil || lead.currentLegalIssues != nil {
                sectionCard(title: "Clinical") {
                    row("Medical", lead.medicalIssues)
                    row("Psych", lead.psychIssues)
                    row("Medications", lead.currentMedications)
                    row("Legal", lead.currentLegalIssues)
                }
            }

            // Admit Alert
            if lead.projectedAdmitDatetime != nil || lead.firstNameLastInitial != nil || lead.specialNotes != nil || lead.discussedTreatmentPlan != nil {
                sectionCard(title: "Admit Alert") {
                    row("Name / Initial", lead.firstNameLastInitial)
                    if let admitDate = lead.projectedAdmitDatetime {
                        row("Admit Date", admitDate.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                    }
                    row("Tx Plan", lead.discussedTreatmentPlan)
                    row("Discharge", lead.projectedDischargePlan)
                    row("How Pt Insured", lead.howPtRemainingInsured)
                    row("FMLA/COBRA", lead.needsFmlaCobra)
                    if let special = lead.specialNotes, !special.isEmpty {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Special Notes").font(.caption2).foregroundStyle(Color.clTextTertiary)
                            Text(special).font(.subheadline).foregroundStyle(Color.clTextPrimary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }

            // Form Responses (raw Meta lead form submission)
            if let responses = lead.formResponses, !responses.isEmpty {
                sectionCard(title: "Form Responses") {
                    ForEach(responses.keys.sorted(), id: \.self) { key in
                        let label = key
                            .replacingOccurrences(of: "_", with: " ")
                            .capitalized
                        row(label, responses[key].map { formRowValue($0) } ?? nil)
                    }
                }
            }

            // Legacy long-form notes
            if let notes = lead.notes, !notes.isEmpty {
                sectionCard(title: "Notes (Legacy)") {
                    Text(notes)
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextPrimary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }

    @ViewBuilder
    private func comingSoonCard(icon: String, title: String, subtitle: String) -> some View {
        VStack(spacing: 12) {
            Image(systemName: icon)
                .font(.largeTitle)
                .foregroundStyle(Color.clCyan)
            Text(title)
                .font(.headline)
                .foregroundStyle(Color.clTextPrimary)
            Text(subtitle)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 40)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    private func formRowValue(_ v: JSONValue) -> String? {
        switch v {
        case .string(let s): return s.isEmpty ? nil : s
        case .int(let n): return String(n)
        case .double(let n): return String(n)
        case .bool(let b): return b ? "Yes" : "No"
        case .null: return nil
        case .array(let a):
            let parts = a.compactMap { formRowValue($0) }
            return parts.isEmpty ? nil : parts.joined(separator: ", ")
        case .object:
            return "—"
        }
    }

    @ViewBuilder
    private func kpiBadge(title: String, value: String, icon: String, color: Color) -> some View {
        VStack(spacing: 4) {
            Image(systemName: icon)
                .font(.caption)
                .foregroundStyle(color)
            Text(value)
                .font(.caption)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clTextPrimary)
            Text(title)
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)
        }
        .frame(minWidth: 80)
        .padding(8)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    @ViewBuilder
    private func sectionCard(title: String, @ViewBuilder content: () -> some View) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title)
                .font(.subheadline)
                .fontWeight(.semibold)
                .foregroundStyle(Color.clCyan)

            VStack(spacing: 8) {
                content()
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 10))
        }
    }

    @ViewBuilder
    private func row(_ label: String, _ value: String?) -> some View {
        if let value, !value.isEmpty {
            HStack {
                Text(label)
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
                    .frame(width: 80, alignment: .leading)
                Text(value)
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
            }
        }
    }

    // MARK: - Facility grid

    @ViewBuilder
    private func facilityGrid(
        facilities: [(key: String, label: String)],
        isChecked: @escaping (String) -> Bool,
        onToggle: @escaping (String, Bool) async -> Void
    ) -> some View {
        LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 6) {
            ForEach(facilities, id: \.key) { facility in
                let checked = isChecked(facility.key)
                Button {
                    Haptics.light()
                    Task { await onToggle(facility.key, !checked) }
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: checked ? "checkmark.square.fill" : "square")
                            .font(.caption)
                            .foregroundStyle(checked ? Color.clGreen : Color.clTextTertiary)
                        Text(facility.label)
                            .font(.caption)
                            .foregroundStyle(checked ? Color.clTextPrimary : Color.clTextSecondary)
                            .lineLimit(1)
                        Spacer(minLength: 0)
                    }
                    .padding(.vertical, 4)
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func formatCurrency(_ value: Double?) -> String? {
        guard let value else { return nil }
        if value == 0 { return "$0" }
        return String(format: "$%.0f", value)
    }

    // MARK: - Toggle handlers

    private func toggleVob(key: String, value: Bool) async {
        do {
            let body = MetaLeadUpdateRequest.vob(facilityKey: key, value: value)
            let updated: MetaLead = try await apiClient.request(.metaLeadUpdate(leadId: leadId, body: body))
            lead = updated
            Haptics.success()
        } catch {
            DebugLog.write("toggleVob[\(key)] FAILED: \(error)", tag: "META_DETAIL")
            toggleError = "Failed to update VOB: \(error.localizedDescription)"
            Haptics.error()
        }
    }

    private func toggleAdmitAlert(key: String, value: Bool) async {
        do {
            let body = MetaLeadUpdateRequest.admitAlert(facilityKey: key, value: value)
            let updated: MetaLead = try await apiClient.request(.metaLeadUpdate(leadId: leadId, body: body))
            lead = updated
            Haptics.success()
        } catch {
            DebugLog.write("toggleAdmitAlert[\(key)] FAILED: \(error)", tag: "META_DETAIL")
            toggleError = "Failed to update Admit Alert: \(error.localizedDescription)"
            Haptics.error()
        }
    }

    private func loadLead() async {
        isLoading = true
        do {
            lead = try await apiClient.request(.metaLeadDetail(leadId: leadId))
            loadError = nil
        } catch {
            DebugLog.write("loadLead FAILED: \(error)", tag: "META_DETAIL")
            loadError = error.localizedDescription
        }
        isLoading = false
    }
}

// MARK: - Meta Lead Edit Sheet

struct MetaLeadEditSheet: View {
    let lead: MetaLead
    let apiClient: APIClient
    let onSaved: (MetaLead) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var isSaving = false
    @State private var saveError: String?

    // Contact
    @State private var fullName: String
    @State private var phoneNumber: String
    @State private var state: String
    @State private var disposition: String
    @State private var notes: String
    @State private var callNote: String
    @State private var hotlistNote: String
    @State private var dialerStatus: String

    // Patient
    @State private var patientName: String
    @State private var patientEmail: String
    @State private var patientGender: String
    @State private var patientDob: String
    @State private var patientAge: String
    @State private var substanceUsage: String
    @State private var priorTreatment: String

    // Address
    @State private var contactAddress: String
    @State private var contactCity: String
    @State private var contactState: String
    @State private var contactZip: String

    // Insurance
    @State private var insuranceName: String
    @State private var policyNumber: String
    @State private var groupId: String
    @State private var primarySubscriber: String
    @State private var subscriberDob: String
    @State private var subscriberEmployer: String
    @State private var deductible: String
    @State private var deductibleMet: String
    @State private var deductibleRemaining: String
    @State private var outOfPocketMax: String
    @State private var oopMet: String
    @State private var oopRemaining: String
    @State private var copay: String
    @State private var coinsurancePercent: String

    // Clinical
    @State private var medicalIssues: String
    @State private var psychIssues: String
    @State private var currentMedications: String
    @State private var currentLegalIssues: String

    // Treatment / Admit Alert
    @State private var firstNameLastInitial: String
    @State private var dischargePlan: String
    @State private var treatmentPlan: String
    @State private var howPtRemainingInsured: String
    @State private var needsFmlaCobra: String
    @State private var specialNotes: String

    // Financial
    @State private var fundsCollected: String
    @State private var financialNotes: String

    // Emergency Contacts
    @State private var ec1Name: String
    @State private var ec1Phone: String
    @State private var ec1Email: String
    @State private var ec1Relationship: String
    @State private var ec2Name: String
    @State private var ec2Phone: String
    @State private var ec2Email: String
    @State private var ec2Relationship: String

    init(lead: MetaLead, apiClient: APIClient, onSaved: @escaping (MetaLead) -> Void) {
        self.lead = lead
        self.apiClient = apiClient
        self.onSaved = onSaved
        _fullName = State(initialValue: lead.fullName ?? "")
        _phoneNumber = State(initialValue: lead.phoneNumber ?? "")
        _state = State(initialValue: lead.state ?? "")
        _disposition = State(initialValue: lead.disposition ?? "")
        _notes = State(initialValue: lead.notes ?? "")
        _callNote = State(initialValue: lead.callNote ?? "")
        _hotlistNote = State(initialValue: lead.hotlistNote ?? "")
        _dialerStatus = State(initialValue: lead.dialerStatus ?? "")
        _patientName = State(initialValue: lead.patientName ?? "")
        _patientEmail = State(initialValue: lead.patientEmail ?? "")
        _patientGender = State(initialValue: lead.patientGender ?? "")
        _patientDob = State(initialValue: lead.patientDob ?? "")
        _patientAge = State(initialValue: lead.patientAge.map(String.init) ?? "")
        _substanceUsage = State(initialValue: lead.substanceUsage ?? "")
        _priorTreatment = State(initialValue: lead.priorTreatment ?? "")
        _contactAddress = State(initialValue: lead.contactAddress ?? "")
        _contactCity = State(initialValue: lead.contactCity ?? "")
        _contactState = State(initialValue: lead.contactState ?? "")
        _contactZip = State(initialValue: lead.contactZip ?? "")
        _insuranceName = State(initialValue: lead.insuranceName ?? "")
        _policyNumber = State(initialValue: lead.policyNumber ?? "")
        _groupId = State(initialValue: lead.groupId ?? "")
        _primarySubscriber = State(initialValue: lead.primarySubscriber ?? "")
        _subscriberDob = State(initialValue: lead.subscriberDob ?? "")
        _subscriberEmployer = State(initialValue: lead.subscriberEmployer ?? "")
        _deductible = State(initialValue: lead.deductible.map { String($0) } ?? "")
        _deductibleMet = State(initialValue: lead.deductibleMet.map { String($0) } ?? "")
        _deductibleRemaining = State(initialValue: lead.deductibleRemaining.map { String($0) } ?? "")
        _outOfPocketMax = State(initialValue: lead.outOfPocketMax.map { String($0) } ?? "")
        _oopMet = State(initialValue: lead.oopMet.map { String($0) } ?? "")
        _oopRemaining = State(initialValue: lead.oopRemaining.map { String($0) } ?? "")
        _copay = State(initialValue: lead.copay.map { String($0) } ?? "")
        _coinsurancePercent = State(initialValue: lead.coinsurancePercent.map { String($0) } ?? "")
        _medicalIssues = State(initialValue: lead.medicalIssues ?? "")
        _psychIssues = State(initialValue: lead.psychIssues ?? "")
        _currentMedications = State(initialValue: lead.currentMedications ?? "")
        _currentLegalIssues = State(initialValue: lead.currentLegalIssues ?? "")
        _firstNameLastInitial = State(initialValue: lead.firstNameLastInitial ?? "")
        _dischargePlan = State(initialValue: lead.projectedDischargePlan ?? "")
        _treatmentPlan = State(initialValue: lead.discussedTreatmentPlan ?? "")
        _howPtRemainingInsured = State(initialValue: lead.howPtRemainingInsured ?? "")
        _needsFmlaCobra = State(initialValue: lead.needsFmlaCobra ?? "")
        _specialNotes = State(initialValue: lead.specialNotes ?? "")
        _fundsCollected = State(initialValue: lead.fundsCollected.map { String($0) } ?? "")
        _financialNotes = State(initialValue: lead.financialNotes ?? "")
        _ec1Name = State(initialValue: lead.ec1Name ?? "")
        _ec1Phone = State(initialValue: lead.ec1Phone ?? "")
        _ec1Email = State(initialValue: lead.ec1Email ?? "")
        _ec1Relationship = State(initialValue: lead.ec1Relationship ?? "")
        _ec2Name = State(initialValue: lead.ec2Name ?? "")
        _ec2Phone = State(initialValue: lead.ec2Phone ?? "")
        _ec2Email = State(initialValue: lead.ec2Email ?? "")
        _ec2Relationship = State(initialValue: lead.ec2Relationship ?? "")
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                VStack(spacing: 0) {
                    if let err = saveError {
                        ErrorBanner(message: err) { saveError = nil }
                            .padding(.top, 8)
                    }
                    List {
                        editSection("Contact") {
                            editField("Name", text: $fullName)
                            editField("Phone", text: $phoneNumber, keyboard: .phonePad)
                            editField("State", text: $state)
                            editPicker("Status", selection: $dialerStatus, options: [
                                "", "new", "in_progress", "attempted", "connected",
                                "qualified", "not_qualified", "callback", "do_not_call",
                            ])
                            editPicker("Disposition", selection: $disposition, options: [
                                "", "voicemail", "no_answer", "busy", "wrong_number",
                                "not_interested", "callback_scheduled", "admitted",
                            ])
                        }

                        editSection("Notes") {
                            editMultiline("Call Note", text: $callNote)
                            editMultiline("Hotlist Note", text: $hotlistNote)
                            editMultiline("Notes", text: $notes)
                        }

                        editSection("Patient Info") {
                            editField("Patient Name", text: $patientName)
                            editField("Email", text: $patientEmail, keyboard: .emailAddress)
                            editPicker("Gender", selection: $patientGender, options: ["", "male", "female", "other", "prefer_not_to_say"])
                            editField("DOB", text: $patientDob)
                            editField("Age", text: $patientAge, keyboard: .numberPad)
                            editMultiline("Substance Usage", text: $substanceUsage)
                            editMultiline("Prior Treatment", text: $priorTreatment)
                        }

                        editSection("Address") {
                            editField("Address", text: $contactAddress)
                            editField("City", text: $contactCity)
                            editField("State", text: $contactState)
                            editField("ZIP", text: $contactZip)
                        }

                        editSection("Insurance") {
                            editPicker("Subscriber", selection: $primarySubscriber, options: ["", "self", "spouse", "parent", "other"])
                            editField("Sub DOB", text: $subscriberDob)
                            editField("Sub Employer", text: $subscriberEmployer)
                            editField("Insurance Name", text: $insuranceName)
                            editField("Policy #", text: $policyNumber)
                            editField("Group ID", text: $groupId)
                        }

                        editSection("Financials") {
                            editField("Deductible", text: $deductible, keyboard: .decimalPad)
                            editField("OOP Max", text: $outOfPocketMax, keyboard: .decimalPad)
                            editField("Ded Met", text: $deductibleMet, keyboard: .decimalPad)
                            editField("OOP Met", text: $oopMet, keyboard: .decimalPad)
                            editField("Ded Rem", text: $deductibleRemaining, keyboard: .decimalPad)
                            editField("OOP Rem", text: $oopRemaining, keyboard: .decimalPad)
                            editField("Copay", text: $copay, keyboard: .decimalPad)
                            editField("Coinsurance %", text: $coinsurancePercent, keyboard: .decimalPad)
                            editField("Funds Collected", text: $fundsCollected, keyboard: .decimalPad)
                            editMultiline("Financial Notes", text: $financialNotes)
                        }

                        editSection("Clinical") {
                            editMultiline("Medical Issues", text: $medicalIssues)
                            editMultiline("Psych Issues", text: $psychIssues)
                            editMultiline("Medications", text: $currentMedications)
                            editMultiline("Legal Issues", text: $currentLegalIssues)
                        }

                        editSection("Admit Alert") {
                            editField("Name / Initial", text: $firstNameLastInitial)
                            editMultiline("Treatment Plan", text: $treatmentPlan)
                            editPicker("Discharge Plan", selection: $dischargePlan, options: [
                                "", "full_continuum", "detox_only", "residential", "php", "iop",
                            ])
                            editPicker("How Pt Insured", selection: $howPtRemainingInsured, options: [
                                "", "employer", "cobra", "marketplace", "medicaid", "medicare", "self_pay",
                            ])
                            editPicker("FMLA/COBRA", selection: $needsFmlaCobra, options: ["", "yes", "no", "na"])
                            editMultiline("Special Notes", text: $specialNotes)
                        }

                        editSection("Emergency Contact 1") {
                            editField("Name", text: $ec1Name)
                            editField("Phone", text: $ec1Phone, keyboard: .phonePad)
                            editField("Email", text: $ec1Email, keyboard: .emailAddress)
                            editPicker("Relationship", selection: $ec1Relationship, options: [
                                "", "spouse", "parent", "sibling", "child", "friend", "other",
                            ])
                        }

                        editSection("Emergency Contact 2") {
                            editField("Name", text: $ec2Name)
                            editField("Phone", text: $ec2Phone, keyboard: .phonePad)
                            editField("Email", text: $ec2Email, keyboard: .emailAddress)
                            editPicker("Relationship", selection: $ec2Relationship, options: [
                                "", "spouse", "parent", "sibling", "child", "friend", "other",
                            ])
                        }
                    }
                    .scrollContentBackground(.hidden)
                }
            }
            .navigationTitle("Edit Lead")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        Task { await save() }
                    } label: {
                        if isSaving {
                            ProgressView().tint(Color.clCyan)
                        } else {
                            Text("Save").fontWeight(.semibold).foregroundStyle(Color.clCyan)
                        }
                    }
                    .disabled(isSaving)
                }
            }
        }
    }

    // MARK: - Helpers

    @ViewBuilder
    private func editSection(_ title: String, @ViewBuilder content: () -> some View) -> some View {
        Section(title) {
            content()
        }
        .listRowBackground(Color.clSurface)
    }

    @ViewBuilder
    private func editField(_ label: String, text: Binding<String>, keyboard: UIKeyboardType = .default) -> some View {
        HStack {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
                .frame(width: 100, alignment: .leading)
            TextField(label, text: text)
                .foregroundStyle(Color.clTextPrimary)
                .keyboardType(keyboard)
        }
    }

    @ViewBuilder
    private func editMultiline(_ label: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label)
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
            TextEditor(text: text)
                .foregroundStyle(Color.clTextPrimary)
                .scrollContentBackground(.hidden)
                .frame(minHeight: 60)
        }
    }

    @ViewBuilder
    private func editPicker(_ label: String, selection: Binding<String>, options: [String]) -> some View {
        HStack {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(Color.clTextSecondary)
                .frame(width: 100, alignment: .leading)
            Picker(label, selection: selection) {
                ForEach(options, id: \.self) { opt in
                    Text(opt.isEmpty ? "Select" : opt.replacingOccurrences(of: "_", with: " ").capitalized)
                        .tag(opt)
                }
            }
            .tint(Color.clCyan)
        }
    }

    private func save() async {
        isSaving = true
        saveError = nil

        let body = MetaLeadUpdateRequest(
            dialerStatus: nilIfEmpty(dialerStatus),
            fullName: nilIfEmpty(fullName),
            phoneNumber: nilIfEmpty(phoneNumber),
            state: nilIfEmpty(state),
            notes: nilIfEmpty(notes),
            callNote: nilIfEmpty(callNote),
            hotlistNote: nilIfEmpty(hotlistNote),
            disposition: nilIfEmpty(disposition),
            patientName: nilIfEmpty(patientName),
            patientEmail: nilIfEmpty(patientEmail),
            patientGender: nilIfEmpty(patientGender),
            patientDob: nilIfEmpty(patientDob),
            patientAge: Int(patientAge.trimmingCharacters(in: .whitespacesAndNewlines)),
            substanceUsage: nilIfEmpty(substanceUsage),
            priorTreatment: nilIfEmpty(priorTreatment),
            contactAddress: nilIfEmpty(contactAddress),
            contactCity: nilIfEmpty(contactCity),
            contactState: nilIfEmpty(contactState),
            contactZip: nilIfEmpty(contactZip),
            insuranceName: nilIfEmpty(insuranceName),
            policyNumber: nilIfEmpty(policyNumber),
            groupId: nilIfEmpty(groupId),
            primarySubscriber: nilIfEmpty(primarySubscriber),
            subscriberDob: nilIfEmpty(subscriberDob),
            subscriberEmployer: nilIfEmpty(subscriberEmployer),
            deductible: doubleOrNil(deductible),
            deductibleMet: doubleOrNil(deductibleMet),
            deductibleRemaining: doubleOrNil(deductibleRemaining),
            outOfPocketMax: doubleOrNil(outOfPocketMax),
            oopMet: doubleOrNil(oopMet),
            oopRemaining: doubleOrNil(oopRemaining),
            copay: doubleOrNil(copay),
            coinsurancePercent: doubleOrNil(coinsurancePercent),
            medicalIssues: nilIfEmpty(medicalIssues),
            psychIssues: nilIfEmpty(psychIssues),
            currentMedications: nilIfEmpty(currentMedications),
            currentLegalIssues: nilIfEmpty(currentLegalIssues),
            firstNameLastInitial: nilIfEmpty(firstNameLastInitial),
            projectedDischargePlan: nilIfEmpty(dischargePlan),
            discussedTreatmentPlan: nilIfEmpty(treatmentPlan),
            howPtRemainingInsured: nilIfEmpty(howPtRemainingInsured),
            needsFmlaCobra: nilIfEmpty(needsFmlaCobra),
            specialNotes: nilIfEmpty(specialNotes),
            fundsCollected: doubleOrNil(fundsCollected),
            financialNotes: nilIfEmpty(financialNotes),
            ec1Name: nilIfEmpty(ec1Name),
            ec1Phone: nilIfEmpty(ec1Phone),
            ec1Email: nilIfEmpty(ec1Email),
            ec1Relationship: nilIfEmpty(ec1Relationship),
            ec2Name: nilIfEmpty(ec2Name),
            ec2Phone: nilIfEmpty(ec2Phone),
            ec2Email: nilIfEmpty(ec2Email),
            ec2Relationship: nilIfEmpty(ec2Relationship)
        )

        do {
            let updated: MetaLead = try await apiClient.request(.metaLeadUpdate(leadId: lead.id, body: body))
            Haptics.success()
            onSaved(updated)
            dismiss()
        } catch {
            DebugLog.write("save FAILED: \(error)", tag: "META_DETAIL")
            saveError = error.localizedDescription
            Haptics.error()
        }
        isSaving = false
    }

    private func nilIfEmpty(_ s: String) -> String? {
        s.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : s
    }

    private func doubleOrNil(_ s: String) -> Double? {
        let trimmed = s.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : Double(trimmed)
    }
}

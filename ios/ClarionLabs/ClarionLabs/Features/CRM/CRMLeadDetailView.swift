import SwiftUI

struct CRMLeadDetailView: View {
    let leadId: Int
    @Environment(APIClient.self) private var apiClient
    @State private var lead: LeadDetail?
    @State private var calls: [CallDetail] = []
    @State private var notes: [NoteResponse] = []
    @State private var tasks: [TaskResponse] = []
    @State private var isLoading = true
    @State private var error: String?
    @State private var selectedTab: LeadDetailTab = .details
    @State private var showEditSheet = false
    @State private var showAddNote = false
    @State private var editingNote: NoteResponse?
    @State private var replyingToNote: NoteResponse?
    @State private var noteConfirmDelete: NoteResponse?
    @State private var showAddTask = false
    @State private var taskConfirmDelete: TaskResponse?
    @State private var relatedLeads: [RelatedLeadItem] = []
    @State private var callsError: String?
    @State private var notesError: String?
    @State private var tasksError: String?
    @State private var relatedError: String?
    @State private var mutationError: String?
    @State private var showSMSSheet = false
    @State private var smsSending = false
    @State private var smsFeedback: String?
    @State private var showRunVobSheet = false
    @State private var benEligibility: LeadBenEligibility?
    @State private var benEligibilityRequested = false
    @State private var notesPage = 1
    @State private var notesHasMore = false
    @State private var notesLoadingMore = false
    @State private var tasksPage = 1
    @State private var tasksHasMore = false
    @State private var tasksLoadingMore = false
    @State private var teamMembers: [TeamMember] = []
    @State private var taskStatusFilter: TaskStatusFilter = .open
    @State private var noteScopeFilter: NoteScopeFilter = .all

    private static let notesPageSize = AppConstants.Pagination.leadNotesPageSize
    private static let tasksPageSize = AppConstants.Pagination.leadTasksPageSize

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if isLoading && lead == nil {
                PatientDetailSkeleton()
                    .transition(.opacity)
            } else if let lead {
                content(lead)
            } else if let error, !error.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't load lead",
                    subtitle: error,
                    actionTitle: "Retry"
                ) {
                    self.error = nil
                    Task { await loadLead() }
                }
            } else {
                EmptyStateView(
                    icon: "person.crop.circle.badge.questionmark",
                    title: "Lead unavailable",
                    subtitle: nil
                )
            }
        }
        .navigationTitle(lead?.displayName ?? "Lead")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            if lead != nil {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        showEditSheet = true
                    } label: {
                        Image(systemName: "pencil.circle")
                            .foregroundStyle(Color.clCyan)
                    }
                }
            }
        }
        .sheet(isPresented: $showEditSheet) {
            if let lead {
                LeadEditSheet(lead: lead, apiClient: apiClient) { updated in
                    self.lead = updated
                }
            }
        }
        .onAppear { DebugLog.write("CRMLeadDetailView APPEAR leadId=\(leadId)", tag: "CRM_DETAIL") }
        .onDisappear { DebugLog.write("CRMLeadDetailView DISAPPEAR leadId=\(leadId)", tag: "CRM_DETAIL") }
        .task { await loadLead() }
    }

    // MARK: - Content

    @ViewBuilder
    private func content(_ lead: LeadDetail) -> some View {
        VStack(spacing: 0) {
            // Deleted banner
            if lead.isDeleted == true {
                deletedBanner(lead)
            }

            // KPI badges
            kpiBadges(lead)

            // Tab selector
            tabSelector

            // Tab content
            ScrollView {
                switch selectedTab {
                case .details:
                    detailsTab(lead)
                case .calls:
                    callsTab
                case .notes:
                    notesTab
                case .tasks:
                    tasksTab
                case .sms:
                    smsTab(lead)
                case .vob:
                    vobTab(lead)
                case .campaign:
                    campaignTab(lead)
                case .related:
                    relatedTab
                }
            }
            .refreshable { await loadAll() }
        }
    }

    // MARK: - Deleted Banner

    @ViewBuilder
    private func deletedBanner(_ lead: LeadDetail) -> some View {
        HStack(spacing: 10) {
            Image(systemName: "trash.fill")
                .foregroundStyle(Color.clError)
            VStack(alignment: .leading, spacing: 2) {
                Text("This lead is deleted")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clTextPrimary)
                if let deletedAt = lead.deletedAt {
                    Text("Deleted \(deletedAt.formatted(.relative(presentation: .numeric)))")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            Spacer()
            Button {
                Task { await restoreLead() }
            } label: {
                Text("Restore")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(.white)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 6)
                    .background(Color.clCyan)
                    .clipShape(Capsule())
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(Color.clError.opacity(0.15))
    }

    private func restoreLead() async {
        do {
            try await apiClient.requestVoid(.crmRestoreLead(leadId: leadId))
            Haptics.success()
            await loadLead()
        } catch {
            DebugLog.write("restoreLead FAILED: \(error)", tag: "CRM_DETAIL")
            Haptics.error()
            self.error = "Couldn't restore: \(error.localizedDescription)"
        }
    }

    // MARK: - KPI Badges

    @ViewBuilder
    private func kpiBadges(_ lead: LeadDetail) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 10) {
                kpiBadge(
                    title: "VOB",
                    value: lead.vobVerified == true ? "Verified" : "Not Verified",
                    icon: "checkmark.shield",
                    color: lead.vobVerified == true ? Color.clGreen : Color.clTextTertiary
                )
                kpiBadge(
                    title: "Admitted",
                    value: lead.admitted == true ? "Yes" : "No",
                    icon: "heart.fill",
                    color: lead.admitted == true ? Color.clGreen : Color.clTextTertiary
                )
                if let rate = lead.rate, rate > 0 {
                    kpiBadge(title: "Rate", value: "$\(Int(rate))/day", icon: "dollarsign.circle", color: Color.clCyan)
                }
                if let status = lead.status {
                    kpiBadge(title: "Status", value: status.capitalized, icon: "circle.fill", color: statusColor(status))
                }
                if let score = lead.leadScore {
                    kpiBadge(
                        title: "Score",
                        value: "\(Int(score))",
                        icon: "star.fill",
                        color: score > 70 ? Color.clGreen : score > 40 ? Color.clWarning : Color.clError
                    )
                }
                if let completeness = lead.completenessScore {
                    kpiBadge(
                        title: "Complete",
                        value: "\(Int(completeness * 100))%",
                        icon: "chart.pie.fill",
                        color: completeness > 0.7 ? Color.clGreen : completeness > 0.4 ? Color.clWarning : Color.clTextTertiary
                    )
                }
                if lead.isHotlist == true {
                    kpiBadge(title: "Hotlist", value: "Active", icon: "flame.fill", color: .orange)
                }
                if lead.missedCall == true {
                    kpiBadge(title: "Missed", value: "Call", icon: "phone.down.fill", color: Color.clError)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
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

    // MARK: - Tab Selector

    private var tabSelector: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 20) {
                ForEach(LeadDetailTab.allCases, id: \.self) { tab in
                    Button {
                        Haptics.selection()
                        selectedTab = tab
                        if tab == .calls && calls.isEmpty { Task { await loadCalls() } }
                        if tab == .notes && notes.isEmpty { Task { await loadNotes() } }
                        if tab == .tasks && tasks.isEmpty { Task { await loadTasks() } }
                        if tab == .sms && notes.isEmpty { Task { await loadNotes() } }
                        if tab == .related && relatedLeads.isEmpty { Task { await loadRelated() } }
                        if tab == .vob && !benEligibilityRequested { Task { await loadBenEligibility() } }
                    } label: {
                        VStack(spacing: 6) {
                            Text(tab.rawValue)
                                .font(.caption)
                                .fontWeight(selectedTab == tab ? .semibold : .regular)
                                .foregroundStyle(selectedTab == tab ? Color.clCyan : Color.clTextSecondary)
                            Rectangle()
                                .fill(selectedTab == tab ? Color.clCyan : Color.clear)
                                .frame(height: 2)
                        }
                    }
                    .fixedSize()
                }
            }
            .padding(.horizontal, 16)
        }
        .background(Color.clSurface.opacity(0.5))
    }

    // MARK: - Details Tab

    @ViewBuilder
    private func detailsTab(_ lead: LeadDetail) -> some View {
        VStack(spacing: 16) {
            // Contact Info
            detailSection(title: "Contact Information") {
                detailRow("Name", lead.contactName)
                detailRow("Phone", lead.contactPhone)
                detailRow("Email", lead.contactEmail)
                detailRow("Address", lead.contactAddress)
                detailRow("City", lead.contactCity)
                detailRow("State", lead.contactState)
                detailRow("ZIP", lead.contactZip)
            }

            // Campaign Info
            detailSection(title: "Campaign") {
                detailRow("Campaign", lead.campaignName)
                detailRow("Ad Group", lead.adGroupName)
                detailRow("Source", lead.leadSource)
                detailRow("Facility", lead.facilityName)
                if let date = lead.leadCreatedAt {
                    detailRow("Created", date.formatted(.dateTime.month(.abbreviated).day().year()))
                }
            }

            // Patient Info (if available)
            if lead.patientName != nil || lead.patientDob != nil || lead.patientGender != nil || lead.callerIsPatient != nil {
                detailSection(title: "Patient Information") {
                    detailRow("Name", lead.patientName)
                    detailRow("DOB", lead.patientDob)
                    detailRow("Gender", lead.patientGender)
                    if let age = lead.patientAge { detailRow("Age", "\(age)") }
                    if let callerIsPatient = lead.callerIsPatient {
                        detailRow("Caller Is Patient", callerIsPatient ? "Yes" : "No")
                    }
                    if let optIn = lead.patientEmailOptIn {
                        detailRow("Email Opt-In", optIn ? "Yes" : "No")
                    }
                }
            }

            // Clinical (if available)
            if lead.substanceOfAbuse != nil || lead.substanceUsage != nil || lead.levelOfCare != nil || lead.priorTreatment != nil {
                detailSection(title: "Clinical") {
                    detailRow("Substance", lead.substanceOfAbuse ?? lead.substanceUsage)
                    detailRow("Level of Care", lead.levelOfCare)
                    detailRow("Prior Treatment", lead.priorTreatment ?? lead.treatmentHistory)
                    detailRow("Mental Health", lead.mentalHealthDiagnosis ?? lead.psychIssues)
                    detailRow("Medications", lead.currentMedications)
                    detailRow("Medical", lead.medicalConditions ?? lead.medicalIssues)
                    detailRow("Legal Issues", lead.currentLegalIssues)
                }
            }

            // Emergency Contacts (EC1 + EC2)
            if lead.ec1Name != nil || lead.emergencyContactName != nil || lead.ec2Name != nil {
                detailSection(title: "Emergency Contacts") {
                    if let name = lead.ec1Name ?? lead.emergencyContactName, !name.isEmpty {
                        detailRow("EC1 Name", name)
                        detailRow("EC1 Phone", lead.ec1Phone ?? lead.emergencyContactPhone)
                        detailRow("EC1 Email", lead.ec1Email)
                        detailRow("EC1 Relation", lead.ec1Relationship ?? lead.emergencyContactRelationship)
                    }
                    if let name = lead.ec2Name, !name.isEmpty {
                        detailRow("EC2 Name", name)
                        detailRow("EC2 Phone", lead.ec2Phone)
                        detailRow("EC2 Email", lead.ec2Email)
                        detailRow("EC2 Relation", lead.ec2Relationship)
                    }
                }
            }

            // Travel (Salesforce parity)
            if lead.travelType != nil || lead.airportLocation != nil || lead.airlineFlight != nil || lead.departureDatetime != nil {
                detailSection(title: "Travel") {
                    detailRow("Type", lead.travelType)
                    detailRow("Airport", lead.airportLocation)
                    detailRow("Airline", lead.airlineName)
                    detailRow("Flight #", lead.flightNumber ?? lead.airlineFlight)
                    detailRow("Confirmation", lead.flightConfirmation)
                    detailRow("Route", lead.flightRoute)
                    detailRow("From", lead.departureCityState)
                    detailRow("To", lead.arrivalCityState)
                    if let dep = lead.departureDatetime {
                        detailRow("Departure", dep.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                    }
                    if let arr = lead.arrivalDatetime {
                        detailRow("Arrival", arr.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                    }
                    if let cost = lead.flightCost, cost > 0 {
                        detailRow("Cost", "$\(Int(cost))")
                    }
                    detailRow("Appearance", lead.appearanceDescription)
                    detailRow("Notes", lead.travelNotes)
                }
            }

            // Admit Alert
            if lead.projectedAdmitDatetime != nil || lead.firstNameLastInitial != nil || lead.projectedDischargePlan != nil {
                detailSection(title: "Admit Alert") {
                    detailRow("Patient", lead.firstNameLastInitial)
                    if let admit = lead.projectedAdmitDatetime {
                        detailRow("Projected Admit", admit.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                    }
                    detailRow("Discharge Plan", lead.projectedDischargePlan)
                    detailRow("Treatment Plan", lead.discussedTreatmentPlan)
                    detailRow("Remaining Insured", lead.howPtRemainingInsured)
                    detailRow("FMLA/COBRA", lead.needsFmlaCobra)
                    detailRow("Special Notes", lead.specialNotes)
                }
            }

            // Notes
            if let notes = lead.notes, !notes.isEmpty {
                detailSection(title: "Notes") {
                    Text(notes)
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextPrimary)
                }
            }
        }
        .padding(16)
    }

    // MARK: - Calls Tab

    @ViewBuilder
    private var callsTab: some View {
        if let callsError, calls.isEmpty {
            EmptyStateView(
                icon: "exclamationmark.triangle",
                title: "Couldn't Load Calls",
                subtitle: callsError,
                actionTitle: "Retry"
            ) {
                Task { await loadCalls() }
            }
            .padding(.top, 40)
        } else if calls.isEmpty {
            EmptyStateView(icon: "phone", title: "No Calls", subtitle: "No call history for this lead")
                .padding(.top, 40)
        } else {
            LazyVStack(spacing: 12) {
                if let callsError {
                    ErrorBanner(
                        message: "Call list may be stale: \(callsError)",
                        onRetry: { Task { await loadCalls() } }
                    ) {
                        self.callsError = nil
                    }
                }
                ForEach(calls) { call in
                    CallCard(call: call)
                }
            }
            .padding(16)
        }
    }

    // MARK: - Notes Tab

    /// Top-level notes with pinned sorted first, then newest.
    /// Filtered by `noteScopeFilter` — Chatter = user-generated (comment/call_note/follow_up), Activity = system.
    private var topLevelNotes: [NoteResponse] {
        let roots = notes.filter { $0.parentNoteId == nil && noteScopeFilter.matches($0.noteType) }
        let pinned = roots
            .filter { $0.isPinned == true }
            .sorted { ($0.createdAt ?? .distantPast) > ($1.createdAt ?? .distantPast) }
        let unpinned = roots
            .filter { $0.isPinned != true }
            .sorted { ($0.createdAt ?? .distantPast) > ($1.createdAt ?? .distantPast) }
        return pinned + unpinned
    }

    /// Direct replies to a note, oldest first.
    private func replies(for noteId: String) -> [NoteResponse] {
        notes
            .filter { $0.parentNoteId == noteId }
            .sorted { ($0.createdAt ?? .distantPast) < ($1.createdAt ?? .distantPast) }
    }

    private func noteRow(_ note: NoteResponse, depth: Int) -> AnyView {
        let children = depth < 2 ? replies(for: note.id) : []
        return AnyView(
            VStack(spacing: 8) {
                NoteCard(
                    note: note,
                    depth: depth,
                    canReply: depth == 0,
                    onEdit: { editingNote = note },
                    onTogglePin: { Task { await togglePin(note) } },
                    onReply: { replyingToNote = note },
                    onDelete: { noteConfirmDelete = note }
                )
                ForEach(children) { reply in
                    noteRow(reply, depth: depth + 1)
                }
            }
        )
    }

    @ViewBuilder
    private var notesTab: some View {
        VStack(spacing: 12) {
            if let mutationError {
                ErrorBanner(message: mutationError) {
                    self.mutationError = nil
                }
                .padding(.top, 12)
            }

            // Add note button
            Button {
                showAddNote = true
            } label: {
                HStack {
                    Image(systemName: "plus.circle.fill")
                    Text("Add Note")
                }
                .font(.subheadline)
                .fontWeight(.medium)
                .foregroundStyle(Color.clCyan)
                .frame(maxWidth: .infinity)
                .padding(12)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }
            .padding(.horizontal, 16)
            .padding(.top, mutationError == nil ? 12 : 0)

            Picker("Scope", selection: $noteScopeFilter) {
                ForEach(NoteScopeFilter.allCases) { f in
                    Text(f.label).tag(f)
                }
            }
            .pickerStyle(.segmented)
            .padding(.horizontal, 16)

            if let notesError, notes.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Notes",
                    subtitle: notesError,
                    actionTitle: "Retry"
                ) {
                    Task { await loadNotes() }
                }
                .padding(.top, 20)
            } else if notes.isEmpty {
                EmptyStateView(icon: "note.text", title: "No Notes", subtitle: "Add notes to track interactions")
                    .padding(.top, 20)
            } else {
                LazyVStack(spacing: 10) {
                    if let notesError {
                        ErrorBanner(
                            message: "Notes may be stale: \(notesError)",
                            onRetry: { Task { await loadNotes() } }
                        ) {
                            self.notesError = nil
                        }
                    }
                    ForEach(topLevelNotes) { note in
                        noteRow(note, depth: 0)
                    }
                    if notesHasMore {
                        Button {
                            Task { await loadNotes(append: true) }
                        } label: {
                            HStack {
                                if notesLoadingMore {
                                    ProgressView().tint(Color.clCyan)
                                } else {
                                    Image(systemName: "arrow.down.circle")
                                }
                                Text(notesLoadingMore ? "Loading..." : "Load More")
                            }
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clCyan)
                            .frame(maxWidth: .infinity)
                            .padding(10)
                            .background(Color.clSurface)
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        }
                        .disabled(notesLoadingMore)
                        .padding(.top, 4)
                    }
                }
                .padding(.horizontal, 16)
            }
        }
        .sheet(isPresented: $showAddNote) {
            NoteComposerSheet(mode: .create(parent: nil)) { content, noteType, isPinned in
                await createNote(
                    content: content,
                    noteType: noteType,
                    isPinned: isPinned,
                    parentNoteId: nil
                )
            }
            .presentationDetents([.medium, .large])
        }
        .sheet(item: $replyingToNote) { parent in
            NoteComposerSheet(mode: .create(parent: parent)) { content, _, _ in
                await createNote(
                    content: content,
                    noteType: "comment",
                    isPinned: false,
                    parentNoteId: parent.id
                )
            }
            .presentationDetents([.medium, .large])
        }
        .sheet(item: $editingNote) { note in
            NoteComposerSheet(mode: .edit(note)) { content, _, isPinned in
                await updateNote(noteId: note.id, content: content, isPinned: isPinned)
            }
            .presentationDetents([.medium, .large])
        }
        .confirmationDialog(
            "Delete this note?",
            isPresented: Binding(
                get: { noteConfirmDelete != nil },
                set: { if !$0 { noteConfirmDelete = nil } }
            ),
            titleVisibility: .visible
        ) {
            Button("Delete", role: .destructive) {
                if let note = noteConfirmDelete {
                    Task { await deleteNote(note) }
                }
            }
            Button("Cancel", role: .cancel) { noteConfirmDelete = nil }
        }
    }

    // MARK: - Tasks Tab

    @ViewBuilder
    private var taskFilterBar: some View {
        HStack(spacing: 8) {
            ForEach(TaskStatusFilter.allCases) { filter in
                Button {
                    Haptics.selection()
                    taskStatusFilter = filter
                    Task { await loadTasks() }
                } label: {
                    Text(filter.label)
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(taskStatusFilter == filter ? Color.white : Color.clTextSecondary)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(taskStatusFilter == filter ? Color.clCyan : Color.clSurface)
                        .clipShape(Capsule())
                }
            }
            Spacer()
        }
        .padding(.horizontal, 16)
    }

    @ViewBuilder
    private var tasksTab: some View {
        VStack(spacing: 12) {
            if let mutationError {
                ErrorBanner(message: mutationError) {
                    self.mutationError = nil
                }
                .padding(.top, 12)
            }

            Button {
                showAddTask = true
            } label: {
                HStack {
                    Image(systemName: "plus.circle.fill")
                    Text("Add Task")
                }
                .font(.subheadline)
                .fontWeight(.medium)
                .foregroundStyle(Color.clCyan)
                .frame(maxWidth: .infinity)
                .padding(12)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }
            .padding(.horizontal, 16)
            .padding(.top, mutationError == nil ? 12 : 0)

            taskFilterBar

            if let tasksError, tasks.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Tasks",
                    subtitle: tasksError,
                    actionTitle: "Retry"
                ) {
                    Task { await loadTasks() }
                }
                .padding(.top, 20)
            } else if tasks.isEmpty {
                EmptyStateView(icon: "checklist", title: "No Tasks", subtitle: "Create tasks for follow-ups")
                    .padding(.top, 20)
            } else {
                LazyVStack(spacing: 10) {
                    if let tasksError {
                        ErrorBanner(
                            message: "Tasks may be stale: \(tasksError)",
                            onRetry: { Task { await loadTasks() } }
                        ) {
                            self.tasksError = nil
                        }
                    }
                    ForEach(tasks) { task in
                        TaskCard(task: task, onToggle: {
                            Task { await toggleTask(task) }
                        })
                        .contextMenu {
                            Button {
                                Task { await toggleTask(task) }
                            } label: {
                                Label(
                                    task.status == "done" ? "Reopen" : "Mark Done",
                                    systemImage: task.status == "done" ? "arrow.counterclockwise.circle" : "checkmark.circle"
                                )
                            }
                            Button(role: .destructive) {
                                taskConfirmDelete = task
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }
                    }
                    if tasksHasMore {
                        Button {
                            Task { await loadTasks(append: true) }
                        } label: {
                            HStack {
                                if tasksLoadingMore {
                                    ProgressView().tint(Color.clCyan)
                                } else {
                                    Image(systemName: "arrow.down.circle")
                                }
                                Text(tasksLoadingMore ? "Loading..." : "Load More")
                            }
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clCyan)
                            .frame(maxWidth: .infinity)
                            .padding(10)
                            .background(Color.clSurface)
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        }
                        .disabled(tasksLoadingMore)
                        .padding(.top, 4)
                    }
                }
                .padding(.horizontal, 16)
            }
        }
        .sheet(isPresented: $showAddTask) {
            TaskComposerSheet(teamMembers: teamMembers) { body in
                await createTask(body)
            }
            .presentationDetents([.medium, .large])
        }
        .confirmationDialog(
            "Delete this task?",
            isPresented: Binding(
                get: { taskConfirmDelete != nil },
                set: { if !$0 { taskConfirmDelete = nil } }
            ),
            titleVisibility: .visible
        ) {
            Button("Delete", role: .destructive) {
                if let task = taskConfirmDelete {
                    Task { await deleteTask(task) }
                }
            }
            Button("Cancel", role: .cancel) { taskConfirmDelete = nil }
        }
    }

    // MARK: - SMS Tab

    private var smsHistory: [NoteResponse] {
        notes.filter { note in
            if note.content.hasPrefix("📱 SMS sent:") { return true }
            if let type = note.metadataJson?["type"], case .string(let t) = type, t == "sms_outbound" {
                return true
            }
            return false
        }
    }

    @ViewBuilder
    private func smsTab(_ lead: LeadDetail) -> some View {
        VStack(spacing: 12) {
            if let smsFeedback {
                ErrorBanner(message: smsFeedback) {
                    self.smsFeedback = nil
                }
                .padding(.top, 12)
            }

            // Recipient card
            VStack(alignment: .leading, spacing: 6) {
                Text("Send SMS")
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
                    .fontWeight(.semibold)
                HStack(spacing: 8) {
                    Image(systemName: "phone")
                        .foregroundStyle(Color.clTextSecondary)
                    Text(lead.contactPhone ?? "No phone on file")
                        .font(.subheadline)
                        .foregroundStyle(lead.contactPhone != nil ? Color.clTextPrimary : Color.clTextTertiary)
                    Spacer()
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .padding(.horizontal, 16)
            .padding(.top, smsFeedback == nil ? 12 : 0)

            // Compose button
            Button {
                showSMSSheet = true
            } label: {
                HStack {
                    Image(systemName: "paperplane.fill")
                    Text(smsSending ? "Sending..." : "New Message")
                }
                .font(.subheadline)
                .fontWeight(.medium)
                .foregroundStyle(Color.clCyan)
                .frame(maxWidth: .infinity)
                .padding(12)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }
            .disabled(lead.contactPhone == nil || smsSending)
            .opacity(lead.contactPhone == nil ? 0.5 : 1)
            .padding(.horizontal, 16)

            // History (derived from notes)
            let history = smsHistory
            if history.isEmpty {
                EmptyStateView(
                    icon: "bubble.left.and.bubble.right",
                    title: "No SMS History",
                    subtitle: "Sent messages will appear here"
                )
                .padding(.top, 20)
            } else {
                LazyVStack(spacing: 10) {
                    ForEach(history) { note in
                        SMSHistoryCard(note: note)
                    }
                }
                .padding(.horizontal, 16)
            }
        }
        .sheet(isPresented: $showSMSSheet) {
            SMSComposerSheet(
                toPhone: lead.contactPhone,
                isSending: smsSending
            ) { message in
                await sendSMS(message)
            }
            .presentationDetents([.medium, .large])
        }
        .sheet(isPresented: $showRunVobSheet) {
            RunVobCheckSheet(leadId: leadId, lead: lead)
                .environment(apiClient)
        }
    }

    // MARK: - VOB Tab

    @ViewBuilder
    private func vobTab(_ lead: LeadDetail) -> some View {
        VStack(spacing: 16) {
            // VOB Status Card
            VStack(spacing: 12) {
                Image(systemName: lead.vobVerified == true ? "checkmark.shield.fill" : "shield.slash")
                    .font(.system(size: 40))
                    .foregroundStyle(lead.vobVerified == true ? Color.clGreen : Color.clTextTertiary)

                Text(lead.vobVerified == true ? "VOB Verified" : "Not Verified")
                    .font(.title3)
                    .fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)

                if lead.vobVerified != true {
                    Text("Run an eligibility check in B.E.N. to verify this lead's insurance coverage.")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .multilineTextAlignment(.center)
                }

                Button {
                    Haptics.selection()
                    showRunVobSheet = true
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "bolt.shield")
                        Text("Run VOB Check").fontWeight(.semibold)
                    }
                    .font(.subheadline)
                    .padding(.horizontal, 16).padding(.vertical, 10)
                    .background(LinearGradient.clPrimaryGradient)
                    .foregroundStyle(.white)
                    .clipShape(Capsule())
                }
                .padding(.top, 6)
            }
            .frame(maxWidth: .infinity)
            .padding(20)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 12))

            // BEN Eligibility (if any checks have been run for this lead)
            if let ben = benEligibility, ben.hasEligibility {
                benEligibilityCard(ben)
            }

            // Insurance Details
            if hasInsuranceInfo(lead) {
                detailSection(title: "Insurance Information") {
                    detailRow("Company", lead.insuranceCompany ?? lead.insuranceName)
                    detailRow("Plan Type", lead.insurancePicklist)
                    detailRow("Policy #", lead.insurancePolicyNumber ?? lead.policyNumber)
                    detailRow("Group #", lead.insuranceGroupNumber ?? lead.groupId)
                    detailRow("Member ID", lead.insuranceMemberId)
                    detailRow("Subscriber", lead.subscriberName ?? lead.primarySubscriber)
                    detailRow("Subscriber DOB", lead.subscriberDob)
                    detailRow("Employer", lead.subscriberEmployer)
                    detailRow("Relationship", lead.subscriberRelationship)
                    detailRow("Assessment", lead.assessmentStatus)
                    if let link = lead.verifyTxLink, !link.isEmpty {
                        HStack {
                            Text("Verify Tx")
                                .font(.caption)
                                .foregroundStyle(Color.clTextSecondary)
                                .frame(width: 90, alignment: .leading)
                            if let url = URL(string: link) {
                                Link("Open", destination: url)
                                    .font(.subheadline)
                                    .foregroundStyle(Color.clCyan)
                            } else {
                                Text(link)
                                    .font(.subheadline)
                                    .foregroundStyle(Color.clTextPrimary)
                                    .lineLimit(1)
                            }
                            Spacer()
                        }
                    }
                }
            } else {
                VStack(spacing: 8) {
                    Image(systemName: "creditcard")
                        .font(.title2)
                        .foregroundStyle(Color.clTextTertiary)
                    Text("No insurance information on file")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
                .frame(maxWidth: .infinity)
                .padding(20)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 12))
            }

            // Financials
            if hasFinancials(lead) {
                detailSection(title: "Financials") {
                    if let deductible = lead.deductible { detailRow("Deductible", formatCurrency(deductible)) }
                    if let met = lead.deductibleMet { detailRow("Deductible Met", formatCurrency(met)) }
                    if let remaining = lead.deductibleRemaining { detailRow("Deductible Rem.", formatCurrency(remaining)) }
                    if let pct = lead.coinsurancePercent { detailRow("Coinsurance", "\(Int(pct))%") }
                    if let copay = lead.copay { detailRow("Copay", formatCurrency(copay)) }
                    if let max = lead.outOfPocketMax { detailRow("OOP Max", formatCurrency(max)) }
                    if let met = lead.oopMet { detailRow("OOP Met", formatCurrency(met)) }
                    if let remaining = lead.oopRemaining { detailRow("OOP Rem.", formatCurrency(remaining)) }
                    if let funds = lead.fundsCollected { detailRow("Funds Collected", formatCurrency(funds)) }
                    detailRow("Notes", lead.financialNotes)
                }
            }

            // Per-Facility VOB Flags
            if let flags = lead.facilityVobFlags, !flags.isEmpty {
                let verified = flags.filter { $0.value }.keys.sorted()
                if !verified.isEmpty {
                    detailSection(title: "VOB by Facility") {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(verified, id: \.self) { slug in
                                HStack(spacing: 6) {
                                    Image(systemName: "checkmark.circle.fill")
                                        .foregroundStyle(Color.clGreen)
                                    Text(facilityDisplayName(slug))
                                        .font(.subheadline)
                                        .foregroundStyle(Color.clTextPrimary)
                                    Spacer()
                                }
                            }
                        }
                    }
                }
            }

            // Per-Facility Admit Alerts
            if let alerts = lead.facilityAdmitAlerts, !alerts.isEmpty {
                let active = alerts.filter { $0.value }.keys.sorted()
                if !active.isEmpty {
                    detailSection(title: "Admit Alerts by Facility") {
                        VStack(alignment: .leading, spacing: 6) {
                            ForEach(active, id: \.self) { slug in
                                HStack(spacing: 6) {
                                    Image(systemName: "bell.badge.fill")
                                        .foregroundStyle(.orange)
                                    Text(facilityDisplayName(slug))
                                        .font(.subheadline)
                                        .foregroundStyle(Color.clTextPrimary)
                                    Spacer()
                                }
                            }
                        }
                    }
                }
            }

            // Admitted Status
            detailSection(title: "Admission") {
                HStack {
                    Text("Admitted")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextSecondary)
                    Spacer()
                    HStack(spacing: 4) {
                        Image(systemName: lead.admitted == true ? "heart.fill" : "heart")
                            .foregroundStyle(lead.admitted == true ? Color.clGreen : Color.clTextTertiary)
                        Text(lead.admitted == true ? "Yes" : "No")
                            .font(.subheadline)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                }
                if let rate = lead.rate, rate > 0 {
                    HStack {
                        Text("Daily Rate")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                        Spacer()
                        Text("$\(Int(rate))/day")
                            .font(.subheadline)
                            .fontWeight(.bold)
                            .foregroundStyle(Color.clCyan)
                    }
                }
                if let levelOfCare = lead.levelOfCare {
                    HStack {
                        Text("Level of Care")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                        Spacer()
                        Text(levelOfCare)
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                }
            }
        }
        .padding(16)
    }

    // MARK: - Campaign Tab

    @ViewBuilder
    private func campaignTab(_ lead: LeadDetail) -> some View {
        VStack(spacing: 16) {
            // Campaign Info
            detailSection(title: "Campaign Attribution") {
                detailRow("Campaign", lead.campaignName)
                detailRow("Ad Group", lead.adGroupName)
                detailRow("Source", lead.leadSource)
                detailRow("Facility", lead.facilityName)
                detailRow("Marketing #", lead.marketingPhone)
                if let conv = lead.conversionTime {
                    detailRow("Converted", conv.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                }
            }

            // UTM Parameters
            if hasUtmData(lead) {
                detailSection(title: "UTM Tracking") {
                    detailRow("Source", lead.utmSource)
                    detailRow("Medium", lead.utmMedium)
                    detailRow("Campaign", lead.utmCampaign)
                    detailRow("Term", lead.utmTerm)
                    detailRow("Content", lead.utmContent)
                    detailRow("Camp ID", lead.campid)
                    detailRow("AdG ID", lead.adgid)
                }
            }

            // Click IDs
            if hasClickIds(lead) {
                detailSection(title: "Click IDs") {
                    detailRow("GCLID", lead.gclid)
                    detailRow("GBRAID", lead.gbraid)
                    detailRow("WBRAID", lead.wbraid)
                    detailRow("FB Click ID", lead.facebookClickId)
                    detailRow("FB Lead ID", lead.facebookLeadId)
                }
            }

            // CTM / Meta URLs
            if lead.ctmCallId != nil || lead.landingUrlCtm != nil || lead.metaChatUrl != nil {
                detailSection(title: "Tracking URLs") {
                    detailRow("CTM Call ID", lead.ctmCallId)
                    if let landing = lead.landingUrlCtm, !landing.isEmpty, let url = URL(string: landing) {
                        HStack {
                            Text("Landing")
                                .font(.caption)
                                .foregroundStyle(Color.clTextSecondary)
                                .frame(width: 90, alignment: .leading)
                            Link("Open", destination: url)
                                .font(.subheadline)
                                .foregroundStyle(Color.clCyan)
                            Spacer()
                        }
                    }
                    if let chat = lead.metaChatUrl, !chat.isEmpty, let url = URL(string: chat) {
                        HStack {
                            Text("Meta Chat")
                                .font(.caption)
                                .foregroundStyle(Color.clTextSecondary)
                                .frame(width: 90, alignment: .leading)
                            Link("Open", destination: url)
                                .font(.subheadline)
                                .foregroundStyle(Color.clCyan)
                            Spacer()
                        }
                    }
                }
            }

            // Missed Call
            if lead.missedCall == true || lead.lastMissedCallDatetime != nil {
                detailSection(title: "Missed Calls") {
                    if lead.missedCall == true {
                        HStack(spacing: 6) {
                            Image(systemName: "phone.down.fill")
                                .foregroundStyle(Color.clError)
                            Text("Missed Call Flagged")
                                .font(.subheadline)
                                .foregroundStyle(Color.clTextPrimary)
                            Spacer()
                        }
                    }
                    if let last = lead.lastMissedCallDatetime {
                        detailRow("Last Missed", last.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                    }
                }
            }

            // Lead Scoring
            detailSection(title: "Lead Quality") {
                if let score = lead.leadScore {
                    HStack {
                        Text("Lead Score")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                        Spacer()
                        HStack(spacing: 4) {
                            Text(String(format: "%.0f", score))
                                .font(.title3)
                                .fontWeight(.bold)
                                .foregroundStyle(score > 70 ? Color.clGreen : score > 40 ? Color.clWarning : Color.clError)
                            Text("/ 100")
                                .font(.caption)
                                .foregroundStyle(Color.clTextTertiary)
                        }
                    }

                    // Score bar
                    GeometryReader { geo in
                        RoundedRectangle(cornerRadius: 3)
                            .fill(Color.clBorder)
                            .overlay(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(score > 70 ? Color.clGreen : score > 40 ? Color.clWarning : Color.clError)
                                    .frame(width: geo.size.width * CGFloat(score / 100))
                            }
                    }
                    .frame(height: 6)
                }

                if let completeness = lead.completenessScore {
                    HStack {
                        Text("Data Completeness")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                        Spacer()
                        Text(String(format: "%.0f%%", completeness * 100))
                            .font(.subheadline)
                            .fontWeight(.bold)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                }

                detailRow("Status Flag", lead.leadStatusFlag)
                detailRow("Disposition", lead.disposition)
                if lead.isHotlist == true {
                    HStack {
                        Text("Hotlist")
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                            .frame(width: 90, alignment: .leading)
                        Image(systemName: "flame.fill")
                            .foregroundStyle(.orange)
                        Text("Active")
                            .font(.subheadline)
                            .foregroundStyle(.orange)
                        Spacer()
                    }
                }
            }

            // Form info
            if lead.isForm == true {
                detailSection(title: "Form Submission") {
                    detailRow("Form", lead.formName)
                    detailRow("Email Opt-In", lead.emailOptIn == true ? "Yes" : "No")
                    detailRow("Type", lead.isManualEntry == true ? "Manual Entry" : "Auto-Captured")
                }
            }

            // Timestamps
            detailSection(title: "Activity Timeline") {
                if let created = lead.leadCreatedAt {
                    detailRow("Lead Created", created.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                }
                if let contacted = lead.lastContactedAt {
                    detailRow("Last Contacted", contacted.formatted(.dateTime.month(.abbreviated).day().year().hour().minute()))
                }
                if let followUp = lead.nextFollowUpAt {
                    detailRow("Next Follow-Up", followUp.formatted(.dateTime.month(.abbreviated).day().year()))
                }
                if let referredBy = lead.referredBy {
                    detailRow("Referred By", referredBy)
                }
                detailRow("Referral Source", lead.referralSource)
            }
        }
        .padding(16)
    }

    // MARK: - BEN Eligibility Card

    @ViewBuilder
    private func benEligibilityCard(_ ben: LeadBenEligibility) -> some View {
        detailSection(title: "B.E.N. Eligibility (\(ben.totalChecks) check\(ben.totalChecks == 1 ? "" : "s"))") {
            HStack(spacing: 10) {
                Image(systemName: ben.isActive == true ? "checkmark.shield.fill" : "exclamationmark.shield")
                    .font(.title3)
                    .foregroundStyle(ben.isActive == true ? Color.clGreen : Color.clWarning)
                VStack(alignment: .leading, spacing: 2) {
                    Text(ben.coverageStatus ?? (ben.isActive == true ? "Active" : "Unverified"))
                        .font(.subheadline).fontWeight(.semibold)
                        .foregroundStyle(Color.clTextPrimary)
                    if let p = ben.planName ?? ben.payerName {
                        Text(p).font(.caption).foregroundStyle(Color.clTextSecondary).lineLimit(1)
                    }
                }
                Spacer()
                if let date = ben.latestCheckDate {
                    Text(String(date.prefix(10)))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
            .padding(.vertical, 4)

            detailRow("Member ID", ben.memberId)
            detailRow("Group #", ben.groupNumber)
            if let v = ben.indDeductibleRemaining { detailRow("Deductible Rem.", formatCurrency(v)) }
            if let v = ben.indOopRemaining { detailRow("OOP Rem.", formatCurrency(v)) }
            if let v = ben.copayAmount { detailRow("Copay", formatCurrency(v)) }
            if let v = ben.coinsurancePercent { detailRow("Coinsurance", "\(Int(v))%") }
            if let v = ben.mhInpatientDaysRemaining { detailRow("MH Inpatient Days Rem.", "\(v)") }
            if let v = ben.saDetoxDaysRemaining { detailRow("SA Detox Days Rem.", "\(v)") }
            if let v = ben.residentialDaysRemaining { detailRow("Residential Days Rem.", "\(v)") }
            if let pa = ben.priorAuthRequired {
                detailRow("Prior Auth", pa ? "Required" : "Not Required")
            }
        }
    }

    // MARK: - Detail Helpers

    @ViewBuilder
    private func detailSection(title: String, @ViewBuilder content: () -> some View) -> some View {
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
    private func detailRow(_ label: String, _ value: String?) -> some View {
        if let value, !value.isEmpty {
            HStack {
                Text(label)
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
                    .frame(width: 90, alignment: .leading)
                Text(value)
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextPrimary)
                Spacer()
            }
        }
    }

    // MARK: - Field Helpers

    private func hasInsuranceInfo(_ lead: LeadDetail) -> Bool {
        lead.insuranceCompany != nil || lead.insuranceName != nil ||
        lead.insurancePolicyNumber != nil || lead.policyNumber != nil ||
        lead.insuranceGroupNumber != nil || lead.groupId != nil ||
        lead.subscriberName != nil || lead.primarySubscriber != nil ||
        lead.verifyTxLink != nil
    }

    private func hasFinancials(_ lead: LeadDetail) -> Bool {
        lead.deductible != nil || lead.deductibleMet != nil || lead.deductibleRemaining != nil ||
        lead.coinsurancePercent != nil || lead.copay != nil || lead.outOfPocketMax != nil ||
        lead.oopMet != nil || lead.oopRemaining != nil || lead.fundsCollected != nil ||
        (lead.financialNotes?.isEmpty == false)
    }

    private func hasUtmData(_ lead: LeadDetail) -> Bool {
        lead.utmSource != nil || lead.utmMedium != nil || lead.utmCampaign != nil ||
        lead.utmTerm != nil || lead.utmContent != nil || lead.campid != nil || lead.adgid != nil
    }

    private func hasClickIds(_ lead: LeadDetail) -> Bool {
        lead.gclid != nil || lead.gbraid != nil || lead.wbraid != nil ||
        lead.facebookClickId != nil || lead.facebookLeadId != nil
    }

    private func formatCurrency(_ value: Double) -> String {
        let formatter = NumberFormatter()
        formatter.numberStyle = .currency
        formatter.currencyCode = "USD"
        formatter.maximumFractionDigits = value.truncatingRemainder(dividingBy: 1) == 0 ? 0 : 2
        return formatter.string(from: NSNumber(value: value)) ?? "$\(value)"
    }

    private func facilityDisplayName(_ slug: String) -> String {
        slug
            .split(separator: "_")
            .map { $0.prefix(1).uppercased() + $0.dropFirst() }
            .joined(separator: " ")
    }

    // MARK: - Related Tab

    @ViewBuilder
    private var relatedTab: some View {
        VStack(spacing: 12) {
            if let relatedError, relatedLeads.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Related Leads",
                    subtitle: relatedError,
                    actionTitle: "Retry"
                ) {
                    Task { await loadRelated() }
                }
            } else if relatedLeads.isEmpty {
                EmptyStateView(icon: "person.2.slash", title: "No Related Leads", subtitle: "No leads found with matching phone, email, or name")
            } else {
                ForEach(relatedLeads) { related in
                    NavigationLink {
                        CRMLeadDetailView(leadId: related.id)
                    } label: {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Text(related.contactName ?? "Lead #\(related.id)")
                                    .font(.subheadline)
                                    .fontWeight(.medium)
                                    .foregroundStyle(Color.clTextPrimary)
                                Spacer()
                                if let status = related.status {
                                    Text(status.capitalized)
                                        .font(.caption2)
                                        .fontWeight(.semibold)
                                        .foregroundStyle(statusColor(status))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(statusColor(status).opacity(0.15))
                                        .clipShape(Capsule())
                                }
                            }
                            HStack(spacing: 8) {
                                if let phone = related.contactPhone {
                                    Text(phone).font(.caption).foregroundStyle(Color.clTextSecondary)
                                }
                                if let campaign = related.campaignName {
                                    Text(campaign).font(.caption).foregroundStyle(Color.clTextTertiary)
                                }
                            }
                            HStack(spacing: 4) {
                                ForEach(related.matchFields, id: \.self) { field in
                                    Text(field.capitalized)
                                        .font(.caption2)
                                        .foregroundStyle(Color.clCyan)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(Color.clCyan.opacity(0.15))
                                        .clipShape(Capsule())
                                }
                            }
                        }
                        .padding(12)
                        .background(Color.clSurface)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                    }
                }
            }
        }
        .padding(16)
        .task { await loadRelated() }
    }

    // MARK: - Data Loading

    private func loadLead() async {
        DebugLog.write("loadLead START leadId=\(leadId)", tag: "CRM_DETAIL")
        isLoading = true

        // Fetch lead detail + calls in parallel — calls only depend on leadId,
        // not on the lead detail payload, so there's no reason to serialize.
        // This trims ~one round-trip off first paint on the detail screen.
        async let leadResult: LeadDetail = apiClient.request(.crmLeadDetail(leadId: leadId))
        async let callsResult: () = loadCalls()

        do {
            lead = try await leadResult
            await callsResult
            DebugLog.write("decoded LeadDetail + calls OK", tag: "CRM_DETAIL")
        } catch let apiError as APIError where apiError.isCancellation {
            // Tab switch / view disappear — don't render an error.
            await callsResult
        } catch {
            let msg = humanReadableError(error)
            DebugLog.write("loadLead FAILED: \(error)", tag: "CRM_DETAIL")
            self.error = msg
            await callsResult
        }
        isLoading = false
        DebugLog.write("loadLead END", tag: "CRM_DETAIL")
    }

    /// Eager-load every panel the user is likely to visit. Independent calls
    /// fan out — total wall-clock is bounded by the slowest single request,
    /// not the sum of all of them.
    private func loadAll() async {
        async let lead: () = loadLead()
        async let notes: () = loadNotes()
        async let tasks: () = loadTasks()
        async let team: () = teamMembers.isEmpty ? loadTeam() : ()
        _ = await (lead, notes, tasks, team)
    }

    /// Translate APIError codes into copy a user can act on.
    private func humanReadableError(_ error: Error) -> String {
        guard let api = error as? APIError else {
            return error.localizedDescription
        }
        switch api {
        case .unauthorized, .emailNotVerified:
            return "Your session expired. Please sign in again."
        case .forbidden:
            return "You don't have access to this lead."
        case .notFound:
            return "This lead no longer exists."
        case .networkError, .timeout:
            return "Check your connection and try again."
        case .serverError:
            return "Server hiccup — try again in a moment."
        case .cancelled:
            return ""
        default:
            return api.errorDescription ?? error.localizedDescription
        }
    }

    private func loadCalls() async {
        do {
            calls = try await apiClient.request(.crmLeadCalls(leadId: leadId))
            callsError = nil
        } catch {
            DebugLog.write("loadCalls FAILED: \(error)", tag: "CRM_DETAIL")
            callsError = error.localizedDescription
        }
    }

    private func loadNotes(append: Bool = false) async {
        let targetPage = append ? notesPage + 1 : 1
        if append { notesLoadingMore = true }
        defer { if append { notesLoadingMore = false } }
        do {
            let response: NotesListResponse = try await apiClient.request(
                .crmLeadNotes(leadId: leadId, noteType: nil, pinnedOnly: nil, page: targetPage, pageSize: Self.notesPageSize)
            )
            if append {
                notes.append(contentsOf: response.notes)
            } else {
                notes = response.notes
            }
            notesPage = targetPage
            notesHasMore = response.hasMore ?? (response.notes.count >= Self.notesPageSize)
            notesError = nil
        } catch {
            DebugLog.write("loadNotes FAILED: \(error)", tag: "CRM_DETAIL")
            notesError = error.localizedDescription
        }
    }

    private func loadTasks(append: Bool = false) async {
        let targetPage = append ? tasksPage + 1 : 1
        if append { tasksLoadingMore = true }
        defer { if append { tasksLoadingMore = false } }
        do {
            let response: TasksListResponse = try await apiClient.request(
                .crmLeadTasks(
                    leadId: leadId,
                    status: taskStatusFilter.apiStatus,
                    includeDone: taskStatusFilter.includeDone,
                    page: targetPage,
                    pageSize: Self.tasksPageSize
                )
            )
            if append {
                tasks.append(contentsOf: response.tasks)
            } else {
                tasks = response.tasks
            }
            tasksPage = targetPage
            tasksHasMore = response.hasMore ?? (response.tasks.count >= Self.tasksPageSize)
            tasksError = nil
        } catch {
            DebugLog.write("loadTasks FAILED: \(error)", tag: "CRM_DETAIL")
            tasksError = error.localizedDescription
        }
    }

    private func loadRelated() async {
        do {
            let response: RelatedLeadsResponse = try await apiClient.request(.crmRelatedLeads(leadId: leadId))
            relatedLeads = response.relatedLeads
            relatedError = nil
        } catch {
            DebugLog.write("loadRelated FAILED: \(error)", tag: "CRM_DETAIL")
            relatedError = error.localizedDescription
        }
    }

    private func loadBenEligibility() async {
        benEligibilityRequested = true
        do {
            benEligibility = try await apiClient.request(.crmLeadBenEligibility(leadId: leadId))
        } catch {
            DebugLog.write("loadBenEligibility FAILED: \(error)", tag: "CRM_DETAIL")
        }
    }

    private func createNote(content: String, noteType: String, isPinned: Bool, parentNoteId: String?) async {
        do {
            let _: NoteResponse = try await apiClient.request(
                .crmCreateNote(
                    leadId: leadId,
                    content: content,
                    noteType: noteType,
                    isPinned: isPinned,
                    parentNoteId: parentNoteId
                )
            )
            Haptics.success()
            mutationError = nil
            await loadNotes()
        } catch {
            DebugLog.write("createNote FAILED: \(error)", tag: "CRM_DETAIL")
            Haptics.error()
            mutationError = "Couldn't save note: \(error.localizedDescription)"
        }
    }

    private func updateNote(noteId: String, content: String?, isPinned: Bool?) async {
        do {
            try await apiClient.requestVoid(
                .crmUpdateNote(leadId: leadId, noteId: noteId, content: content, isPinned: isPinned)
            )
            Haptics.success()
            mutationError = nil
            await loadNotes()
        } catch {
            DebugLog.write("updateNote FAILED: \(error)", tag: "CRM_DETAIL")
            Haptics.error()
            mutationError = "Couldn't update note: \(error.localizedDescription)"
        }
    }

    private func togglePin(_ note: NoteResponse) async {
        let newPinned = !(note.isPinned ?? false)
        await updateNote(noteId: note.id, content: nil, isPinned: newPinned)
    }

    private func deleteNote(_ note: NoteResponse) async {
        do {
            try await apiClient.requestVoid(
                .crmDeleteNote(leadId: leadId, noteId: note.id)
            )
            Haptics.success()
            mutationError = nil
            await loadNotes()
        } catch {
            DebugLog.write("deleteNote FAILED: \(error)", tag: "CRM_DETAIL")
            Haptics.error()
            mutationError = "Couldn't delete note: \(error.localizedDescription)"
        }
    }

    private func createTask(_ body: TaskCreateRequest) async {
        do {
            let _: TaskResponse = try await apiClient.request(
                .crmCreateTask(leadId: leadId, body: body)
            )
            Haptics.success()
            mutationError = nil
            await loadTasks()
        } catch {
            DebugLog.write("createTask FAILED: \(error)", tag: "CRM_DETAIL")
            Haptics.error()
            mutationError = "Couldn't create task: \(error.localizedDescription)"
        }
    }

    private func deleteTask(_ task: TaskResponse) async {
        do {
            try await apiClient.requestVoid(
                .crmDeleteTask(leadId: leadId, taskId: task.id)
            )
            Haptics.success()
            mutationError = nil
            await loadTasks()
        } catch {
            DebugLog.write("deleteTask FAILED: \(error)", tag: "CRM_DETAIL")
            Haptics.error()
            mutationError = "Couldn't delete task: \(error.localizedDescription)"
        }
    }

    private func loadTeam() async {
        do {
            teamMembers = try await apiClient.request(.crmTeam)
        } catch {
            DebugLog.write("loadTeam FAILED (non-fatal): \(error)", tag: "CRM_DETAIL")
        }
    }

    private func toggleTask(_ task: TaskResponse) async {
        let newStatus = task.status == "done" ? "active" : "done"
        do {
            let _: TaskResponse = try await apiClient.request(
                .crmUpdateTask(leadId: leadId, taskId: task.id, body: TaskUpdateRequest(status: newStatus))
            )
            Haptics.success()
            mutationError = nil
            await loadTasks()
        } catch {
            DebugLog.write("toggleTask FAILED: \(error)", tag: "CRM_DETAIL")
            mutationError = "Couldn't update task: \(error.localizedDescription)"
        }
    }

    private func sendSMS(_ message: String) async {
        guard !message.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        smsSending = true
        defer { smsSending = false }
        do {
            let response: SMSSendResponse = try await apiClient.request(
                .crmSendSMS(leadId: leadId, message: message, toPhone: nil)
            )
            if response.success {
                Haptics.success()
                smsFeedback = "Sent"
                // SMS is logged server-side as a note — refresh so the history updates
                await loadNotes()
            } else {
                Haptics.error()
                smsFeedback = response.error ?? "Send failed"
            }
        } catch {
            DebugLog.write("sendSMS FAILED: \(error)", tag: "CRM_DETAIL")
            smsFeedback = "Send failed: \(error.localizedDescription)"
        }
    }

    private func statusColor(_ status: String) -> Color {
        switch status.lowercased() {
        case "new": return .blue
        case "contacted": return .cyan
        case "vob": return .purple
        case "qualified": return .orange
        case "admitted": return .green
        case "lost": return .red
        default: return .gray
        }
    }
}

// MARK: - Sub-types

enum LeadDetailTab: String, CaseIterable {
    case details = "Details"
    case calls = "Calls"
    case notes = "Notes"
    case tasks = "Tasks"
    case sms = "SMS"
    case vob = "VOB"
    case campaign = "Campaign"
    case related = "Related"
}

enum NoteScopeFilter: String, CaseIterable, Identifiable {
    case all
    case chatter
    case activity

    var id: String { rawValue }

    var label: String {
        switch self {
        case .all: return "All"
        case .chatter: return "Chatter"
        case .activity: return "Activity"
        }
    }

    /// Returns true if the given note type should be shown under this scope.
    func matches(_ noteType: String?) -> Bool {
        let t = (noteType ?? "comment").lowercased()
        switch self {
        case .all: return true
        case .activity: return t == "system"
        case .chatter: return t != "system"
        }
    }
}

enum TaskStatusFilter: String, CaseIterable, Identifiable {
    case open
    case done
    case all

    var id: String { rawValue }

    var label: String {
        switch self {
        case .open: return "Open"
        case .done: return "Done"
        case .all: return "All"
        }
    }

    /// Server-side `status` param.
    var apiStatus: String? {
        switch self {
        case .done: return "done"
        case .open, .all: return nil
        }
    }

    /// Server-side `include_done` param.
    var includeDone: Bool {
        switch self {
        case .open: return false
        case .done, .all: return true
        }
    }
}

// MARK: - Call Card

struct CallCard: View {
    let call: CallDetail

    @State private var showTranscript = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Image(systemName: outcomeIcon)
                    .foregroundStyle(outcomeColor)

                Text(call.callOutcome?.capitalized ?? "Unknown")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)

                Spacer()

                Text(formattedDuration)
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clCyan)
            }

            HStack(spacing: 12) {
                if let phone = call.callerPhone {
                    Label(phone, systemImage: "phone")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
                if let city = call.city, let state = call.state {
                    Label("\(city), \(state)", systemImage: "mappin")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }

            if let date = call.callDatetime {
                Text(date.formatted(.dateTime.month(.abbreviated).day().hour().minute()))
                    .font(.caption2)
                    .foregroundStyle(Color.clTextTertiary)
            }

            if let keyword = call.keyword {
                HStack(spacing: 4) {
                    Image(systemName: "magnifyingglass")
                        .font(.caption2)
                    Text(keyword)
                        .font(.caption2)
                }
                .foregroundStyle(Color.clPrimary)
            }

            if let transcript = call.transcript, !transcript.isEmpty {
                let charCount = transcript.count
                Button {
                    withAnimation { showTranscript.toggle() }
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: showTranscript ? "chevron.up" : "chevron.down")
                        Text(showTranscript ? "Hide Transcript" : "Show Transcript")
                        Text("· \(charCount) chars")
                            .foregroundStyle(Color.clTextTertiary)
                    }
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
                }

                if showTranscript {
                    ScrollView {
                        Text(transcript)
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(8)
                    }
                    .frame(maxHeight: 260)
                    .background(Color.clBackground)
                    .clipShape(RoundedRectangle(cornerRadius: 6))
                }
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private var formattedDuration: String {
        guard let seconds = call.callDurationSeconds else { return "--" }
        return String(format: "%d:%02d", seconds / 60, seconds % 60)
    }

    private var outcomeIcon: String {
        switch call.callOutcome?.lowercased() {
        case "answered": return "phone.fill"
        case "voicemail": return "recordingtape"
        case "no_answer": return "phone.down"
        default: return "phone"
        }
    }

    private var outcomeColor: Color {
        switch call.callOutcome?.lowercased() {
        case "answered": return Color.clGreen
        case "voicemail": return Color.clWarning
        case "no_answer": return Color.clError
        default: return Color.clTextSecondary
        }
    }
}

// MARK: - Note Card

struct NoteCard: View {
    let note: NoteResponse
    var depth: Int = 0
    var canReply: Bool = true
    var onEdit: (() -> Void)? = nil
    var onTogglePin: (() -> Void)? = nil
    var onReply: (() -> Void)? = nil
    var onDelete: (() -> Void)? = nil

    private var cardBackground: Color {
        note.isPinned == true ? Color.clWarning.opacity(0.12) : Color.clSurface
    }

    private var borderColor: Color {
        note.isPinned == true ? Color.clWarning.opacity(0.5) : Color.clear
    }

    var body: some View {
        HStack(alignment: .top, spacing: 0) {
            // Left-rail indent for threaded replies
            if depth > 0 {
                Rectangle()
                    .fill(Color.clBorder)
                    .frame(width: 2)
                    .padding(.leading, CGFloat(depth) * 20 - 14)
                    .padding(.trailing, 8)
            }

            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 6) {
                    if note.isPinned == true {
                        Image(systemName: "pin.fill")
                            .font(.caption2)
                            .foregroundStyle(Color.clWarning)
                    }
                    Text(note.userName ?? note.userEmail ?? "User")
                        .font(.caption)
                        .fontWeight(.medium)
                        .foregroundStyle(Color.clCyan)
                    Spacer()
                    if let date = note.createdAt {
                        Text(date.formatted(.dateTime.month(.abbreviated).day().hour().minute()))
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                    }
                    Menu {
                        if canReply, let onReply {
                            Button {
                                onReply()
                            } label: {
                                Label("Reply", systemImage: "arrowshape.turn.up.left")
                            }
                        }
                        if let onTogglePin {
                            Button {
                                onTogglePin()
                            } label: {
                                Label(
                                    note.isPinned == true ? "Unpin" : "Pin",
                                    systemImage: note.isPinned == true ? "pin.slash" : "pin"
                                )
                            }
                        }
                        if let onEdit {
                            Button {
                                onEdit()
                            } label: {
                                Label("Edit", systemImage: "pencil")
                            }
                        }
                        if let onDelete {
                            Divider()
                            Button(role: .destructive) {
                                onDelete()
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }
                    } label: {
                        Image(systemName: "ellipsis")
                            .foregroundStyle(Color.clTextTertiary)
                            .padding(.leading, 4)
                            .contentShape(Rectangle())
                    }
                }

                Text(note.content)
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextPrimary)
                    .frame(maxWidth: .infinity, alignment: .leading)

                if let noteType = note.noteType, noteType != "comment" {
                    Text(noteType.replacingOccurrences(of: "_", with: " ").capitalized)
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.clBorder)
                        .clipShape(Capsule())
                }
            }
            .padding(12)
            .background(cardBackground)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .overlay(
                RoundedRectangle(cornerRadius: 10)
                    .strokeBorder(borderColor, lineWidth: 1)
            )
        }
    }
}

// MARK: - SMS History Card

struct SMSHistoryCard: View {
    let note: NoteResponse

    private var messageBody: String {
        let prefix = "📱 SMS sent:"
        if note.content.hasPrefix(prefix) {
            return note.content
                .dropFirst(prefix.count)
                .trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return note.content
    }

    private var destination: String? {
        if let toPhone = note.metadataJson?["to_phone"], case .string(let s) = toPhone {
            return s
        }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Image(systemName: "arrow.up.right.circle.fill")
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
                Text("Outbound SMS")
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clCyan)
                Spacer()
                if let date = note.createdAt {
                    Text(date.formatted(.dateTime.month(.abbreviated).day().hour().minute()))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }

            Text(messageBody)
                .font(.subheadline)
                .foregroundStyle(Color.clTextPrimary)

            HStack(spacing: 8) {
                if let destination {
                    Label(destination, systemImage: "phone.fill")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextSecondary)
                }
                if let sender = note.userName ?? note.userEmail {
                    Text("by \(sender)")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                Spacer()
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }
}

// MARK: - Task Card

struct TaskCard: View {
    let task: TaskResponse
    let onToggle: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            Button(action: onToggle) {
                Image(systemName: task.status == "done" ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(task.status == "done" ? Color.clGreen : Color.clTextTertiary)
            }

            VStack(alignment: .leading, spacing: 4) {
                Text(task.taskText)
                    .font(.subheadline)
                    .foregroundStyle(task.status == "done" ? Color.clTextTertiary : Color.clTextPrimary)
                    .strikethrough(task.status == "done")

                HStack(spacing: 8) {
                    if let priority = task.priority {
                        Text(priority.capitalized)
                            .font(.caption2)
                            .foregroundStyle(priorityColor(priority))
                    }
                    if let dueDate = task.dueDate {
                        Text(dueDate)
                            .font(.caption2)
                            .foregroundStyle(task.isOverdue == true ? Color.clError : Color.clTextTertiary)
                    }
                    if let assignee = task.assigneeName {
                        Text(assignee)
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
            }

            Spacer()

            if task.isOverdue == true {
                Image(systemName: "exclamationmark.circle.fill")
                    .foregroundStyle(Color.clError)
                    .font(.caption)
            }
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private func priorityColor(_ priority: String) -> Color {
        switch priority {
        case "high": return Color.clError
        case "medium": return Color.clWarning
        default: return Color.clTextSecondary
        }
    }
}

// MARK: - Lead Edit Sheet

struct LeadEditSheet: View {
    let lead: LeadDetail
    let apiClient: APIClient
    let onSave: (LeadDetail) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var status: String
    @State private var vobVerified: Bool
    @State private var admitted: Bool
    @State private var notes: String
    @State private var rate: String
    @State private var isSaving = false

    init(lead: LeadDetail, apiClient: APIClient, onSave: @escaping (LeadDetail) -> Void) {
        self.lead = lead
        self.apiClient = apiClient
        self.onSave = onSave
        _status = State(initialValue: lead.status ?? "new")
        _vobVerified = State(initialValue: lead.vobVerified ?? false)
        _admitted = State(initialValue: lead.admitted ?? false)
        _notes = State(initialValue: lead.notes ?? "")
        _rate = State(initialValue: lead.rate.map { String(Int($0)) } ?? "")
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    Section("Status") {
                        Picker("Status", selection: $status) {
                            ForEach(leadStatuses, id: \.self) { s in
                                Text(s.capitalized).tag(s)
                            }
                        }
                        .listRowBackground(Color.clSurface)
                    }

                    Section("Verification") {
                        Toggle("VOB Verified", isOn: $vobVerified)
                            .listRowBackground(Color.clSurface)
                        Toggle("Admitted", isOn: $admitted)
                            .listRowBackground(Color.clSurface)
                    }

                    Section("Rate ($/day)") {
                        TextField("Daily rate", text: $rate)
                            .keyboardType(.numberPad)
                            .foregroundStyle(Color.clTextPrimary)
                            .listRowBackground(Color.clSurface)
                    }

                    Section("Notes") {
                        TextEditor(text: $notes)
                            .frame(minHeight: 80)
                            .foregroundStyle(Color.clTextPrimary)
                            .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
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
                    Button("Save") {
                        Task { await save() }
                    }
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
                    .disabled(isSaving)
                }
            }
        }
    }

    private func save() async {
        isSaving = true
        let body = LeadUpdateRequest(
            status: status,
            vobVerified: vobVerified,
            admitted: admitted,
            notes: notes.isEmpty ? nil : notes,
            rate: Double(rate)
        )
        do {
            let updated: LeadDetail = try await apiClient.request(.crmUpdateLead(leadId: lead.id, body: body))
            Haptics.success()
            onSave(updated)
            dismiss()
        } catch {
            isSaving = false
        }
    }
}

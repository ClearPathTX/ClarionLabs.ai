import SwiftUI

// MARK: - Note Composer

/// Sheet-based composer for creating or editing a CRM note.
///
/// Used for:
///  - New top-level notes (`mode == .create`, `parent == nil`)
///  - Replies to an existing note (`mode == .create`, `parent != nil`)
///  - Editing an existing note (`mode == .edit(note)`)
struct NoteComposerSheet: View {
    enum Mode {
        case create(parent: NoteResponse?)
        case edit(NoteResponse)
    }

    let mode: Mode
    let onSubmit: (_ content: String, _ noteType: String, _ isPinned: Bool) async -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var content: String
    @State private var noteType: String
    @State private var isPinned: Bool
    @State private var isSaving = false
    @FocusState private var contentFocused: Bool

    init(mode: Mode, onSubmit: @escaping (_ content: String, _ noteType: String, _ isPinned: Bool) async -> Void) {
        self.mode = mode
        self.onSubmit = onSubmit
        switch mode {
        case .create:
            _content = State(initialValue: "")
            _noteType = State(initialValue: "comment")
            _isPinned = State(initialValue: false)
        case .edit(let note):
            _content = State(initialValue: note.content)
            _noteType = State(initialValue: note.noteType ?? "comment")
            _isPinned = State(initialValue: note.isPinned ?? false)
        }
    }

    private var title: String {
        switch mode {
        case .create(let parent):
            return parent == nil ? "New Note" : "Reply"
        case .edit:
            return "Edit Note"
        }
    }

    private var submitLabel: String {
        switch mode {
        case .create: return "Post"
        case .edit: return "Save"
        }
    }

    /// Note types exposed at compose time — matches the web app's picker
    /// (comment / call_note / follow_up). Replies force `comment`.
    private var availableTypes: [(value: String, label: String)] {
        switch mode {
        case .create(let parent) where parent != nil:
            return [("comment", "Reply")]
        case .create, .edit:
            return [
                ("comment", "Comment"),
                ("call_note", "Call Note"),
                ("follow_up", "Follow-up"),
            ]
        }
    }

    private var canSubmit: Bool {
        !content.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !isSaving
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                Form {
                    if case .create(let parent) = mode, let parent {
                        Section {
                            VStack(alignment: .leading, spacing: 4) {
                                Text("Replying to \(parent.userName ?? parent.userEmail ?? "note")")
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextSecondary)
                                Text(parent.content)
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextTertiary)
                                    .lineLimit(3)
                            }
                            .listRowBackground(Color.clSurface)
                        }
                    }

                    if availableTypes.count > 1 {
                        Section("Type") {
                            Picker("Type", selection: $noteType) {
                                ForEach(availableTypes, id: \.value) { type in
                                    Text(type.label).tag(type.value)
                                }
                            }
                            .pickerStyle(.segmented)
                            .listRowBackground(Color.clSurface)
                        }
                    }

                    Section("Note") {
                        TextEditor(text: $content)
                            .frame(minHeight: 140)
                            .foregroundStyle(Color.clTextPrimary)
                            .scrollContentBackground(.hidden)
                            .listRowBackground(Color.clSurface)
                            .focused($contentFocused)
                    }

                    if case .create(let parent) = mode, parent == nil {
                        Section {
                            Toggle(isOn: $isPinned) {
                                Label("Pin to top", systemImage: "pin.fill")
                            }
                            .tint(Color.clCyan)
                            .listRowBackground(Color.clSurface)
                        }
                    } else if case .edit = mode {
                        Section {
                            Toggle(isOn: $isPinned) {
                                Label("Pinned", systemImage: "pin.fill")
                            }
                            .tint(Color.clCyan)
                            .listRowBackground(Color.clSurface)
                        }
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button(submitLabel) {
                        Task { await submit() }
                    }
                    .fontWeight(.semibold)
                    .foregroundStyle(canSubmit ? Color.clCyan : Color.clTextTertiary)
                    .disabled(!canSubmit)
                }
            }
            .onAppear { contentFocused = true }
        }
    }

    private func submit() async {
        isSaving = true
        defer { isSaving = false }
        let trimmed = content.trimmingCharacters(in: .whitespacesAndNewlines)
        await onSubmit(trimmed, noteType, isPinned)
        dismiss()
    }
}

// MARK: - Task Composer

/// Sheet-based composer for creating a CRM task.
struct TaskComposerSheet: View {
    let teamMembers: [TeamMember]
    let onSubmit: (TaskCreateRequest) async -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var taskText = ""
    @State private var description = ""
    @State private var hasDueDate = false
    @State private var dueDate = Date().addingTimeInterval(86_400)
    @State private var priority = "none"
    @State private var assigneeId: Int? = nil
    @State private var isSaving = false
    @FocusState private var titleFocused: Bool

    private var canSubmit: Bool {
        !taskText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !isSaving
    }

    /// Web app uses "low", "medium", "high", plus empty string for no priority.
    private let priorityOptions: [(value: String, label: String, color: Color)] = [
        ("none", "None", .clTextSecondary),
        ("low", "Low", .clTextSecondary),
        ("medium", "Medium", .clWarning),
        ("high", "High", .clError),
    ]

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                Form {
                    Section("Task") {
                        TextField("What needs to happen?", text: $taskText)
                            .foregroundStyle(Color.clTextPrimary)
                            .listRowBackground(Color.clSurface)
                            .focused($titleFocused)
                    }

                    Section("Details (optional)") {
                        TextEditor(text: $description)
                            .frame(minHeight: 80)
                            .foregroundStyle(Color.clTextPrimary)
                            .scrollContentBackground(.hidden)
                            .listRowBackground(Color.clSurface)
                    }

                    Section("Due Date") {
                        Toggle("Has due date", isOn: $hasDueDate)
                            .tint(Color.clCyan)
                            .listRowBackground(Color.clSurface)
                        if hasDueDate {
                            DatePicker("Due", selection: $dueDate, displayedComponents: [.date])
                                .foregroundStyle(Color.clTextPrimary)
                                .listRowBackground(Color.clSurface)
                        }
                    }

                    Section("Priority") {
                        Picker("Priority", selection: $priority) {
                            ForEach(priorityOptions, id: \.value) { option in
                                Text(option.label).tag(option.value)
                            }
                        }
                        .pickerStyle(.segmented)
                        .listRowBackground(Color.clSurface)
                    }

                    if !teamMembers.isEmpty {
                        Section("Assignee") {
                            Picker("Assignee", selection: $assigneeId) {
                                Text("Unassigned").tag(Int?.none)
                                ForEach(teamMembers) { member in
                                    Text(member.displayName).tag(Int?.some(member.userId))
                                }
                            }
                            .listRowBackground(Color.clSurface)
                        }
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("New Task")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Create") {
                        Task { await submit() }
                    }
                    .fontWeight(.semibold)
                    .foregroundStyle(canSubmit ? Color.clCyan : Color.clTextTertiary)
                    .disabled(!canSubmit)
                }
            }
            .onAppear { titleFocused = true }
        }
    }

    private func submit() async {
        isSaving = true
        defer { isSaving = false }

        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.locale = Locale(identifier: "en_US_POSIX")

        let body = TaskCreateRequest(
            taskText: taskText.trimmingCharacters(in: .whitespacesAndNewlines),
            description: description.isEmpty ? nil : description,
            dueDate: hasDueDate ? formatter.string(from: dueDate) : nil,
            priority: priority == "none" ? nil : priority,
            assigneeId: assigneeId,
            bucket: nil
        )
        await onSubmit(body)
        dismiss()
    }
}

// MARK: - SMS Composer

/// Sheet-based SMS composer with multi-line text and character counter.
///
/// Backend enforces the true limit (1600 chars, same as web). We display
/// the segment count (160-char chunks) so the user knows carrier billing.
struct SMSComposerSheet: View {
    let toPhone: String?
    let isSending: Bool
    let onSend: (String) async -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var message = ""
    @FocusState private var bodyFocused: Bool

    private static let maxLength = 1600
    private static let segmentLength = 160

    private var trimmed: String {
        message.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var canSend: Bool {
        !trimmed.isEmpty && !isSending && toPhone != nil && message.count <= Self.maxLength
    }

    private var segmentCount: Int {
        max(1, Int(ceil(Double(message.count) / Double(Self.segmentLength))))
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                VStack(alignment: .leading, spacing: 12) {
                    // Destination
                    HStack(spacing: 8) {
                        Image(systemName: "phone.fill")
                            .foregroundStyle(Color.clCyan)
                            .font(.caption)
                        Text("To: ")
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                        Text(toPhone ?? "(no number on file)")
                            .font(.caption)
                            .fontWeight(.medium)
                            .foregroundStyle(toPhone == nil ? Color.clError : Color.clTextPrimary)
                        Spacer()
                    }
                    .padding(.horizontal, 16)
                    .padding(.top, 12)

                    // Message body
                    TextEditor(text: $message)
                        .frame(minHeight: 180)
                        .foregroundStyle(Color.clTextPrimary)
                        .scrollContentBackground(.hidden)
                        .padding(8)
                        .background(Color.clSurface)
                        .clipShape(RoundedRectangle(cornerRadius: 10))
                        .padding(.horizontal, 16)
                        .focused($bodyFocused)

                    // Character counter + segment indicator
                    HStack {
                        Text("\(segmentCount) segment\(segmentCount == 1 ? "" : "s")")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                        Spacer()
                        Text("\(message.count)/\(Self.maxLength)")
                            .font(.caption2)
                            .foregroundStyle(message.count > Self.maxLength ? Color.clError : Color.clTextTertiary)
                    }
                    .padding(.horizontal, 20)

                    Spacer()
                }
            }
            .navigationTitle("New SMS")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    if isSending {
                        ProgressView().tint(Color.clCyan)
                    } else {
                        Button("Send") {
                            Task {
                                await onSend(trimmed)
                                dismiss()
                            }
                        }
                        .fontWeight(.semibold)
                        .foregroundStyle(canSend ? Color.clCyan : Color.clTextTertiary)
                        .disabled(!canSend)
                    }
                }
            }
            .onAppear { bodyFocused = true }
        }
    }
}

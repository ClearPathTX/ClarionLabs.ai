import SwiftUI

@MainActor @Observable
final class AnalystChatViewModel {
    var messages: [ChatMessage] = []
    var inputText = ""
    var isStreaming = false
    var activeToolCalls: [String] = []
    var error: String?
    var showSuggestions = true

    private let sseClient: SSEClient
    private var conversationId: Int?
    private var streamTask: Task<Void, Never>?
    private var lastUserMessage: String?

    static let suggestedQueries = [
        "How are all facilities doing this month?",
        "Which keywords are wasting money with no calls?",
        "Compare Meta vs Google for Forward Recovery",
        "What's our CPL on Instagram this month?",
        "What's the admission rate for last month?",
        "Which campaigns have the worst performance?"
    ]

    static let followUpSuggestions = [
        "Tell me more about the top campaign",
        "Break that down by week",
        "What should we do differently?"
    ]

    init(sseClient: SSEClient) {
        self.sseClient = sseClient
        messages.append(ChatMessage(
            role: .assistant,
            content: "Hello! I'm **Clarion**, your AI marketing analyst powered by Claude. I can analyze your campaign data across **Google Ads** and **Meta (Facebook/Instagram) Ads**.\n\n**What I can do:**\n- Campaign performance analysis & comparisons\n- Keyword waste detection & optimization\n- Cross-platform CPL, CPA & ROAS analysis\n- Call outcome patterns & admission rates\n- Creative performance & demographic insights\n\n**Tip:** Mention the platform or campaign name in your query for targeted analysis.",
            toolCalls: [],
            dataSummary: nil
        ))
    }

    func sendMessage(_ text: String? = nil) {
        let msg = (text ?? inputText).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !msg.isEmpty, !isStreaming else { return }

        lastUserMessage = msg
        inputText = ""
        showSuggestions = false
        messages.append(ChatMessage(role: .user, content: msg, toolCalls: [], dataSummary: nil))

        let assistantIdx = messages.count
        messages.append(ChatMessage(role: .assistant, content: "", toolCalls: [], dataSummary: nil))

        isStreaming = true
        activeToolCalls = []
        error = nil

        let history = messages.dropLast().map { m -> [String: String] in
            ["role": m.role == .user ? "user" : "assistant", "content": m.content]
        }

        streamTask = Task {
            do {
                let route = APIRouter.analystChatStream(
                    message: msg,
                    conversationHistory: Array(history),
                    conversationId: conversationId
                )

                for try await event in sseClient.stream(route: route) {
                    guard !Task.isCancelled else { break }

                    switch event {
                    case .toolCall(let tool, let status, _):
                        if status == "executing" || status == "start" {
                            activeToolCalls.append(tool)
                            messages[assistantIdx].toolCalls.append(ToolCallInfo(name: tool, status: .executing))
                        } else if status == "complete" || status == "done" {
                            activeToolCalls.removeAll { $0 == tool }
                            if let idx = messages[assistantIdx].toolCalls.lastIndex(where: { $0.name == tool }) {
                                messages[assistantIdx].toolCalls[idx].status = .completed
                            }
                            Haptics.light()
                        }

                    case .dataSummary(let raw):
                        if let summary = DataSummaryInfo(raw: raw) {
                            messages[assistantIdx].dataSummary = summary
                        }

                    case .content(let text):
                        messages[assistantIdx].content += text

                    case .done:
                        break

                    case .error(let msg):
                        self.error = msg
                    }
                }
            } catch let apiError as APIError {
                DebugLog.write("stream FAILED (APIError): \(apiError)", tag: "ANALYST")
                self.error = apiError.errorDescription ?? "Connection failed"
            } catch {
                DebugLog.write("stream FAILED: \(error)", tag: "ANALYST")
                self.error = "Connection lost. Tap Retry to try again."
            }

            isStreaming = false
            activeToolCalls = []
        }
    }

    func cancelStream() {
        streamTask?.cancel()
        isStreaming = false
        activeToolCalls = []
    }

    /// Re-run the last user message, dropping any empty assistant placeholder from the prior failed attempt.
    func retryLast() {
        guard let previousMessage = lastUserMessage, !isStreaming else { return }
        error = nil
        // Drop any trailing empty assistant placeholder from the failed attempt.
        while let tail = messages.last, tail.role == .assistant, tail.content.isEmpty {
            messages.removeLast()
        }
        // Drop the matching user message (we'll re-append it via sendMessage).
        if messages.last?.role == .user, messages.last?.content == previousMessage {
            messages.removeLast()
        }
        sendMessage(previousMessage)
    }

    func clearChat() {
        streamTask?.cancel()
        isStreaming = false
        activeToolCalls = []
        error = nil
        showSuggestions = true
        messages.removeAll()
        messages.append(ChatMessage(
            role: .assistant,
            content: "Hello! I'm **Clarion**, your AI marketing analyst powered by Claude. I can analyze your campaign data across **Google Ads** and **Meta (Facebook/Instagram) Ads**.\n\n**What I can do:**\n- Campaign performance analysis & comparisons\n- Keyword waste detection & optimization\n- Cross-platform CPL, CPA & ROAS analysis\n- Call outcome patterns & admission rates\n- Creative performance & demographic insights\n\n**Tip:** Mention the platform or campaign name in your query for targeted analysis.",
            toolCalls: [],
            dataSummary: nil
        ))
    }
}

// MARK: - Data Types

struct ChatMessage: Identifiable {
    let id = UUID()
    let role: ChatRole
    var content: String
    var toolCalls: [ToolCallInfo]
    var dataSummary: DataSummaryInfo?
    let timestamp = Date()
}

/// Parsed subset of the backend `data_summary` SSE event.
struct DataSummaryInfo: Sendable {
    var platformsQueried: [String]
    var dateRanges: [String]
    var toolsExecuted: [String]

    init?(raw: [String: JSONValue]?) {
        guard let raw else { return nil }
        func stringArray(_ key: String) -> [String] {
            guard case let .array(values)? = raw[key] else { return [] }
            return values.compactMap { value in
                if case let .string(s) = value { return s }
                return nil
            }
        }
        self.platformsQueried = stringArray("platforms_queried")
        self.dateRanges = stringArray("date_ranges")
        self.toolsExecuted = stringArray("tools_executed")
        if platformsQueried.isEmpty && toolsExecuted.isEmpty && dateRanges.isEmpty {
            return nil
        }
    }
}

enum ChatRole {
    case user, assistant
}

struct ToolCallInfo: Identifiable {
    let id = UUID()
    let name: String
    var status: ToolCallStatus
}

enum ToolCallStatus {
    case executing, completed, failed
}

// MARK: - Chat View

struct AnalystChatView: View {
    @Environment(\.sseClient) private var sseClient
    @State private var viewModel: AnalystChatViewModel?
    @FocusState private var isInputFocused: Bool

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                chatContent(vm)
            } else {
                VStack(spacing: 12) {
                    Image(systemName: "brain")
                        .font(.largeTitle)
                        .foregroundStyle(Color.clCyan)
                    Text("AI Analyst requires connection")
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
        }
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbar {
            ToolbarItem(placement: .principal) {
                HStack(spacing: 8) {
                    Image(systemName: "sparkles")
                        .font(.subheadline)
                        .foregroundStyle(Color.clCyan)
                    Text("Clarion")
                        .font(.headline)
                        .fontWeight(.bold)
                        .foregroundStyle(
                            LinearGradient(
                                colors: [.white, Color.clCyan.opacity(0.9), Color.clPrimary.opacity(0.8)],
                                startPoint: .leading,
                                endPoint: .trailing
                            )
                        )
                    if viewModel?.isStreaming == true {
                        Text("Analyzing...")
                            .font(.caption2)
                            .foregroundStyle(Color.clCyan.opacity(0.7))
                    }
                }
            }
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    viewModel?.clearChat()
                } label: {
                    Image(systemName: "trash")
                        .font(.subheadline)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
        }
        .onAppear {
            if viewModel == nil, let client = sseClient {
                viewModel = AnalystChatViewModel(sseClient: client)
            }
        }
        .onDisappear {
            // Cancel any in-flight stream so the SSE task doesn't continue
            // reconnecting in the background after the user leaves the screen.
            viewModel?.cancelStream()
        }
    }

    @ViewBuilder
    private func chatContent(_ vm: AnalystChatViewModel) -> some View {
        VStack(spacing: 0) {
            // Messages
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 16) {
                        ForEach(vm.messages) { message in
                            MessageBubble(message: message, isLastAssistant: message.id == vm.messages.last(where: { $0.role == .assistant })?.id && !vm.isStreaming) {
                                vm.sendMessage($0)
                            }
                            .id(message.id)
                            .transition(.opacity.combined(with: .move(edge: .bottom)))
                        }

                        if vm.isStreaming && !vm.activeToolCalls.isEmpty {
                            toolCallIndicator(vm.activeToolCalls)
                        }
                    }
                    .padding(16)
                }
                .onChange(of: vm.messages.last?.content) { _, _ in
                    if let last = vm.messages.last {
                        withAnimation(.easeOut(duration: 0.2)) {
                            proxy.scrollTo(last.id, anchor: .bottom)
                        }
                    }
                }
                .onChange(of: vm.messages.count) { _, _ in
                    if let last = vm.messages.last {
                        withAnimation(.easeOut(duration: 0.2)) {
                            proxy.scrollTo(last.id, anchor: .bottom)
                        }
                    }
                }
            }

            // Error banner
            if let error = vm.error {
                errorBanner(error)
            }

            // Input area
            inputArea(vm)
        }
    }

    // MARK: - Tool Call Indicator

    @ViewBuilder
    private func toolCallIndicator(_ tools: [String]) -> some View {
        HStack(alignment: .top, spacing: 10) {
            // Pulsing cyan dot
            Circle()
                .fill(Color.clCyan)
                .frame(width: 6, height: 6)
                .shadow(color: Color.clCyan.opacity(0.5), radius: 4)
                .modifier(PulseAnimation())
                .padding(.top, 6)

            VStack(alignment: .leading, spacing: 4) {
                ForEach(tools, id: \.self) { tool in
                    HStack(spacing: 6) {
                        ProgressView()
                            .controlSize(.mini)
                            .tint(Color.clCyan)
                        Text(formatToolName(tool))
                            .font(.caption2)
                            .fontWeight(.medium)
                            .foregroundStyle(Color.clCyan)
                    }
                }
            }
            Spacer()
        }
        .padding(12)
        .background(
            LinearGradient(
                colors: [Color.clNavy800.opacity(0.9), Color.clNavy900.opacity(0.9)],
                startPoint: .top,
                endPoint: .bottom
            )
        )
        .clipShape(RoundedRectangle(cornerRadius: 14))
        .overlay(
            RoundedRectangle(cornerRadius: 14)
                .stroke(Color.clCyan.opacity(0.3), lineWidth: 1)
        )
    }

    // MARK: - Error Banner

    @ViewBuilder
    private func errorBanner(_ error: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.caption)
                .foregroundStyle(Color.clError)
            Text(error)
                .font(.caption)
                .foregroundStyle(Color(red: 1, green: 0.7, blue: 0.7))
                .lineLimit(2)
            Spacer()
            Button {
                viewModel?.retryLast()
                Haptics.light()
            } label: {
                Text("Retry")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(Color.clCyan.opacity(0.15))
                    .clipShape(Capsule())
            }
            Button {
                viewModel?.error = nil
            } label: {
                Image(systemName: "xmark")
                    .font(.caption2)
                    .foregroundStyle(Color.clError.opacity(0.7))
            }
        }
        .padding(12)
        .background(Color(red: 0.3, green: 0.05, blue: 0.05).opacity(0.8))
        .overlay(
            RoundedRectangle(cornerRadius: 12)
                .stroke(Color.clError.opacity(0.3), lineWidth: 1)
        )
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .padding(.horizontal, 16)
        .padding(.vertical, 4)
    }

    // MARK: - Input Area

    @ViewBuilder
    private func inputArea(_ vm: AnalystChatViewModel) -> some View {
        @Bindable var vm = vm

        VStack(spacing: 0) {
            // Suggested queries (before first user message)
            if vm.showSuggestions && vm.messages.count <= 1 {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(AnalystChatViewModel.suggestedQueries, id: \.self) { query in
                            Button {
                                vm.sendMessage(query)
                            } label: {
                                Text(query)
                                    .font(.caption)
                                    .foregroundStyle(Color.clCyan.opacity(0.8))
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 8)
                                    .background(Color.clNavy800.opacity(0.6))
                                    .clipShape(Capsule())
                                    .overlay(
                                        Capsule()
                                            .stroke(Color.clCyan.opacity(0.25), lineWidth: 1)
                                    )
                            }
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                }
            }

            // Input pill
            HStack(spacing: 12) {
                TextField("Ask about your campaigns...", text: $vm.inputText, axis: .vertical)
                    .textFieldStyle(.plain)
                    .foregroundStyle(Color.clTextPrimary)
                    .font(.subheadline)
                    .lineLimit(1...4)
                    .focused($isInputFocused)
                    .onSubmit { vm.sendMessage() }
                    .tint(Color.clCyan)

                if vm.isStreaming {
                    Button {
                        vm.cancelStream()
                        Haptics.medium()
                    } label: {
                        Image(systemName: "stop.circle.fill")
                            .font(.title3)
                            .foregroundStyle(Color.clError)
                    }
                } else {
                    Button {
                        vm.sendMessage()
                        Haptics.light()
                    } label: {
                        Image(systemName: "paperplane.fill")
                            .font(.body)
                            .foregroundStyle(vm.inputText.trimmingCharacters(in: .whitespaces).isEmpty ? Color.clTextTertiary : Color.clCyan)
                    }
                    .disabled(vm.inputText.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
            .background(Color.clNavy800.opacity(0.8))
            .clipShape(Capsule())
            .overlay(
                Capsule()
                    .stroke(
                        isInputFocused ? Color.clCyan.opacity(0.5) : Color.clNavy700.opacity(0.6),
                        lineWidth: 1
                    )
            )
            .shadow(color: Color.clCyan.opacity(isInputFocused ? 0.15 : 0.05), radius: isInputFocused ? 12 : 6)
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(Color.clSurface.opacity(0.8))
        }
    }

    private func formatToolName(_ name: String) -> String {
        name.replacingOccurrences(of: "_", with: " ").capitalized
    }
}

// MARK: - Message Bubble

struct MessageBubble: View {
    let message: ChatMessage
    var isLastAssistant: Bool = false
    var onSuggestionTap: ((String) -> Void)?

    @State private var copied = false

    private var timeString: String {
        let formatter = DateFormatter()
        formatter.timeStyle = .short
        return formatter.string(from: message.timestamp)
    }

    var body: some View {
        HStack(alignment: .top) {
            if message.role == .user { Spacer(minLength: 50) }

            VStack(alignment: message.role == .user ? .trailing : .leading, spacing: 0) {
                // Header: badge + timestamp
                HStack(spacing: 6) {
                    Circle()
                        .fill(message.role == .user ? Color.white.opacity(0.8) : Color.clCyan)
                        .frame(width: 5, height: 5)

                    Text(message.role == .user ? "You" : "Clarion")
                        .font(.caption2)
                        .fontWeight(.semibold)
                        .foregroundStyle(message.role == .user ? .white.opacity(0.9) : Color.clCyan)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 2)
                        .background(
                            message.role == .user
                                ? Color.white.opacity(0.15)
                                : Color.clCyan.opacity(0.15)
                        )
                        .clipShape(Capsule())

                    Text(timeString)
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)

                    Spacer()

                    // Copy button
                    if !message.content.isEmpty {
                        Button {
                            UIPasteboard.general.string = message.content
                            copied = true
                            Haptics.light()
                            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { copied = false }
                        } label: {
                            Image(systemName: copied ? "checkmark" : "doc.on.doc")
                                .font(.caption2)
                                .foregroundStyle(copied ? Color.clGreen : Color.clTextTertiary)
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 14)
                .padding(.bottom, 6)

                // Tool calls
                if !message.toolCalls.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        ForEach(message.toolCalls) { tool in
                            ToolCallBadge(tool: tool)
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.bottom, 6)
                }

                // Data summary card (what Claude actually fetched)
                if let summary = message.dataSummary {
                    DataSummaryCard(summary: summary)
                        .padding(.horizontal, 16)
                        .padding(.bottom, 6)
                }

                // Content
                if !message.content.isEmpty {
                    if message.role == .assistant {
                        MarkdownView(text: message.content)
                            .textSelection(.enabled)
                            .padding(.horizontal, 16)
                            .padding(.bottom, 14)
                    } else {
                        Text(message.content)
                            .font(.body)
                            .lineSpacing(4)
                            .foregroundStyle(.white)
                            .textSelection(.enabled)
                            .padding(.horizontal, 16)
                            .padding(.bottom, 14)
                    }
                } else if message.role == .assistant {
                    // Loading state
                    HStack(spacing: 8) {
                        ProgressView()
                            .controlSize(.small)
                            .tint(Color.clCyan)
                        Text("Analyzing your data...")
                            .font(.caption)
                            .foregroundStyle(Color.clTextTertiary)
                    }
                    .padding(.horizontal, 16)
                    .padding(.bottom, 14)
                }

                // Follow-up suggestions (on last assistant message)
                if isLastAssistant && !message.content.isEmpty {
                    followUpSuggestions
                }
            }
            .background(bubbleBackground)
            .clipShape(RoundedRectangle(cornerRadius: 16))
            .overlay(
                RoundedRectangle(cornerRadius: 16)
                    .stroke(
                        message.role == .user
                            ? Color.clear
                            : Color.clCyan.opacity(0.2),
                        lineWidth: 1
                    )
            )
            .shadow(
                color: message.role == .user
                    ? Color.clCyan.opacity(0.15)
                    : Color.clCyan.opacity(0.08),
                radius: message.role == .user ? 8 : 12
            )

            if message.role == .assistant { Spacer(minLength: 30) }
        }
    }

    @ViewBuilder
    private var bubbleBackground: some View {
        if message.role == .user {
            LinearGradient(
                colors: [Color.clCyan, Color.clPrimary, Color(red: 0.2, green: 0.4, blue: 0.9)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
        } else {
            LinearGradient(
                colors: [Color.clNavy800.opacity(0.9), Color(red: 0.04, green: 0.07, blue: 0.12).opacity(0.9)],
                startPoint: .top,
                endPoint: .bottom
            )
        }
    }

    @ViewBuilder
    private var followUpSuggestions: some View {
        VStack(alignment: .leading, spacing: 6) {
            Rectangle()
                .fill(Color.clCyan.opacity(0.15))
                .frame(height: 1)
                .padding(.horizontal, 16)

            Text("Suggested follow-ups")
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)
                .padding(.horizontal, 16)
                .padding(.top, 4)

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(AnalystChatViewModel.followUpSuggestions, id: \.self) { suggestion in
                        Button {
                            onSuggestionTap?(suggestion)
                        } label: {
                            Text(suggestion)
                                .font(.caption2)
                                .foregroundStyle(Color.clCyan.opacity(0.8))
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(Color.clNavy800.opacity(0.5))
                                .clipShape(Capsule())
                                .overlay(
                                    Capsule()
                                        .stroke(Color.clCyan.opacity(0.2), lineWidth: 1)
                                )
                        }
                    }
                }
                .padding(.horizontal, 16)
            }
            .padding(.bottom, 10)
        }
    }
}

// MARK: - Tool Call Badge

struct ToolCallBadge: View {
    let tool: ToolCallInfo

    var body: some View {
        HStack(spacing: 6) {
            Group {
                switch tool.status {
                case .executing:
                    ProgressView()
                        .controlSize(.mini)
                        .tint(Color.clCyan)
                case .completed:
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundStyle(Color.clGreen)
                case .failed:
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(Color.clError)
                }
            }
            .font(.caption2)

            Text(tool.name.replacingOccurrences(of: "_", with: " ").capitalized)
                .font(.caption2)
                .fontWeight(.medium)
                .foregroundStyle(Color.clTextSecondary)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(Color.clNavy800.opacity(0.6))
        .clipShape(Capsule())
        .overlay(Capsule().stroke(Color.clCyan.opacity(0.2), lineWidth: 1))
    }
}

// MARK: - Data Summary Card

struct DataSummaryCard: View {
    let summary: DataSummaryInfo

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Image(systemName: "chart.bar.doc.horizontal")
                    .font(.caption2)
                    .foregroundStyle(Color.clCyan)
                Text("Data Fetched")
                    .font(.caption2)
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
            }

            if !summary.platformsQueried.isEmpty {
                row(icon: "globe", label: prettyPlatforms(summary.platformsQueried))
            }
            if !summary.dateRanges.isEmpty {
                row(icon: "calendar", label: summary.dateRanges.joined(separator: ", "))
            }
            if !summary.toolsExecuted.isEmpty {
                row(
                    icon: "wrench.and.screwdriver",
                    label: "\(summary.toolsExecuted.count) tool\(summary.toolsExecuted.count == 1 ? "" : "s")"
                )
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.clCyan.opacity(0.08))
        .overlay(
            RoundedRectangle(cornerRadius: 10)
                .strokeBorder(Color.clCyan.opacity(0.25), lineWidth: 1)
        )
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    @ViewBuilder
    private func row(icon: String, label: String) -> some View {
        HStack(spacing: 6) {
            Image(systemName: icon)
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
            Text(label)
                .font(.caption2)
                .foregroundStyle(Color.clTextSecondary)
                .lineLimit(2)
        }
    }

    private func prettyPlatforms(_ raw: [String]) -> String {
        raw.map { platform in
            switch platform {
            case "google_ads": return "Google Ads"
            case "meta_ads", "facebook", "instagram": return "Meta"
            default: return platform.replacingOccurrences(of: "_", with: " ").capitalized
            }
        }.joined(separator: " · ")
    }
}

// MARK: - Pulse Animation

struct PulseAnimation: ViewModifier {
    @State private var isPulsing = false

    func body(content: Content) -> some View {
        content
            .scaleEffect(isPulsing ? 1.3 : 1.0)
            .opacity(isPulsing ? 0.7 : 1.0)
            .animation(.easeInOut(duration: 0.8).repeatForever(autoreverses: true), value: isPulsing)
            .onAppear { isPulsing = true }
    }
}

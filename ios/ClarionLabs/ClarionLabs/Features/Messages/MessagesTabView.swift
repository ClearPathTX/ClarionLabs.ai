import SwiftUI

enum MessageTabType: String, CaseIterable {
    case team = "Team"
    case sms = "SMS"
    case messenger = "Messenger"
}

enum MessagesDeepDest: Hashable {
    case sms(leadId: Int)
    case messenger(leadId: Int)
}

struct MessagesTabView: View {
    @Environment(AppState.self) private var appState
    @State private var selectedTab: MessageTabType = .team
    @State private var deepDest: MessagesDeepDest?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                VStack(spacing: 0) {
                    // Tab selector
                    HStack(spacing: 0) {
                        ForEach(MessageTabType.allCases, id: \.self) { tab in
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
                        case .team:
                            TeamDMListView()
                        case .sms:
                            SMSInboxView()
                        case .messenger:
                            FBMessengerInboxView()
                        }
                    }
                }
            }
            .navigationTitle("Messages")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .navigationDestination(item: $deepDest) { dest in
                switch dest {
                case .sms(let id):
                    SMSConversationView(leadId: id, leadName: "Lead #\(id)")
                case .messenger(let id):
                    FBConversationView(leadId: id, leadName: "Lead #\(id)")
                }
            }
            .task { consumeDeepLink() }
            .onChange(of: appState.deepLinkPending) { _, _ in consumeDeepLink() }
        }
    }

    private func consumeDeepLink() {
        guard let pending = appState.deepLinkPending,
              case .conversation(let leadId, let channel) = pending else { return }
        switch channel {
        case .sms:
            selectedTab = .sms
            deepDest = .sms(leadId: leadId)
        case .messenger:
            selectedTab = .messenger
            deepDest = .messenger(leadId: leadId)
        case .team:
            selectedTab = .team
        }
        appState.deepLinkPending = nil
    }
}

// MARK: - Team DM List

struct TeamDMListView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var conversations: [DMConversation] = []
    @State private var isLoading = true

    var body: some View {
        Group {
            if isLoading && conversations.isEmpty {
                MessageListSkeleton()
            } else if let loadError, conversations.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Conversations",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { await load() }
                }
            } else if conversations.isEmpty {
                EmptyStateView(icon: "bubble.left.and.bubble.right", title: "No Conversations", subtitle: "Start a conversation with a team member")
            } else {
                List {
                    ForEach(conversations) { conv in
                        NavigationLink {
                            DMConversationView(userId: conv.userId ?? conv.id, userName: conv.userName ?? "User")
                        } label: {
                            DMRow(conversation: conv)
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

    @State private var loadError: String?

    private func load() async {
        isLoading = true
        do {
            conversations = try await apiClient.request(.dmConversations)
            loadError = nil
        } catch {
            DebugLog.write("dmConversations FAILED: \(error)", tag: "MSG")
            loadError = error.localizedDescription
        }
        isLoading = false
    }
}

struct DMRow: View {
    let conversation: DMConversation

    var body: some View {
        HStack(spacing: 12) {
            Circle()
                .fill(LinearGradient.clPrimaryGradient)
                .frame(width: 40, height: 40)
                .overlay(
                    Text(initials)
                        .font(.caption)
                        .fontWeight(.bold)
                        .foregroundStyle(.white)
                )

            VStack(alignment: .leading, spacing: 4) {
                Text(conversation.userName ?? "User")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                if let msg = conversation.lastMessage {
                    Text(msg)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .lineLimit(1)
                }
            }

            Spacer()

            VStack(alignment: .trailing, spacing: 4) {
                if let date = conversation.lastMessageAt {
                    Text(date.formatted(.dateTime.hour().minute()))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                if let unread = conversation.unreadCount, unread > 0 {
                    Text("\(unread)")
                        .font(.caption2)
                        .fontWeight(.bold)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.clCyan)
                        .clipShape(Capsule())
                }
            }
        }
        .padding(.vertical, 4)
    }

    private var initials: String {
        let name = conversation.userName ?? "U"
        let parts = name.split(separator: " ")
        if parts.count >= 2 { return String(parts[0].prefix(1) + parts[1].prefix(1)).uppercased() }
        return String(name.prefix(2)).uppercased()
    }
}

// MARK: - DM Conversation

struct DMConversationView: View {
    let userId: Int
    let userName: String
    @Environment(APIClient.self) private var apiClient
    @State private var messages: [DirectMessageResponse] = []
    @State private var inputText = ""
    @State private var isLoading = true
    @State private var convError: String?
    @FocusState private var isInputFocused: Bool

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            VStack(spacing: 0) {
                if let convError {
                    ErrorBanner(message: convError) { self.convError = nil }
                        .padding(.top, 8)
                }
                ScrollView {
                    LazyVStack(spacing: 8) {
                        ForEach(messages) { msg in
                            DMBubble(message: msg)
                        }
                    }
                    .padding(16)
                }

                // Input
                HStack(spacing: 10) {
                    TextField("Message...", text: $inputText)
                        .foregroundStyle(Color.clTextPrimary)
                        .focused($isInputFocused)

                    Button {
                        Task { await sendMessage() }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill")
                            .font(.title3)
                            .foregroundStyle(inputText.isEmpty ? Color.clTextTertiary : Color.clCyan)
                    }
                    .disabled(inputText.isEmpty)
                }
                .padding(12)
                .background(Color.clSurface)
            }
        }
        .navigationTitle(userName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await load() }
    }

    private func load() async {
        isLoading = true
        do {
            messages = try await apiClient.request(.dmMessages(userId: userId, limit: 50, beforeId: nil))
            convError = nil
        } catch {
            DebugLog.write("dmMessages FAILED: \(error)", tag: "MSG")
            convError = "Couldn't load messages: \(error.localizedDescription)"
        }
        isLoading = false
    }

    private func sendMessage() async {
        let text = inputText
        inputText = ""
        do {
            let _: DirectMessageResponse = try await apiClient.request(.dmSend(userId: userId, content: text))
            convError = nil
            await load()
        } catch {
            DebugLog.write("dmSend FAILED: \(error)", tag: "MSG")
            Haptics.error()
            inputText = text  // restore so user can retry
            convError = "Message not sent: \(error.localizedDescription)"
        }
    }
}

struct DMBubble: View {
    let message: DirectMessageResponse

    var body: some View {
        HStack {
            if message.isMine == true { Spacer(minLength: 60) }
            VStack(alignment: message.isMine == true ? .trailing : .leading, spacing: 2) {
                Text(message.content ?? "")
                    .font(.subheadline)
                    .foregroundStyle(message.isMine == true ? .white : Color.clTextPrimary)
                    .padding(10)
                    .background(message.isMine == true ? Color.clPrimary : Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 12))
            }
            if message.isMine != true { Spacer(minLength: 60) }
        }
    }
}

// MARK: - SMS Inbox

/// SMS/iMessage conversations with Meta Ads leads (Power Dialer stack).
///
/// Matches the web `SMSInbox.tsx` — backs onto `/messenger/*` endpoints which
/// go through the Mac Mini fleet. Polls every 10s to pick up inbound replies.
struct SMSInboxView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var conversations: [SMSConversationSummary] = []
    @State private var isLoading = true
    @State private var loadError: String?
    @State private var searchText = ""
    @State private var unreadOnly = false

    /// Debounce handle so we don't hammer the server on every keystroke.
    @State private var searchTask: Task<Void, Never>?

    private static let pollInterval: Duration = .seconds(10)

    var body: some View {
        VStack(spacing: 0) {
            filterBar

            Group {
                if isLoading && conversations.isEmpty {
                    MessageListSkeleton()
                } else if let loadError, conversations.isEmpty {
                    EmptyStateView(
                        icon: "exclamationmark.triangle",
                        title: "Couldn't Load SMS",
                        subtitle: loadError,
                        actionTitle: "Retry"
                    ) {
                        Task { await load() }
                    }
                } else if conversations.isEmpty {
                    EmptyStateView(
                        icon: "text.bubble",
                        title: "No SMS",
                        subtitle: searchText.isEmpty && !unreadOnly
                            ? "No SMS/iMessage conversations yet"
                            : "No conversations match the current filter"
                    )
                } else {
                    List {
                        ForEach(conversations) { conv in
                            NavigationLink {
                                SMSConversationView(
                                    leadId: conv.lead.id,
                                    leadName: conv.lead.fullName ?? conv.lead.phoneNumber
                                )
                            } label: {
                                SMSConversationRow(conversation: conv)
                            }
                            .listRowBackground(Color.clSurface)
                            .listRowSeparatorTint(Color.clBorder)
                        }
                    }
                    .listStyle(.plain)
                    .scrollContentBackground(.hidden)
                }
            }
        }
        .refreshable { await load() }
        .task { await pollingLoop() }
        .onChange(of: searchText) { _, _ in debouncedReload() }
        .onChange(of: unreadOnly) { _, _ in Task { await load() } }
    }

    @ViewBuilder
    private var filterBar: some View {
        HStack(spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: "magnifyingglass")
                    .foregroundStyle(Color.clTextTertiary)
                    .font(.caption)
                TextField("Search name or phone", text: $searchText)
                    .foregroundStyle(Color.clTextPrimary)
                    .font(.subheadline)
                    .autocorrectionDisabled()
                if !searchText.isEmpty {
                    Button {
                        searchText = ""
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 8))

            Button {
                Haptics.selection()
                unreadOnly.toggle()
            } label: {
                Image(systemName: unreadOnly ? "envelope.badge.fill" : "envelope")
                    .foregroundStyle(unreadOnly ? .white : Color.clTextSecondary)
                    .padding(8)
                    .background(unreadOnly ? Color.clCyan : Color.clSurface)
                    .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
    }

    /// 10-second poll loop — mirrors the web app's `setInterval` behavior.
    private func pollingLoop() async {
        await load()
        while !Task.isCancelled {
            try? await Task.sleep(for: Self.pollInterval)
            if Task.isCancelled { break }
            await silentRefresh()
        }
    }

    private func load() async {
        isLoading = true
        do {
            let response: SMSConversationListResponse = try await apiClient.request(
                .smsConversations(
                    search: searchText.isEmpty ? nil : searchText,
                    hasUnread: unreadOnly ? true : nil,
                    skip: nil,
                    limit: 50
                )
            )
            conversations = response.conversations
            loadError = nil
        } catch let apiError as APIError where apiError.isCancellation {
            // Superseded by a newer load (debounce or tab switch). Don't
            // touch state — the next load will overwrite it.
            return
        } catch {
            DebugLog.write("smsConversations FAILED: \(error)", tag: "MSG")
            loadError = error.localizedDescription
        }
        isLoading = false
    }

    /// Refresh without flipping the loading spinner — used by the polling loop
    /// so the UI doesn't flash between polls.
    private func silentRefresh() async {
        do {
            let response: SMSConversationListResponse = try await apiClient.request(
                .smsConversations(
                    search: searchText.isEmpty ? nil : searchText,
                    hasUnread: unreadOnly ? true : nil,
                    skip: nil,
                    limit: 50
                )
            )
            conversations = response.conversations
            loadError = nil
        } catch let apiError as APIError where apiError.isCancellation {
            return
        } catch {
            // Swallow — next tick will try again, don't spam the user.
            DebugLog.write("smsConversations poll tick FAILED: \(error)", tag: "MSG")
        }
    }

    private func debouncedReload() {
        searchTask?.cancel()
        searchTask = Task {
            try? await Task.sleep(for: .milliseconds(300))
            if !Task.isCancelled {
                await load()
            }
        }
    }
}

struct SMSConversationRow: View {
    let conversation: SMSConversationSummary

    private var displayName: String {
        conversation.lead.fullName ?? conversation.lead.phoneNumber
    }

    private var platformIcon: String {
        conversation.lead.platform?.lowercased() == "imessage"
            ? "message.fill"
            : "text.bubble.fill"
    }

    private var platformColor: Color {
        conversation.lead.platform?.lowercased() == "imessage"
            ? Color.clPrimary
            : Color.clGreen
    }

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: platformIcon)
                .foregroundStyle(platformColor)
                .frame(width: 32)

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    Text(displayName)
                        .font(.subheadline)
                        .fontWeight(.medium)
                        .foregroundStyle(Color.clTextPrimary)
                    if let facility = conversation.lead.facilityName {
                        Text(facility)
                            .font(.caption2)
                            .foregroundStyle(Color.clTextTertiary)
                            .lineLimit(1)
                    }
                }
                if let lastContent = conversation.lastMessage?.content {
                    Text(lastContent)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .lineLimit(1)
                }
            }

            Spacer()

            VStack(alignment: .trailing, spacing: 4) {
                if let date = conversation.lastMessageAt {
                    Text(Self.relativeTime(date))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                if conversation.unreadCount > 0 {
                    Text("\(conversation.unreadCount)")
                        .font(.caption2)
                        .fontWeight(.bold)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.clCyan)
                        .clipShape(Capsule())
                }
            }
        }
        .padding(.vertical, 4)
    }

    /// Mirrors the web's `formatTime` in `SMSInbox.tsx`.
    private static func relativeTime(_ date: Date) -> String {
        let diff = Date().timeIntervalSince(date)
        let mins = Int(diff / 60)
        let hours = Int(diff / 3600)
        let days = Int(diff / 86_400)
        if mins < 1 { return "Just now" }
        if mins < 60 { return "\(mins)m" }
        if hours < 24 { return "\(hours)h" }
        if days < 7 { return "\(days)d" }
        return date.formatted(.dateTime.month(.abbreviated).day())
    }
}

// MARK: - SMS Conversation View

/// Full thread view for a single SMS conversation — polls for new messages
/// every 10s, renders inbound/outbound bubbles with timestamps + delivery
/// status, supports image attachments, marks unread messages as read on open.
struct SMSConversationView: View {
    let leadId: Int
    let leadName: String

    @Environment(APIClient.self) private var apiClient
    @State private var messages: [SMSMessage] = []
    @State private var inputText = ""
    @State private var convError: String?
    @State private var isSending = false
    @State private var isInitialLoad = true
    @State private var lastRoutedPhone: String?
    @State private var lastRoutedDeviceId: Int?
    @State private var showRoutingHint = false

    private static let pollInterval: Duration = .seconds(10)

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            VStack(spacing: 0) {
                if let convError {
                    ErrorBanner(message: convError) { self.convError = nil }
                        .padding(.top, 8)
                }
                if showRoutingHint, let lastRoutedPhone {
                    routingHintBanner(phone: lastRoutedPhone)
                }
                messageList
                composerBar
            }
        }
        .navigationTitle(leadName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await pollingLoop() }
    }

    /// Visible banner confirming which Mac Mini phone number the backend
    /// queued this message under. If the recipient sees a DIFFERENT sender
    /// (e.g. an iMessage email), then the mismatch is happening on the
    /// Mac Mini / Messages.app side, not in our code.
    @ViewBuilder
    private func routingHintBanner(phone: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "info.circle.fill")
                .foregroundStyle(Color.clCyan)
                .font(.caption)
            VStack(alignment: .leading, spacing: 2) {
                Text("Sent via \(phone)")
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                if let deviceId = lastRoutedDeviceId {
                    Text("Mac Mini device #\(deviceId)")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            Spacer()
            Button {
                withAnimation { showRoutingHint = false }
            } label: {
                Image(systemName: "xmark.circle.fill")
                    .foregroundStyle(Color.clTextTertiary)
                    .font(.caption)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(Color.clCyan.opacity(0.1))
        .overlay(
            Rectangle()
                .frame(height: 1)
                .foregroundStyle(Color.clCyan.opacity(0.3)),
            alignment: .bottom
        )
    }

    @ViewBuilder
    private var messageList: some View {
        if isInitialLoad && messages.isEmpty {
            ProgressView()
                .tint(Color.clCyan)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if messages.isEmpty {
            VStack(spacing: 8) {
                Image(systemName: "text.bubble")
                    .font(.system(size: 32))
                    .foregroundStyle(Color.clTextTertiary)
                Text("No messages yet")
                    .font(.subheadline)
                    .foregroundStyle(Color.clTextSecondary)
                Text("Send a message to start the conversation")
                    .font(.caption)
                    .foregroundStyle(Color.clTextTertiary)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else {
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 10) {
                        ForEach(messages) { msg in
                            SMSMessageBubble(message: msg)
                                .id(msg.id)
                        }
                    }
                    .padding(16)
                }
                .onChange(of: messages.count) { _, _ in
                    withAnimation {
                        proxy.scrollTo(messages.last?.id, anchor: .bottom)
                    }
                }
                .onAppear {
                    proxy.scrollTo(messages.last?.id, anchor: .bottom)
                }
            }
        }
    }

    @ViewBuilder
    private var composerBar: some View {
        HStack(spacing: 10) {
            TextField("Message...", text: $inputText, axis: .vertical)
                .lineLimit(1...4)
                .foregroundStyle(Color.clTextPrimary)
                .submitLabel(.send)
                .onSubmit {
                    Task { await send() }
                }
            Button {
                Task { await send() }
            } label: {
                if isSending {
                    ProgressView().tint(Color.clCyan)
                } else {
                    Image(systemName: "arrow.up.circle.fill")
                        .font(.title3)
                        .foregroundStyle(inputText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? Color.clTextTertiary : Color.clCyan)
                }
            }
            .disabled(inputText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || isSending)
        }
        .padding(12)
        .background(Color.clSurface)
    }

    /// 10-second poll loop for new messages. Also marks the thread as read
    /// on the first successful load.
    private func pollingLoop() async {
        await load(initial: true)
        await markRead()
        while !Task.isCancelled {
            try? await Task.sleep(for: Self.pollInterval)
            if Task.isCancelled { break }
            await load(initial: false)
        }
    }

    private func load(initial: Bool) async {
        if initial { isInitialLoad = true }
        defer { if initial { isInitialLoad = false } }
        do {
            let response: SMSMessageListResponse = try await apiClient.request(
                .smsMessages(leadId: leadId, skip: nil, limit: 100)
            )
            messages = response.messages
            convError = nil
        } catch let apiError as APIError where apiError.isCancellation {
            return
        } catch {
            DebugLog.write("smsMessages FAILED: \(error)", tag: "MSG")
            if initial {
                convError = "Couldn't load messages: \(error.localizedDescription)"
            }
            // Silent on poll-tick failures
        }
    }

    private func markRead() async {
        do {
            try await apiClient.requestVoid(.smsMarkRead(leadId: leadId))
        } catch {
            // Non-fatal — badge will just stay out of sync for a tick.
            DebugLog.write("smsMarkRead FAILED (non-fatal): \(error)", tag: "MSG")
        }
    }

    private func send() async {
        let text = inputText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !isSending else { return }
        isSending = true
        inputText = ""
        defer { isSending = false }
        do {
            // Decode the full response so we can surface which Mac Mini
            // device / phone number the backend actually queued under.
            let result: SMSSendResult = try await apiClient.request(
                .smsSend(leadId: leadId, content: text, mediaUrl: nil)
            )
            guard result.success else {
                Haptics.error()
                inputText = text
                convError = "SMS not sent: \(result.error ?? "unknown error")"
                DebugLog.write("smsSend returned success=false: \(result.error ?? "nil")", tag: "MSG")
                return
            }
            Haptics.success()
            convError = nil

            if let queued = result.message {
                // Prefer the Mac Mini's configured phone number (set at queue
                // time). `fromPhone` only gets populated after the Mac Mini
                // agent actually dispatches the message.
                let routed = queued.macMiniPhoneNumber ?? queued.fromPhone ?? "(no routed phone)"
                lastRoutedPhone = routed
                lastRoutedDeviceId = queued.macMiniDeviceId
                DebugLog.write(
                    "smsSend OK lead=\(leadId) routedTo=\(routed) deviceId=\(queued.macMiniDeviceId.map(String.init) ?? "nil") messageId=\(queued.id) status=\(queued.status)",
                    tag: "MSG"
                )
                withAnimation { showRoutingHint = true }
                // Auto-dismiss the routing hint after 6 seconds so it doesn't
                // linger on the thread forever.
                Task {
                    try? await Task.sleep(for: .seconds(6))
                    await MainActor.run {
                        withAnimation { showRoutingHint = false }
                    }
                }
            }

            await load(initial: false)
        } catch let apiError as APIError where apiError.isCancellation {
            inputText = text
            return
        } catch {
            DebugLog.write("smsSend FAILED: \(error)", tag: "MSG")
            Haptics.error()
            inputText = text
            convError = "SMS not sent: \(error.localizedDescription)"
        }
    }
}

// MARK: - SMS Bubble

/// Single message bubble with timestamp + delivery status + optional media.
/// Mirrors the web app's bubble styling (cyan outbound, surface inbound).
struct SMSMessageBubble: View {
    let message: SMSMessage

    private var bubbleColor: Color {
        message.isOutbound ? Color.clCyan : Color.clSurface
    }

    private var textColor: Color {
        message.isOutbound ? .white : Color.clTextPrimary
    }

    /// Delivery status icon — matches web's CheckCircle pattern.
    private var deliveryIcon: (name: String, color: Color)? {
        guard message.isOutbound else { return nil }
        switch message.status {
        case "delivered":
            return ("checkmark.circle.fill", .white)
        case "sent":
            return ("checkmark.circle", .white.opacity(0.7))
        case "pending":
            return ("clock", .white.opacity(0.6))
        case "failed":
            return ("exclamationmark.circle.fill", Color.clError)
        default:
            return ("checkmark.circle", .white.opacity(0.5))
        }
    }

    var body: some View {
        HStack {
            if message.isOutbound { Spacer(minLength: 60) }

            VStack(alignment: .leading, spacing: 6) {
                if let mediaUrl = message.mediaUrl, let url = URL(string: mediaUrl) {
                    AsyncImage(url: url) { phase in
                        switch phase {
                        case .success(let image):
                            image
                                .resizable()
                                .scaledToFit()
                                .frame(maxHeight: 200)
                                .clipShape(RoundedRectangle(cornerRadius: 8))
                        case .failure:
                            HStack(spacing: 4) {
                                Image(systemName: "photo")
                                Text("Image failed to load")
                            }
                            .font(.caption2)
                            .foregroundStyle(textColor.opacity(0.7))
                        case .empty:
                            ProgressView()
                                .tint(textColor)
                                .frame(height: 60)
                        @unknown default:
                            EmptyView()
                        }
                    }
                }

                if !message.content.isEmpty {
                    Text(message.content)
                        .font(.subheadline)
                        .foregroundStyle(textColor)
                        .fixedSize(horizontal: false, vertical: true)
                }

                HStack(spacing: 4) {
                    if let date = message.createdAt {
                        Text(Self.bubbleTime(date))
                            .font(.caption2)
                            .foregroundStyle(textColor.opacity(0.7))
                    }
                    if let icon = deliveryIcon {
                        Image(systemName: icon.name)
                            .font(.caption2)
                            .foregroundStyle(icon.color)
                    }
                }
                .frame(maxWidth: .infinity, alignment: message.isOutbound ? .trailing : .leading)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(bubbleColor)
            .clipShape(RoundedRectangle(cornerRadius: 14))

            if !message.isOutbound { Spacer(minLength: 60) }
        }
    }

    /// Short time format that matches the web's `formatMessageTime` output.
    private static func bubbleTime(_ date: Date) -> String {
        let cal = Calendar.current
        if cal.isDateInToday(date) {
            return date.formatted(.dateTime.hour().minute())
        }
        if cal.isDateInYesterday(date) {
            return "Yesterday \(date.formatted(.dateTime.hour().minute()))"
        }
        return date.formatted(.dateTime.month(.abbreviated).day().hour().minute())
    }
}

// MARK: - FB Messenger Inbox

struct FBMessengerInboxView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var conversations: [FBConversationItem] = []
    @State private var isLoading = true
    @State private var loadError: String?

    var body: some View {
        Group {
            if isLoading && conversations.isEmpty {
                MessageListSkeleton()
            } else if let loadError, conversations.isEmpty {
                EmptyStateView(
                    icon: "exclamationmark.triangle",
                    title: "Couldn't Load Messenger",
                    subtitle: loadError,
                    actionTitle: "Retry"
                ) {
                    Task { await load() }
                }
            } else if conversations.isEmpty {
                EmptyStateView(icon: "bubble.left.and.text.bubble.right", title: "No Messenger", subtitle: "No Facebook Messenger conversations yet")
            } else {
                List {
                    ForEach(conversations) { conv in
                        NavigationLink {
                            FBConversationView(leadId: conv.id, leadName: conv.leadName ?? "Unknown")
                        } label: {
                            FBRow(conversation: conv)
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
            conversations = try await apiClient.request(.fbConversations(search: nil, hasUnread: nil, skip: nil, limit: 50))
            loadError = nil
        } catch {
            DebugLog.write("fbConversations FAILED: \(error)", tag: "MSG")
            loadError = error.localizedDescription
        }
        isLoading = false
    }
}

struct FBConversationItem: Codable, Sendable, Identifiable {
    let id: Int
    let leadName: String?
    let lastMessage: String?
    let lastMessageAt: Date?
    let unreadCount: Int?
    let facilityName: String?
}

struct FBRow: View {
    let conversation: FBConversationItem

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "bubble.left.fill")
                .foregroundStyle(Color.clPrimary)
                .frame(width: 32)

            VStack(alignment: .leading, spacing: 4) {
                Text(conversation.leadName ?? "Unknown")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                if let msg = conversation.lastMessage {
                    Text(msg).font(.caption).foregroundStyle(Color.clTextSecondary).lineLimit(1)
                }
            }
            Spacer()
            if let unread = conversation.unreadCount, unread > 0 {
                Text("\(unread)")
                    .font(.caption2).fontWeight(.bold).foregroundStyle(.white)
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Color.clCyan).clipShape(Capsule())
            }
        }
        .padding(.vertical, 4)
    }
}

struct FBConversationView: View {
    let leadId: Int
    let leadName: String
    @Environment(APIClient.self) private var apiClient
    @State private var messages: [FBMessageItem] = []
    @State private var inputText = ""
    @State private var convError: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()
            VStack(spacing: 0) {
                if let convError {
                    ErrorBanner(message: convError) { self.convError = nil }
                        .padding(.top, 8)
                }
                ScrollView {
                    LazyVStack(spacing: 8) {
                        ForEach(messages) { msg in
                            HStack {
                                if msg.direction == "outbound" { Spacer(minLength: 60) }
                                Text(msg.content ?? "")
                                    .font(.subheadline)
                                    .foregroundStyle(msg.direction == "outbound" ? .white : Color.clTextPrimary)
                                    .padding(10)
                                    .background(msg.direction == "outbound" ? Color.clPrimary : Color.clSurface)
                                    .clipShape(RoundedRectangle(cornerRadius: 12))
                                if msg.direction != "outbound" { Spacer(minLength: 60) }
                            }
                        }
                    }
                    .padding(16)
                }
                HStack(spacing: 10) {
                    TextField("Message...", text: $inputText).foregroundStyle(Color.clTextPrimary)
                    Button {
                        Task { await send() }
                    } label: {
                        Image(systemName: "arrow.up.circle.fill")
                            .font(.title3)
                            .foregroundStyle(inputText.isEmpty ? Color.clTextTertiary : Color.clCyan)
                    }
                    .disabled(inputText.isEmpty)
                }
                .padding(12)
                .background(Color.clSurface)
            }
        }
        .navigationTitle(leadName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .task { await load() }
    }

    private func load() async {
        do {
            messages = try await apiClient.request(.fbMessages(leadId: leadId, skip: nil, limit: 50))
            convError = nil
        } catch {
            DebugLog.write("fbMessages FAILED: \(error)", tag: "MSG")
            convError = "Couldn't load messages: \(error.localizedDescription)"
        }
    }

    private func send() async {
        let text = inputText; inputText = ""
        do {
            try await apiClient.requestVoid(.fbSend(leadId: leadId, content: text))
            convError = nil
            await load()
        } catch {
            DebugLog.write("fbSend FAILED: \(error)", tag: "MSG")
            Haptics.error()
            inputText = text
            convError = "Message not sent: \(error.localizedDescription)"
        }
    }
}

struct FBMessageItem: Codable, Sendable, Identifiable {
    let id: Int
    let content: String?
    let direction: String?
    let createdAt: Date?
}

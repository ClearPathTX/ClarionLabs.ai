import SwiftUI

struct CRMLeadListView: View {
    @Environment(APIClient.self) private var apiClient
    @Environment(AppState.self) private var appState
    @State private var viewModel: CRMLeadListViewModel?
    @State private var showFilters = false
    @State private var showCreateLead = false
    @State private var searchText = ""
    @State private var viewMode: CRMViewMode = .list
    @State private var showBulkDeleteConfirm = false
    @State private var showBulkEditSheet = false
    @State private var exportedCSV: URL?
    @State private var isExporting = false
    @State private var deepLinkedLeadId: Int?

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                switch viewMode {
                case .list:
                    if let vm = viewModel {
                        mainContent(vm)
                    } else {
                        // Shape-matched skeleton beats a generic spinner: user
                        // sees the layout settle in instead of a blank screen.
                        LeadListSkeleton()
                            .transition(.opacity)
                    }
                case .kanban:
                    CRMKanbanView()
                }
            }
            .navigationTitle("CRM")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbarBackground(Color.clNavy900.opacity(0.95), for: .navigationBar)
            .toolbarBackground(.visible, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    HStack(spacing: 12) {
                        NavigationLink {
                            CRMDashboardView()
                        } label: {
                            Image(systemName: "chart.bar.xaxis")
                                .foregroundStyle(Color.clCyan)
                        }

                        Button {
                            withAnimation(.easeInOut(duration: 0.2)) {
                                viewMode = viewMode == .list ? .kanban : .list
                            }
                            Haptics.selection()
                        } label: {
                            Image(systemName: viewMode == .list ? "rectangle.split.3x1" : "list.bullet")
                                .foregroundStyle(Color.clCyan)
                        }
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    HStack(spacing: 12) {
                        if viewMode == .list {
                            Button {
                                withAnimation {
                                    viewModel?.isSelectionMode.toggle()
                                    if viewModel?.isSelectionMode == false {
                                        viewModel?.selectedLeadIds.removeAll()
                                    }
                                }
                            } label: {
                                Image(systemName: viewModel?.isSelectionMode == true ? "xmark.circle" : "checkmark.circle")
                                    .foregroundStyle(viewModel?.isSelectionMode == true ? Color.clCyan : Color.clTextSecondary)
                            }

                            Button {
                                showFilters = true
                            } label: {
                                Image(systemName: "line.3.horizontal.decrease.circle")
                                    .foregroundStyle(viewModel?.hasActiveFilters == true ? Color.clCyan : Color.clTextSecondary)
                            }

                            Menu {
                                Button {
                                    Task { await exportCSV() }
                                } label: {
                                    Label("Export CSV", systemImage: "square.and.arrow.up")
                                }
                                .disabled(isExporting)

                                if let vm = viewModel {
                                    Button {
                                        vm.showDeletedLeads.toggle()
                                        Task { await vm.loadCurrentTab() }
                                    } label: {
                                        Label(
                                            vm.showDeletedLeads ? "Hide Deleted" : "Show Deleted",
                                            systemImage: vm.showDeletedLeads ? "eye.slash" : "trash.slash"
                                        )
                                    }
                                }
                            } label: {
                                Image(systemName: "ellipsis.circle")
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                        }

                        Button {
                            showCreateLead = true
                        } label: {
                            Image(systemName: "plus.circle.fill")
                                .foregroundStyle(Color.clCyan)
                        }
                    }
                }
            }
            .sheet(isPresented: $showFilters) {
                if let vm = viewModel {
                    CRMFilterSheet(viewModel: vm)
                }
            }
            .sheet(isPresented: $showCreateLead) {
                CRMLeadCreateView(apiClient: apiClient) {
                    Task { await viewModel?.refresh() }
                }
            }
            .sheet(item: Binding(
                get: { exportedCSV.map { ShareableFile(url: $0) } },
                set: { exportedCSV = $0?.url }
            )) { file in
                ShareSheet(items: [file.url])
            }
            .sheet(isPresented: $showBulkEditSheet) {
                if let vm = viewModel {
                    BulkEditSheet(selectedCount: vm.selectedLeadIds.count) { edit in
                        await vm.bulkEdit(edit)
                        Haptics.success()
                    }
                }
            }
            .navigationDestination(item: $deepLinkedLeadId) { leadId in
                CRMLeadDetailView(leadId: leadId)
            }
            .task {
                if viewModel == nil {
                    let vm = CRMLeadListViewModel(apiClient: apiClient)
                    viewModel = vm
                    await vm.loadInitial()
                }
                consumePendingDeepLink()
            }
            .onChange(of: appState.deepLinkPending) { _, _ in
                consumePendingDeepLink()
            }
            .onReceive(NotificationCenter.default.publisher(for: .tabReselected)) { note in
                // User tapped the CRM tab while already on it — pop any
                // pushed lead detail off the stack so they land back on the list.
                guard (note.object as? AppTab) == .crm else { return }
                deepLinkedLeadId = nil
            }
        }
    }

    private func consumePendingDeepLink() {
        guard let pending = appState.deepLinkPending else { return }
        if case .lead(let id) = pending {
            deepLinkedLeadId = id
            appState.deepLinkPending = nil
        }
    }

    private func exportCSV() async {
        guard let vm = viewModel else { return }
        isExporting = true
        defer { isExporting = false }
        if let url = await vm.exportCurrentTabAsCSV() {
            Haptics.success()
            exportedCSV = url
        } else {
            Haptics.error()
        }
    }

    @ViewBuilder
    private func mainContent(_ vm: CRMLeadListViewModel) -> some View {
        @Bindable var vm = vm

        ZStack(alignment: .bottom) {
            VStack(spacing: 0) {
                // Tab selector: Google / Meta
                tabSelector(vm)

                // Analytics overview cards
                if let analytics = vm.analyticsOverview {
                    analyticsCards(analytics)
                }

                // Search bar
                searchBar(vm)

                // Lead list
                leadList(vm)
            }

            // Bulk action bar
            if vm.isSelectionMode && !vm.selectedLeadIds.isEmpty {
                bulkActionBar(vm)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
    }

    // MARK: - Tab Selector

    @ViewBuilder
    private func tabSelector(_ vm: CRMLeadListViewModel) -> some View {
        HStack(spacing: 0) {
            ForEach(CRMTab.allCases, id: \.self) { tab in
                Button {
                    Haptics.selection()
                    vm.selectedTab = tab
                    Task { await vm.loadCurrentTab() }
                } label: {
                    VStack(spacing: 6) {
                        HStack(spacing: 6) {
                            Text(tab.rawValue)
                                .font(.subheadline)
                                .fontWeight(vm.selectedTab == tab ? .semibold : .regular)

                            let count = tab == .google ? vm.googleTotal : vm.metaTotal
                            if count > 0 {
                                Text("\(count)")
                                    .font(.caption2)
                                    .fontWeight(.bold)
                                    .foregroundStyle(.white)
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(vm.selectedTab == tab ? Color.clCyan : Color.clBorder)
                                    .clipShape(Capsule())
                            }
                        }
                        .foregroundStyle(vm.selectedTab == tab ? Color.clCyan : Color.clTextSecondary)

                        Rectangle()
                            .fill(vm.selectedTab == tab ? Color.clCyan : Color.clear)
                            .frame(height: 2)
                    }
                }
                .frame(maxWidth: .infinity)
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .background(Color.clSurface.opacity(0.5))
    }

    // MARK: - Analytics Cards

    @ViewBuilder
    private func analyticsCards(_ analytics: CRMAnalyticsOverview) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 10) {
                miniKPI(title: "Total Leads", value: "\(analytics.totalLeads)", icon: "person.fill")
                miniKPI(title: "VOB Rate", value: String(format: "%.0f%%", analytics.vobRate * 100), icon: "checkmark.shield")
                miniKPI(title: "Admit Rate", value: String(format: "%.0f%%", analytics.admissionRate * 100), icon: "heart.fill")
                miniKPI(title: "Conversion", value: String(format: "%.0f%%", analytics.conversionRate * 100), icon: "arrow.up.right")
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
        }
    }

    @ViewBuilder
    private func miniKPI(title: String, value: String, icon: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.caption2)
                    .foregroundStyle(Color.clCyan)
                Text(title)
                    .font(.caption2)
                    .foregroundStyle(Color.clTextSecondary)
            }
            Text(value)
                .font(.headline)
                .fontWeight(.bold)
                .foregroundStyle(Color.clTextPrimary)
        }
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    // MARK: - Search Bar

    @ViewBuilder
    private func searchBar(_ vm: CRMLeadListViewModel) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .foregroundStyle(Color.clTextTertiary)

            TextField("Search leads...", text: $searchText)
                .foregroundStyle(Color.clTextPrimary)
                .onChange(of: searchText) { _, newValue in
                    vm.onSearchChanged(newValue)
                }

            if !searchText.isEmpty {
                Button {
                    searchText = ""
                    vm.onSearchChanged("")
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
        }
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
    }

    // MARK: - Lead List

    @ViewBuilder
    private func leadList(_ vm: CRMLeadListViewModel) -> some View {
        Group {
            switch vm.selectedTab {
            case .google:
                googleLeadList(vm)
            case .meta:
                metaLeadList(vm)
            }
        }
    }

    @ViewBuilder
    private func googleLeadList(_ vm: CRMLeadListViewModel) -> some View {
        if vm.isLoading && vm.googleLeads.isEmpty {
            LeadListSkeleton()
        } else if vm.googleLeads.isEmpty {
            EmptyStateView(
                icon: "person.2",
                title: "No Leads Found",
                subtitle: vm.hasActiveFilters ? "Try adjusting your filters" : "No Google Ads leads yet"
            )
        } else {
            List {
                ForEach(vm.googleLeads) { lead in
                    if vm.isSelectionMode {
                        Button {
                            vm.toggleSelection(id: lead.id)
                            Haptics.light()
                        } label: {
                            HStack(spacing: 10) {
                                Image(systemName: vm.selectedLeadIds.contains(lead.id) ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(vm.selectedLeadIds.contains(lead.id) ? Color.clCyan : Color.clTextTertiary)
                                    .font(.title3)
                                GoogleLeadRow(lead: lead)
                            }
                        }
                        .listRowBackground(vm.selectedLeadIds.contains(lead.id) ? Color.clCyan.opacity(0.08) : Color.clSurface)
                        .listRowSeparatorTint(Color.clBorder)
                    } else {
                        NavigationLink {
                            CRMLeadDetailView(leadId: lead.id)
                        } label: {
                            GoogleLeadRow(lead: lead)
                        }
                        .listRowBackground(Color.clSurface)
                        .listRowSeparatorTint(Color.clBorder)
                        .swipeActions(edge: .trailing) {
                            statusSwipeActions(leadId: lead.id, currentStatus: lead.status, vm: vm)
                        }
                    }
                }

                if vm.googlePage < vm.googleTotalPages {
                    HStack {
                        Spacer()
                        ProgressView()
                            .tint(Color.clCyan)
                        Spacer()
                    }
                    .listRowBackground(Color.clBackground)
                    .onAppear {
                        Task { await vm.loadMoreGoogleLeads() }
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .refreshable { await vm.refresh() }
        }
    }

    @ViewBuilder
    private func metaLeadList(_ vm: CRMLeadListViewModel) -> some View {
        if vm.isLoading && vm.metaLeads.isEmpty {
            LeadListSkeleton()
        } else if vm.metaLeads.isEmpty {
            EmptyStateView(
                icon: "f.cursive.circle",
                title: "No Meta Leads",
                subtitle: vm.hasActiveFilters ? "Try adjusting your filters" : "No Meta Ads leads yet"
            )
        } else {
            List {
                ForEach(vm.metaLeads) { lead in
                    NavigationLink {
                        MetaLeadDetailView(leadId: lead.id)
                    } label: {
                        MetaLeadRow(lead: lead)
                    }
                    .listRowBackground(Color.clSurface)
                    .listRowSeparatorTint(Color.clBorder)
                }

                if vm.metaPage < vm.metaTotalPages {
                    HStack {
                        Spacer()
                        ProgressView()
                            .tint(Color.clCyan)
                        Spacer()
                    }
                    .listRowBackground(Color.clBackground)
                    .onAppear {
                        Task { await vm.loadMoreMetaLeads() }
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .refreshable { await vm.refresh() }
        }
    }

    // MARK: - Bulk Action Bar

    @ViewBuilder
    private func bulkActionBar(_ vm: CRMLeadListViewModel) -> some View {
        VStack(spacing: 0) {
            Divider().background(Color.clBorder)

            VStack(spacing: 10) {
                HStack {
                    Text("\(vm.selectedLeadIds.count) selected")
                        .font(.subheadline)
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clTextPrimary)

                    Spacer()

                    Button {
                        let allIds = Set(vm.googleLeads.map(\.id))
                        if vm.selectedLeadIds == allIds {
                            vm.selectedLeadIds.removeAll()
                        } else {
                            vm.selectedLeadIds = allIds
                        }
                    } label: {
                        Text(vm.selectedLeadIds.count == vm.googleLeads.count ? "Deselect All" : "Select All")
                            .font(.caption)
                            .foregroundStyle(Color.clCyan)
                    }
                }

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        Button {
                            Task { await vm.bulkMarkVobVerified(); Haptics.success() }
                        } label: {
                            HStack(spacing: 6) {
                                if vm.isBulkUpdating {
                                    ProgressView().tint(.white).controlSize(.mini)
                                }
                                Label("Mark VOB", systemImage: "checkmark.shield.fill")
                                    .font(.caption)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(.white)
                            }
                            .padding(.horizontal, 14)
                            .padding(.vertical, 8)
                            .background(Color.clGreen)
                            .clipShape(Capsule())
                        }
                        .disabled(vm.isBulkUpdating)

                        ForEach(leadStatuses, id: \.self) { status in
                            Button {
                                Task {
                                    await vm.bulkUpdateStatus(status)
                                    Haptics.success()
                                }
                            } label: {
                                Text(status.capitalized)
                                    .font(.caption)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(.white)
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 8)
                                    .background(statusTint(status))
                                    .clipShape(Capsule())
                            }
                            .disabled(vm.isBulkUpdating)
                        }

                        Button {
                            showBulkEditSheet = true
                        } label: {
                            Label("Edit", systemImage: "slider.horizontal.3")
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(.white)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 8)
                                .background(Color.clCyan)
                                .clipShape(Capsule())
                        }
                        .disabled(vm.isBulkUpdating)

                        Button(role: .destructive) {
                            showBulkDeleteConfirm = true
                        } label: {
                            Label("Delete", systemImage: "trash.fill")
                                .font(.caption)
                                .fontWeight(.semibold)
                                .foregroundStyle(.white)
                                .padding(.horizontal, 14)
                                .padding(.vertical, 8)
                                .background(Color.clError)
                                .clipShape(Capsule())
                        }
                        .disabled(vm.isBulkUpdating)
                    }
                }
                .opacity(vm.isBulkUpdating ? 0.6 : 1.0)
                .animation(.easeInOut(duration: 0.15), value: vm.isBulkUpdating)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .background(Color.clSurface)
        }
        .confirmationDialog(
            "Delete \(vm.selectedLeadIds.count) lead\(vm.selectedLeadIds.count == 1 ? "" : "s")?",
            isPresented: $showBulkDeleteConfirm,
            titleVisibility: .visible
        ) {
            Button("Delete", role: .destructive) {
                Task {
                    await vm.bulkDelete()
                    Haptics.warning()
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This will remove the selected leads. They can be restored by an admin.")
        }
    }

    // MARK: - Swipe Actions

    @ViewBuilder
    private func statusSwipeActions(leadId: Int, currentStatus: String?, vm: CRMLeadListViewModel) -> some View {
        let nextStatuses = leadStatuses.filter { $0 != currentStatus }
        ForEach(nextStatuses.prefix(3), id: \.self) { status in
            Button {
                Task { await vm.updateLeadStatus(leadId: leadId, newStatus: status) }
            } label: {
                Text(status.capitalized)
            }
            .tint(statusTint(status))
        }
    }

    private func statusTint(_ status: String) -> Color {
        switch status {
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

// MARK: - Google Lead Row

struct GoogleLeadRow: View {
    let lead: LeadListItem

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                if lead.isDeleted == true {
                    Image(systemName: "trash.fill")
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                        .accessibilityLabel("Deleted")
                }
                if lead.isHotlist == true {
                    Image(systemName: "flame.fill")
                        .font(.caption)
                        .foregroundStyle(.orange)
                        .accessibilityLabel("Hotlist")
                }
                if let flag = lead.leadStatusFlag, flag != "none" {
                    Circle()
                        .fill(statusFlagColor(flag))
                        .frame(width: 8, height: 8)
                        .accessibilityLabel("Flag: \(flag)")
                }
                Text(lead.displayName)
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(lead.isDeleted == true ? Color.clTextTertiary : Color.clTextPrimary)
                    .strikethrough(lead.isDeleted == true)
                    .lineLimit(1)

                Spacer()

                if let status = lead.status {
                    StatusBadge(status: status)
                }
            }

            HStack(spacing: 12) {
                if let campaign = lead.campaignName {
                    Label(campaign, systemImage: "megaphone")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .lineLimit(1)
                }

                Spacer()

                HStack(spacing: 8) {
                    if lead.vobVerified == true {
                        Image(systemName: "checkmark.shield.fill")
                            .font(.caption)
                            .foregroundStyle(Color.clGreen)
                            .accessibilityLabel("VOB Verified")
                    }
                    if lead.admitted == true {
                        Image(systemName: "heart.fill")
                            .font(.caption)
                            .foregroundStyle(Color.clGreen)
                            .accessibilityLabel("Admitted")
                    }
                }
            }

            if let facility = lead.facilityName {
                Label(facility, systemImage: "building.2")
                    .font(.caption2)
                    .foregroundStyle(Color.clTextSecondary)
                    .lineLimit(1)
            }

            if let disposition = lead.disposition, !disposition.isEmpty {
                Text(disposition.capitalized)
                    .font(.caption2)
                    .foregroundStyle(Color.clPrimary)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Color.clPrimary.opacity(0.15))
                    .clipShape(Capsule())
            }

            HStack {
                if let phone = lead.contactPhone {
                    Text(phone)
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                Spacer()
                if let score = lead.completenessScore, score > 0 {
                    Text("\(Int(score * 100))% complete")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                if let activity = lead.lastActivityAt ?? lead.leadCreatedAt {
                    Text(activity.formatted(.relative(presentation: .numeric)))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(leadAccessibilityLabel)
    }

    private func statusFlagColor(_ flag: String) -> Color {
        switch flag.lowercased() {
        case "red": return .red
        case "yellow": return .yellow
        case "green": return .green
        default: return .gray
        }
    }

    private var leadAccessibilityLabel: String {
        var parts = [lead.displayName]
        if let status = lead.status { parts.append("Status: \(status)") }
        if let campaign = lead.campaignName { parts.append("Campaign: \(campaign)") }
        if lead.vobVerified == true { parts.append("VOB verified") }
        if lead.admitted == true { parts.append("Admitted") }
        return parts.joined(separator: ", ")
    }
}

// MARK: - Meta Lead Row

struct MetaLeadRow: View {
    let lead: MetaLead

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(lead.displayName)
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                    .lineLimit(1)

                Spacer()

                if let status = lead.dialerStatus {
                    StatusBadge(status: status)
                }
            }

            HStack(spacing: 12) {
                if let campaign = lead.campaignName {
                    Label(campaign, systemImage: "megaphone")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .lineLimit(1)
                }

                Spacer()

                if let state = lead.state {
                    Text(state)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }

            HStack {
                if let phone = lead.phoneNumber {
                    Text(phone)
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                Spacer()
                if let date = lead.createdTime ?? lead.createdAt {
                    Text(date.formatted(.dateTime.month(.abbreviated).day()))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
        }
        .padding(.vertical, 4)
    }
}

// MARK: - Status Badge

struct StatusBadge: View {
    let status: String

    var body: some View {
        Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
            .font(.caption2)
            .fontWeight(.semibold)
            .foregroundStyle(.white)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(color)
            .clipShape(Capsule())
            .accessibilityLabel("Status: \(status.replacingOccurrences(of: "_", with: " "))")
    }

    private var color: Color {
        switch status.lowercased() {
        case "new": return .blue
        case "contacted", "in_progress": return .cyan
        case "vob", "connected": return .purple
        case "qualified": return .orange
        case "admitted": return .green
        case "lost", "not_qualified", "do_not_call": return .red
        case "attempted", "callback": return .yellow
        default: return .gray
        }
    }
}

// MARK: - View Mode

enum CRMViewMode: String, Sendable {
    case list
    case kanban
}

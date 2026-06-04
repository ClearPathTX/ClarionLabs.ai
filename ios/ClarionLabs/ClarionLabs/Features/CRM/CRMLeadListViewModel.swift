import Foundation
import Combine

@MainActor @Observable
final class CRMLeadListViewModel {
    // Data
    var googleLeads: [LeadListItem] = []
    var metaLeads: [MetaLead] = []
    var analyticsOverview: CRMAnalyticsOverview?

    // Pagination — Google
    var googlePage = 1
    var googleTotalPages = 1
    var googleTotal = 0
    var isLoadingGoogleMore = false

    // Pagination — Meta
    var metaPage = 1
    var metaTotalPages = 1
    var metaTotal = 0
    var isLoadingMetaMore = false

    // State
    var isLoading = false
    /// True while any bulk mutation (status / VOB / delete / edit) is in
    /// flight. Drives the disabled state on the bulk action bar so a fast
    /// double-tap can't fire two requests against the same selection.
    var isBulkUpdating = false
    var error: String?
    var searchText = ""
    var selectedTab: CRMTab = .google

    // Filters
    var statusFilter: String?
    var campaignFilter: Int?
    var leadSourceFilter: String?
    var vobFilter: Bool?
    var admittedFilter: Bool?
    var dateRange: DateRangeOption = .allTime
    var sortBy = "lead_created_at"
    var sortOrder = "desc"
    var showDeletedLeads = false

    // Meta filters
    var metaStatusFilter: String?
    var metaStateFilter: String?

    // Bulk selection
    var selectedLeadIds: Set<Int> = []
    var isSelectionMode = false

    // Filter options from backend
    var availableStatuses: [String] = []
    var availableSources: [String] = []

    private let apiClient: APIClient
    private var searchDebounceTask: Task<Void, Never>?

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    // MARK: - Load

    func loadInitial() async {
        isLoading = true
        error = nil

        // Load filters + data concurrently (sequential awaits — async let crashes in Swift 6)
        await withTaskGroup(of: Void.self) { group in
            group.addTask { await self.loadFilters() }
            group.addTask { await self.loadCurrentTab() }
            group.addTask { await self.loadAnalytics() }
        }

        isLoading = false
    }

    func loadCurrentTab() async {
        switch selectedTab {
        case .google:
            try? await loadGoogleLeads(reset: true)
        case .meta:
            try? await loadMetaLeads(reset: true)
        }
    }

    func refresh() async {
        await loadCurrentTab()
        await loadAnalytics()
    }

    // MARK: - Google Leads

    func loadGoogleLeads(reset: Bool = false) async throws {
        if reset {
            googlePage = 1
            googleLeads = []
        }

        let dateRange = dateRangeDates()
        do {
            let response: LeadsListResponse = try await apiClient.request(
                .crmLeads(
                    page: googlePage,
                    pageSize: AppConstants.Pagination.leadListPageSize,
                    status: statusFilter,
                    search: searchText.isEmpty ? nil : searchText,
                    sortBy: sortBy,
                    sortOrder: sortOrder,
                    dateFrom: dateRange.from,
                    dateTo: dateRange.to,
                    assignedTo: nil,
                    vobVerified: vobFilter,
                    admitted: admittedFilter,
                    campaignId: campaignFilter,
                    leadSource: leadSourceFilter,
                    includeDeleted: showDeletedLeads ? true : nil
                )
            )
            if reset {
                googleLeads = response.leads
            } else {
                googleLeads.append(contentsOf: response.leads)
            }
            googleTotal = response.total
            googleTotalPages = response.totalPages
            error = nil
        } catch {
            DebugLog.write("loadGoogleLeads failed: \(error)", tag: "CRM")
            self.error = error.localizedDescription
            throw error
        }
    }

    func loadMoreGoogleLeads() async {
        guard !isLoadingGoogleMore, googlePage < googleTotalPages else { return }
        isLoadingGoogleMore = true
        defer { isLoadingGoogleMore = false }
        googlePage += 1
        do {
            try await loadGoogleLeads(reset: false)
        } catch {
            // Roll back so user can retry the same page
            googlePage -= 1
        }
    }

    // MARK: - Meta Leads

    func loadMetaLeads(reset: Bool = false) async throws {
        if reset {
            metaPage = 1
            metaLeads = []
        }

        let dateRange = dateRangeDates()
        do {
            let response: MetaLeadsListResponse = try await apiClient.request(
                .metaLeads(
                    page: metaPage,
                    pageSize: AppConstants.Pagination.leadListPageSize,
                    search: searchText.isEmpty ? nil : searchText,
                    dialerStatus: metaStatusFilter,
                    state: metaStateFilter,
                    campaignId: nil,
                    dateFrom: dateRange.from,
                    dateTo: dateRange.to
                )
            )
            if reset {
                metaLeads = response.allLeads
            } else {
                metaLeads.append(contentsOf: response.allLeads)
            }
            metaTotal = response.total
            metaTotalPages = response.totalPages ?? 1
            error = nil
        } catch {
            DebugLog.write("loadMetaLeads failed: \(error)", tag: "CRM")
            self.error = error.localizedDescription
            throw error
        }
    }

    func loadMoreMetaLeads() async {
        guard !isLoadingMetaMore, metaPage < metaTotalPages else { return }
        isLoadingMetaMore = true
        defer { isLoadingMetaMore = false }
        metaPage += 1
        do {
            try await loadMetaLeads(reset: false)
        } catch {
            metaPage -= 1
        }
    }

    // MARK: - Analytics

    func loadAnalytics() async {
        let dates = dateRangeDates()
        do {
            analyticsOverview = try await apiClient.cachedRequest(
                .crmAnalyticsOverview(dateFrom: dates.from, dateTo: dates.to),
                ttl: CacheTTL.crmLeads,
                policy: .cacheFirst
            )
        } catch {
            DebugLog.write("Analytics load failed (non-critical): \(error)", tag: "CRM")
        }
    }

    // MARK: - Filters

    func loadFilters() async {
        do {
            availableStatuses = try await apiClient.request(.crmFilterStatuses)
        } catch {
            DebugLog.write("Failed to load filter statuses: \(error)", tag: "CRM")
        }
        do {
            availableSources = try await apiClient.request(.crmFilterSources)
        } catch {
            DebugLog.write("Failed to load filter sources: \(error)", tag: "CRM")
        }
    }

    func applyFilters() async {
        await loadCurrentTab()
        await loadAnalytics()
    }

    func clearFilters() async {
        statusFilter = nil
        campaignFilter = nil
        leadSourceFilter = nil
        vobFilter = nil
        admittedFilter = nil
        dateRange = .allTime
        metaStatusFilter = nil
        metaStateFilter = nil
        await applyFilters()
    }

    var hasActiveFilters: Bool {
        statusFilter != nil || campaignFilter != nil || leadSourceFilter != nil ||
        vobFilter != nil || admittedFilter != nil || dateRange != .allTime ||
        metaStatusFilter != nil || metaStateFilter != nil
    }

    /// Unique campaigns derived from currently loaded Google leads, sorted by name.
    /// Client-side fallback since no dedicated `crmFilterCampaigns` endpoint exists yet.
    var availableCampaigns: [(id: Int, name: String)] {
        var seen: [Int: String] = [:]
        for lead in googleLeads {
            if let id = lead.campaignId, let name = lead.campaignName, !name.isEmpty, seen[id] == nil {
                seen[id] = name
            }
        }
        return seen
            .map { (id: $0.key, name: $0.value) }
            .sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    // MARK: - Search (debounced)

    func onSearchChanged(_ text: String) {
        searchText = text
        searchDebounceTask?.cancel()
        searchDebounceTask = Task {
            try? await Task.sleep(for: .milliseconds(300))
            guard !Task.isCancelled else { return }
            await loadCurrentTab()
        }
    }

    // MARK: - Bulk Actions

    func toggleSelection(id: Int) {
        if selectedLeadIds.contains(id) {
            selectedLeadIds.remove(id)
        } else {
            selectedLeadIds.insert(id)
        }
    }

    func bulkUpdateStatus(_ newStatus: String) async {
        guard !selectedLeadIds.isEmpty, !isBulkUpdating else { return }
        isBulkUpdating = true
        defer { isBulkUpdating = false }
        do {
            let _: BulkUpdateResponse = try await apiClient.request(
                .crmBulkUpdate(leadIds: Array(selectedLeadIds), updates: ["status": newStatus])
            )
            selectedLeadIds.removeAll()
            isSelectionMode = false
            await loadCurrentTab()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func bulkMarkVobVerified() async {
        guard !selectedLeadIds.isEmpty, !isBulkUpdating else { return }
        isBulkUpdating = true
        defer { isBulkUpdating = false }
        do {
            let _: BulkUpdateResponse = try await apiClient.request(
                .crmBulkUpdate(leadIds: Array(selectedLeadIds), updates: ["vob_verified": "true"])
            )
            selectedLeadIds.removeAll()
            isSelectionMode = false
            await loadCurrentTab()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func bulkDelete() async {
        guard !selectedLeadIds.isEmpty, !isBulkUpdating else { return }
        isBulkUpdating = true
        defer { isBulkUpdating = false }
        do {
            let _: BulkUpdateResponse = try await apiClient.request(
                .crmBulkDelete(leadIds: Array(selectedLeadIds))
            )
            selectedLeadIds.removeAll()
            isSelectionMode = false
            await loadCurrentTab()
        } catch {
            self.error = error.localizedDescription
        }
    }

    func bulkEdit(_ edit: BulkEditRequest) async {
        guard !selectedLeadIds.isEmpty, !isBulkUpdating else { return }
        isBulkUpdating = true
        defer { isBulkUpdating = false }
        do {
            let _: BulkUpdateResponse = try await apiClient.request(
                .crmBulkEdit(leadIds: Array(selectedLeadIds), body: edit)
            )
            selectedLeadIds.removeAll()
            isSelectionMode = false
            await loadCurrentTab()
        } catch {
            self.error = error.localizedDescription
        }
    }

    // MARK: - CSV Export

    /// Try server-side CSV (24 cols, up to 10k rows). If the server endpoint errors
    /// (backend bug, transient 5xx), fall back to a client-side CSV from the paginated list endpoint.
    func exportCurrentTabAsCSV() async -> URL? {
        let dates = dateRangeDates()
        let dateFormatter = DateFormatter()
        dateFormatter.dateFormat = "yyyy-MM-dd"
        dateFormatter.locale = Locale(identifier: "en_US_POSIX")
        let fileURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("crm-leads-export-\(dateFormatter.string(from: Date())).csv")

        // 1) Server-side export
        do {
            let data = try await apiClient.requestData(
                .crmExportCSV(
                    status: statusFilter,
                    search: searchText.isEmpty ? nil : searchText,
                    dateFrom: dates.from,
                    dateTo: dates.to,
                    assignedTo: nil,
                    vobVerified: vobFilter,
                    admitted: admittedFilter,
                    campaignId: campaignFilter,
                    leadSource: leadSourceFilter
                )
            )
            if !data.isEmpty {
                try data.write(to: fileURL)
                return fileURL
            }
        } catch {
            DebugLog.write("Server CSV export failed, falling back to client loop: \(error)", tag: "CRM")
        }

        // 2) Fallback: fetch paginated leads and build CSV client-side (12 cols, up to 10k rows).
        do {
            let response: LeadsListResponse = try await apiClient.request(
                .crmLeads(
                    page: 1,
                    pageSize: AppConstants.Pagination.csvExportPageSize,
                    status: statusFilter,
                    search: searchText.isEmpty ? nil : searchText,
                    sortBy: sortBy,
                    sortOrder: sortOrder,
                    dateFrom: dates.from,
                    dateTo: dates.to,
                    assignedTo: nil,
                    vobVerified: vobFilter,
                    admitted: admittedFilter,
                    campaignId: campaignFilter,
                    leadSource: leadSourceFilter,
                    includeDeleted: showDeletedLeads ? true : nil
                )
            )
            guard !response.leads.isEmpty else {
                self.error = "No leads to export"
                return nil
            }
            let headers = ["ID", "Lead ID", "Status", "Campaign", "Source", "Contact Name", "Contact Phone", "VOB Verified", "Admitted", "Disposition", "Facility", "Created At"]
            func csvEscape(_ v: String?) -> String {
                guard let v else { return "" }
                return "\"\(v.replacingOccurrences(of: "\"", with: "\"\""))\""
            }
            let iso = ISO8601DateFormatter()
            var lines: [String] = [headers.joined(separator: ",")]
            for lead in response.leads {
                let row: [String] = [
                    "\(lead.id)",
                    csvEscape(lead.leadId),
                    lead.status ?? "",
                    csvEscape(lead.campaignName),
                    lead.leadSource ?? "",
                    csvEscape(lead.contactName),
                    csvEscape(lead.contactPhone),
                    lead.vobVerified == true ? "Yes" : "No",
                    lead.admitted == true ? "Yes" : "No",
                    lead.disposition ?? "",
                    csvEscape(lead.facilityName),
                    lead.leadCreatedAt.map { iso.string(from: $0) } ?? ""
                ]
                lines.append(row.joined(separator: ","))
            }
            try lines.joined(separator: "\n").data(using: .utf8)?.write(to: fileURL)
            return fileURL
        } catch {
            DebugLog.write("Client CSV fallback failed: \(error)", tag: "CRM")
            self.error = "Export failed: \(error.localizedDescription)"
            return nil
        }
    }

    // MARK: - Quick Status Update (swipe)

    func updateLeadStatus(leadId: Int, newStatus: String) async {
        do {
            let _: LeadDetail = try await apiClient.request(
                .crmUpdateLead(leadId: leadId, body: LeadUpdateRequest(status: newStatus))
            )
            // Update in-place instead of full list reload
            if let idx = googleLeads.firstIndex(where: { $0.id == leadId }) {
                googleLeads[idx].status = newStatus
            }
        } catch {
            self.error = error.localizedDescription
        }
    }

    // MARK: - Helpers

    private func dateRangeDates() -> (from: String?, to: String?) {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withFullDate]
        let now = Date()

        switch dateRange {
        case .allTime: return (nil, nil)
        case .last7:
            return (formatter.string(from: Calendar.current.date(byAdding: .day, value: -7, to: now)!), formatter.string(from: now))
        case .last30:
            return (formatter.string(from: Calendar.current.date(byAdding: .day, value: -30, to: now)!), formatter.string(from: now))
        case .last90:
            return (formatter.string(from: Calendar.current.date(byAdding: .day, value: -90, to: now)!), formatter.string(from: now))
        case .last365:
            return (formatter.string(from: Calendar.current.date(byAdding: .day, value: -365, to: now)!), formatter.string(from: now))
        }
    }
}

// MARK: - Supporting Types

struct BulkUpdateResponse: Codable, Sendable {
    let updatedCount: Int?
    let failedIds: [Int]?
    let errors: [String]?
}

enum CRMTab: String, CaseIterable, Sendable {
    case google = "Google"
    case meta = "Meta"
}

enum DateRangeOption: String, CaseIterable, Sendable {
    case allTime = "All Time"
    case last7 = "7 Days"
    case last30 = "30 Days"
    case last90 = "90 Days"
    case last365 = "365 Days"
}

let leadStatuses = ["new", "contacted", "vob", "qualified", "admitted", "lost"]

let metaLeadStatuses = ["new", "in_progress", "attempted", "connected", "qualified", "not_qualified", "callback", "do_not_call"]

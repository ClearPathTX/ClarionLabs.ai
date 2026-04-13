import Foundation

/// App-wide constants. Prefer adding values here rather than scattering
/// magic numbers across feature code.
enum AppConstants {

    /// Default pagination sizes. These should match the web app's defaults
    /// where possible so that iOS and web have comparable UX.
    enum Pagination {
        /// Default page size for lead lists (Google + Meta).
        static let leadListPageSize = 50

        /// Page size for CRM notes list on a single lead.
        static let leadNotesPageSize = 25

        /// Page size for CRM tasks list on a single lead.
        static let leadTasksPageSize = 25

        /// Page size for dashboard widgets showing overdue / recent tasks.
        static let dashboardTaskWidgetPageSize = 5

        /// Page size used by Kanban bulk load (keep high so drags work smoothly).
        static let kanbanBulkPageSize = 500

        /// Page size used by CSV export (effectively "all rows").
        static let csvExportPageSize = 10_000
    }
}

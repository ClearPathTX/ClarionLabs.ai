import SwiftUI

// MARK: - Skeleton Shapes

/// A rounded rectangle placeholder that shimmers
struct SkeletonBlock: View {
    var width: CGFloat? = nil
    var height: CGFloat = 14

    var body: some View {
        RoundedRectangle(cornerRadius: 4)
            .fill(Color.clSurface)
            .frame(width: width, height: height)
            .shimmer()
    }
}

// MARK: - CRM Lead Row Skeleton

struct LeadRowSkeleton: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                SkeletonBlock(width: 140, height: 14)
                Spacer()
                SkeletonBlock(width: 60, height: 20)
            }
            HStack {
                SkeletonBlock(width: 180, height: 12)
                Spacer()
            }
            HStack {
                SkeletonBlock(width: 90, height: 10)
                Spacer()
                SkeletonBlock(width: 50, height: 10)
            }
        }
        .padding(.vertical, 6)
    }
}

/// Full list skeleton showing multiple lead row placeholders
struct LeadListSkeleton: View {
    var count: Int = 8

    var body: some View {
        List {
            ForEach(0..<count, id: \.self) { _ in
                LeadRowSkeleton()
                    .listRowBackground(Color.clSurface)
                    .listRowSeparatorTint(Color.clBorder)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .allowsHitTesting(false)
    }
}

// MARK: - KPI Card Skeleton

struct KPICardSkeleton: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            SkeletonBlock(width: 60, height: 10)
            SkeletonBlock(width: 80, height: 22)
        }
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

// MARK: - Kanban Column Skeleton

struct KanbanColumnSkeleton: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Header
            HStack(spacing: 8) {
                SkeletonBlock(width: 8, height: 8)
                SkeletonBlock(width: 70, height: 12)
                SkeletonBlock(width: 24, height: 16)
                Spacer()
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(Color.clSurface.opacity(0.5))
            .clipShape(RoundedRectangle(cornerRadius: 8))

            // Cards
            ForEach(0..<3, id: \.self) { _ in
                VStack(alignment: .leading, spacing: 6) {
                    SkeletonBlock(width: 130, height: 14)
                    SkeletonBlock(width: 180, height: 11)
                    HStack {
                        SkeletonBlock(width: 32, height: 14)
                        Spacer()
                        SkeletonBlock(width: 50, height: 10)
                    }
                }
                .padding(10)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
        }
        .frame(width: 260)
    }
}

struct KanbanBoardSkeleton: View {
    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(alignment: .top, spacing: 12) {
                ForEach(0..<4, id: \.self) { _ in
                    KanbanColumnSkeleton()
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
        }
        .allowsHitTesting(false)
    }
}

// MARK: - Dashboard Card Skeleton

struct DashboardCardSkeleton: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            SkeletonBlock(width: 100, height: 12)
            SkeletonBlock(height: 28)
            SkeletonBlock(width: 140, height: 10)
        }
        .padding(16)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }
}

// MARK: - Dashboard Loading Skeleton (KPI cards + chart placeholder)

struct DashboardSkeleton: View {
    var body: some View {
        VStack(spacing: 16) {
            // KPI row
            HStack(spacing: 10) {
                ForEach(0..<4, id: \.self) { _ in KPICardSkeleton() }
            }

            // Chart placeholder
            VStack(alignment: .leading, spacing: 8) {
                SkeletonBlock(width: 120, height: 14)
                SkeletonBlock(height: 160)
            }
            .padding(16)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 12))

            // Table placeholder
            VStack(spacing: 8) {
                ForEach(0..<4, id: \.self) { _ in
                    HStack {
                        SkeletonBlock(width: 100, height: 12)
                        Spacer()
                        SkeletonBlock(width: 60, height: 12)
                        SkeletonBlock(width: 40, height: 12)
                    }
                }
            }
            .padding(16)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 12))

            Spacer()
        }
        .padding(16)
        .allowsHitTesting(false)
    }
}

// MARK: - Message Row Skeleton

struct MessageRowSkeleton: View {
    var body: some View {
        HStack(spacing: 12) {
            RoundedRectangle(cornerRadius: 20)
                .fill(Color.clSurface)
                .frame(width: 40, height: 40)
                .shimmer()
            VStack(alignment: .leading, spacing: 4) {
                SkeletonBlock(width: 120, height: 14)
                SkeletonBlock(width: 200, height: 11)
            }
            Spacer()
            SkeletonBlock(width: 36, height: 10)
        }
        .padding(.vertical, 4)
    }
}

struct MessageListSkeleton: View {
    var count: Int = 6

    var body: some View {
        List {
            ForEach(0..<count, id: \.self) { _ in
                MessageRowSkeleton()
                    .listRowBackground(Color.clSurface)
                    .listRowSeparatorTint(Color.clBorder)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .allowsHitTesting(false)
    }
}

// MARK: - Notification Row Skeleton

struct NotificationRowSkeleton: View {
    var body: some View {
        HStack(spacing: 12) {
            RoundedRectangle(cornerRadius: 8)
                .fill(Color.clSurface)
                .frame(width: 32, height: 32)
                .shimmer()
            VStack(alignment: .leading, spacing: 4) {
                SkeletonBlock(width: 160, height: 13)
                SkeletonBlock(width: 220, height: 11)
                SkeletonBlock(width: 80, height: 9)
            }
            Spacer()
        }
        .padding(.vertical, 4)
    }
}

struct NotificationListSkeleton: View {
    var body: some View {
        List {
            ForEach(0..<6, id: \.self) { _ in
                NotificationRowSkeleton()
                    .listRowBackground(Color.clSurface)
                    .listRowSeparatorTint(Color.clBorder)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .allowsHitTesting(false)
    }
}

// MARK: - BEN Patient Row Skeleton

struct PatientRowSkeleton: View {
    var body: some View {
        HStack(spacing: 12) {
            RoundedRectangle(cornerRadius: 20)
                .fill(Color.clSurface)
                .frame(width: 36, height: 36)
                .shimmer()
            VStack(alignment: .leading, spacing: 4) {
                SkeletonBlock(width: 140, height: 14)
                SkeletonBlock(width: 100, height: 10)
            }
            Spacer()
            SkeletonBlock(width: 50, height: 20)
        }
        .padding(.vertical, 4)
    }
}

// MARK: - BEN Patient List Skeleton

struct PatientListSkeleton: View {
    var body: some View {
        List {
            ForEach(0..<6, id: \.self) { _ in
                PatientRowSkeleton()
                    .listRowBackground(Color.clSurface)
                    .listRowSeparatorTint(Color.clBorder)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .allowsHitTesting(false)
    }
}

// MARK: - BEN Patient Detail Skeleton

struct PatientDetailSkeleton: View {
    var body: some View {
        VStack(spacing: 16) {
            // Info card
            VStack(alignment: .leading, spacing: 10) {
                SkeletonBlock(width: 90, height: 12)
                VStack(spacing: 8) {
                    ForEach(0..<5, id: \.self) { _ in
                        HStack {
                            SkeletonBlock(width: 60, height: 10)
                            SkeletonBlock(width: 140, height: 12)
                            Spacer()
                        }
                    }
                }
                .padding(12)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }

            // Button placeholder
            SkeletonBlock(height: 48)
                .clipShape(RoundedRectangle(cornerRadius: 12))
        }
        .padding(16)
        .allowsHitTesting(false)
    }
}

// MARK: - BEN Eligibility Check List Skeleton

struct EligibilityCheckListSkeleton: View {
    var body: some View {
        List {
            ForEach(0..<5, id: \.self) { _ in
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        SkeletonBlock(width: 120, height: 14)
                        Spacer()
                        SkeletonBlock(width: 50, height: 18)
                    }
                    HStack {
                        SkeletonBlock(width: 150, height: 10)
                        Spacer()
                        SkeletonBlock(width: 60, height: 9)
                    }
                }
                .padding(.vertical, 4)
                .listRowBackground(Color.clSurface)
                .listRowSeparatorTint(Color.clBorder)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .allowsHitTesting(false)
    }
}

// MARK: - BEN Eligibility Result Skeleton

struct EligibilityResultSkeleton: View {
    var body: some View {
        VStack(spacing: 16) {
            // Status badge
            HStack {
                SkeletonBlock(width: 36, height: 36)
                SkeletonBlock(width: 100, height: 24)
            }
            .padding(16)
            .frame(maxWidth: .infinity)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 12))

            // Plan info card
            VStack(alignment: .leading, spacing: 10) {
                SkeletonBlock(width: 120, height: 12)
                VStack(spacing: 8) {
                    ForEach(0..<4, id: \.self) { _ in
                        HStack {
                            SkeletonBlock(width: 80, height: 10)
                            SkeletonBlock(width: 160, height: 12)
                            Spacer()
                        }
                    }
                }
                .padding(12)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }

            // Benefits card
            VStack(alignment: .leading, spacing: 10) {
                SkeletonBlock(width: 80, height: 12)
                VStack(spacing: 8) {
                    ForEach(0..<6, id: \.self) { _ in
                        HStack {
                            SkeletonBlock(width: 90, height: 10)
                            SkeletonBlock(width: 70, height: 12)
                            Spacer()
                        }
                    }
                }
                .padding(12)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
            }

            Spacer()
        }
        .padding(16)
        .allowsHitTesting(false)
    }
}

import SwiftUI

/// Preset date range picker with custom date option
struct DateRangePicker: View {
    @Binding var selectedPreset: DatePreset
    @Binding var customStart: Date
    @Binding var customEnd: Date
    @State private var showCustomPicker = false

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(DatePreset.allCases) { preset in
                    Button {
                        Haptics.selection()
                        selectedPreset = preset
                        if preset == .custom {
                            showCustomPicker = true
                        }
                    } label: {
                        Text(preset.label)
                            .font(.caption)
                            .fontWeight(selectedPreset == preset ? .semibold : .regular)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(selectedPreset == preset ? Color.clPrimary : Color.clSecondaryBackground)
                            .foregroundStyle(selectedPreset == preset ? .white : .primary)
                            .clipShape(Capsule())
                    }
                }
            }
            .padding(.horizontal)
        }
        .sheet(isPresented: $showCustomPicker) {
            NavigationStack {
                Form {
                    DatePicker("Start Date", selection: $customStart, displayedComponents: .date)
                    DatePicker("End Date", selection: $customEnd, displayedComponents: .date)
                }
                .navigationTitle("Custom Date Range")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .confirmationAction) {
                        Button("Done") { showCustomPicker = false }
                    }
                }
            }
            .presentationDetents([.medium])
        }
    }
}

enum DatePreset: String, CaseIterable, Identifiable, Sendable {
    case sevenDays = "7d"
    case fourteenDays = "14d"
    case thirtyDays = "30d"
    case ninetyDays = "90d"
    case custom

    var id: String { rawValue }

    var label: String {
        switch self {
        case .sevenDays: return "7 Days"
        case .fourteenDays: return "14 Days"
        case .thirtyDays: return "30 Days"
        case .ninetyDays: return "90 Days"
        case .custom: return "Custom"
        }
    }

    var days: Int {
        switch self {
        case .sevenDays: return 6
        case .fourteenDays: return 13
        case .thirtyDays: return 29
        case .ninetyDays: return 89
        case .custom: return 29
        }
    }

    func dateRange(customStart: Date? = nil, customEnd: Date? = nil) -> (start: String, end: String) {
        if self == .custom, let start = customStart, let end = customEnd {
            return (start.apiDateString, end.apiDateString)
        }
        return Date.dateRange(days: days)
    }
}

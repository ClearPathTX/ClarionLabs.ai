import SwiftUI

/// Sticky header bar that scopes data to a chosen facility.
///
/// Renders only for internal users (clients see their org-implied scope).
/// Tapping the bar opens a sheet with the user's available facilities; the
/// current selection is persisted via `FacilityContext`.
struct FacilityPickerBar: View {
    let context: FacilityContext

    @State private var showingPicker = false

    var body: some View {
        Button {
            showingPicker = true
        } label: {
            HStack(spacing: 10) {
                Image(systemName: "building.2.fill")
                    .font(.subheadline)
                    .foregroundStyle(Color.clCyan)

                VStack(alignment: .leading, spacing: 1) {
                    Text("Facility")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextSecondary)
                    Text(context.current?.name ?? "All facilities")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Color.clTextPrimary)
                        .lineLimit(1)
                }

                Spacer()

                if context.isLoading {
                    ProgressView()
                        .controlSize(.small)
                        .tint(Color.clCyan)
                } else {
                    Image(systemName: "chevron.up.chevron.down")
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(Color.clSurface)
            .overlay(
                Rectangle()
                    .fill(Color.clBorder)
                    .frame(height: 0.5),
                alignment: .bottom
            )
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Switch facility")
        .accessibilityHint("Current: \(context.current?.name ?? "All facilities")")
        .sheet(isPresented: $showingPicker) {
            FacilityPickerSheet(context: context)
        }
    }
}

/// Sheet showing the user's facilities. The "All facilities" row at the top
/// resets to the unscoped (cross-facility) view.
private struct FacilityPickerSheet: View {
    let context: FacilityContext
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Button {
                        context.selectFacility(nil)
                        dismiss()
                    } label: {
                        HStack {
                            Image(systemName: "rectangle.3.group.fill")
                                .foregroundStyle(Color.clCyan)
                            Text("All facilities")
                                .foregroundStyle(Color.clTextPrimary)
                            Spacer()
                            if context.current == nil {
                                Image(systemName: "checkmark")
                                    .foregroundStyle(Color.clCyan)
                            }
                        }
                    }
                    .listRowBackground(Color.clSurface)
                }

                Section("Facilities") {
                    if context.isLoading && context.available.isEmpty {
                        ForEach(0..<4, id: \.self) { _ in
                            HStack {
                                SkeletonBlock(width: 140, height: 14)
                                Spacer()
                            }
                            .padding(.vertical, 4)
                            .listRowBackground(Color.clSurface)
                        }
                    } else if let error = context.loadError, context.available.isEmpty {
                        EmptyStateView(
                            icon: "exclamationmark.triangle",
                            title: "Couldn't load facilities",
                            subtitle: error,
                            actionTitle: "Retry"
                        ) {
                            Task { await context.refreshAvailable(userType: "internal") }
                        }
                        .listRowBackground(Color.clSurface)
                    } else if context.available.isEmpty {
                        EmptyStateView(
                            icon: "building.2",
                            title: "No facilities",
                            subtitle: "Your account doesn't have any facility access yet"
                        )
                        .listRowBackground(Color.clSurface)
                    } else {
                        ForEach(context.available) { facility in
                            Button {
                                context.selectFacility(facility)
                                Haptics.selection()
                                dismiss()
                            } label: {
                                HStack {
                                    Text(facility.name)
                                        .foregroundStyle(Color.clTextPrimary)
                                    Spacer()
                                    if context.current?.name == facility.name {
                                        Image(systemName: "checkmark")
                                            .foregroundStyle(Color.clCyan)
                                    }
                                }
                            }
                            .listRowBackground(Color.clSurface)
                        }
                    }
                }
            }
            .scrollContentBackground(.hidden)
            .background(Color.clBackground)
            .navigationTitle("Switch Facility")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Done") { dismiss() }
                        .foregroundStyle(Color.clCyan)
                }
            }
        }
    }
}

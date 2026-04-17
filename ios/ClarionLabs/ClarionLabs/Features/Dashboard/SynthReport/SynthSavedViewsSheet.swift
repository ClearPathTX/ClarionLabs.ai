import SwiftUI

/// Saved views manager. Mirrors web's per-report "Saved Views" menu:
/// list existing views, apply one, mark default, rename, delete, or save the
/// current filter combination as a new view.
struct SynthSavedViewsSheet: View {
    let vm: SynthDashboardViewModel
    let reportType: String

    @Environment(\.dismiss) private var dismiss
    @State private var showSaveForm = false
    @State private var newName = ""
    @State private var newIsDefault = false
    @State private var isSaving = false
    @State private var error: String?
    @State private var renamingView: SynthSavedView?
    @State private var renamingText = ""

    private var views: [SynthSavedView] {
        vm.savedViewsByType[reportType] ?? []
    }

    private var isLoading: Bool {
        vm.loadingSavedViewsTypes.contains(reportType)
    }

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                if isLoading && views.isEmpty {
                    ProgressView().tint(Color.clCyan)
                } else {
                    content
                }
            }
            .navigationTitle("Saved Views")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Done") { dismiss() }
                        .foregroundStyle(Color.clCyan)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        showSaveForm = true
                    } label: {
                        Image(systemName: "plus")
                            .foregroundStyle(Color.clCyan)
                    }
                }
            }
        }
        .task { await vm.loadSavedViews(for: reportType) }
        .sheet(isPresented: $showSaveForm) {
            saveFormSheet
        }
        .alert("Rename View", isPresented: .constant(renamingView != nil), presenting: renamingView) { view in
            TextField("Name", text: $renamingText)
            Button("Cancel", role: .cancel) { renamingView = nil }
            Button("Save") {
                Task { await rename(view) }
            }
        } message: { _ in
            Text("Enter a new name for this saved view.")
        }
    }

    @ViewBuilder
    private var content: some View {
        List {
            if let error {
                Section {
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }
                .listRowBackground(Color.clError.opacity(0.1))
            }

            if views.isEmpty {
                Section {
                    VStack(spacing: 8) {
                        Image(systemName: "bookmark")
                            .font(.largeTitle)
                            .foregroundStyle(Color.clTextSecondary)
                        Text("No saved views")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                        Text("Save your current filters to quickly return to this view later.")
                            .font(.caption)
                            .foregroundStyle(Color.clTextTertiary)
                            .multilineTextAlignment(.center)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 24)
                }
                .listRowBackground(Color.clSurface)
            } else {
                Section {
                    ForEach(views) { view in
                        row(view)
                    }
                }
                .listRowBackground(Color.clSurface)
            }
        }
        .scrollContentBackground(.hidden)
    }

    @ViewBuilder
    private func row(_ view: SynthSavedView) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Button {
                Task {
                    await vm.applySavedView(view)
                    dismiss()
                }
            } label: {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 4) {
                        Text(view.name)
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextPrimary)
                        if view.isDefault == true {
                            Image(systemName: "star.fill")
                                .font(.system(size: 9))
                                .foregroundStyle(Color.clWarning)
                        }
                    }
                    if let f = view.filters {
                        Text(filterSummary(f))
                            .font(.caption2)
                            .foregroundStyle(Color.clTextSecondary)
                            .lineLimit(1)
                    }
                }
            }
            .buttonStyle(.plain)
            Spacer()
            Menu {
                Button {
                    Task { await toggleDefault(view) }
                } label: {
                    Label(view.isDefault == true ? "Unset as default" : "Set as default",
                          systemImage: view.isDefault == true ? "star.slash" : "star")
                }
                Button {
                    Task { await updateCurrentFilters(view) }
                } label: {
                    Label("Overwrite with current filters", systemImage: "arrow.clockwise")
                }
                Button {
                    renamingText = view.name
                    renamingView = view
                } label: {
                    Label("Rename", systemImage: "pencil")
                }
                Button(role: .destructive) {
                    Task { await delete(view) }
                } label: {
                    Label("Delete", systemImage: "trash")
                }
            } label: {
                Image(systemName: "ellipsis.circle")
                    .foregroundStyle(Color.clTextSecondary)
            }
        }
    }

    @ViewBuilder
    private var saveFormSheet: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()
                List {
                    Section("Name") {
                        TextField("My view", text: $newName)
                            .foregroundStyle(Color.clTextPrimary)
                    }
                    .listRowBackground(Color.clSurface)

                    Section {
                        Toggle("Set as default", isOn: $newIsDefault)
                            .tint(Color.clCyan)
                            .foregroundStyle(Color.clTextPrimary)
                    } footer: {
                        Text("Defaults are applied automatically when you open this tab.")
                            .foregroundStyle(Color.clTextTertiary)
                    }
                    .listRowBackground(Color.clSurface)

                    Section("Current Filters") {
                        Text(filterSummary(vm.currentFilters()))
                            .font(.caption)
                            .foregroundStyle(Color.clTextSecondary)
                    }
                    .listRowBackground(Color.clSurface)

                    if let error {
                        Text(error)
                            .font(.caption)
                            .foregroundStyle(Color.clError)
                            .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("Save View")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") {
                        newName = ""
                        newIsDefault = false
                        showSaveForm = false
                    }
                    .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Save") { Task { await saveNew() } }
                        .fontWeight(.semibold)
                        .foregroundStyle(Color.clCyan)
                        .disabled(isSaving || newName.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
        }
    }

    // MARK: - Filter summary

    private func filterSummary(_ f: SynthSavedFilters) -> String {
        var parts: [String] = []
        if let preset = f.preset {
            parts.append(DatePreset(rawValue: preset)?.label ?? preset)
        }
        if let owner = f.owner { parts.append("Owner: \(owner)") }
        if let stage = f.stage {
            parts.append("Stage: \(stage.replacingOccurrences(of: "_", with: " ").capitalized)")
        }
        if let sg = f.sourceGroup {
            parts.append("Source: \(sg.replacingOccurrences(of: "_", with: " ").capitalized)")
        }
        return parts.isEmpty ? "No filters" : parts.joined(separator: " · ")
    }

    // MARK: - Actions

    private func saveNew() async {
        let trimmed = newName.trimmingCharacters(in: .whitespaces)
        guard !trimmed.isEmpty else { return }
        isSaving = true
        error = nil
        do {
            try await vm.createSavedView(reportType: reportType, name: trimmed, isDefault: newIsDefault)
            Haptics.success()
            newName = ""
            newIsDefault = false
            showSaveForm = false
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        isSaving = false
    }

    private func rename(_ view: SynthSavedView) async {
        let trimmed = renamingText.trimmingCharacters(in: .whitespaces)
        guard !trimmed.isEmpty else { renamingView = nil; return }
        do {
            try await vm.updateSavedView(view, name: trimmed)
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
        renamingView = nil
    }

    private func toggleDefault(_ view: SynthSavedView) async {
        do {
            try await vm.updateSavedView(view, isDefault: !(view.isDefault ?? false))
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
    }

    private func updateCurrentFilters(_ view: SynthSavedView) async {
        do {
            try await vm.updateSavedView(view, updateFilters: true)
            Haptics.success()
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
    }

    private func delete(_ view: SynthSavedView) async {
        do {
            try await vm.deleteSavedView(view)
            Haptics.success()
        } catch {
            self.error = (error as? APIError)?.errorDescription ?? error.localizedDescription
        }
    }
}

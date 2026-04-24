import SwiftUI
import Combine

/// Debounced search bar
struct SearchBar: View {
    let placeholder: String
    @Binding var text: String
    var onSearch: ((String) -> Void)?

    @State private var debounceTask: Task<Void, Never>?

    var body: some View {
        HStack {
            Image(systemName: "magnifyingglass")
                .foregroundStyle(.secondary)

            TextField(placeholder, text: $text)
                .textFieldStyle(.plain)
                .autocorrectionDisabled()
                .textInputAutocapitalization(.never)
                .onChange(of: text) { _, newValue in
                    debounceTask?.cancel()
                    debounceTask = Task {
                        try? await Task.sleep(for: .milliseconds(500))
                        if !Task.isCancelled {
                            onSearch?(newValue)
                        }
                    }
                }

            if !text.isEmpty {
                Button {
                    text = ""
                    onSearch?("")
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(.secondary)
                }
            }
        }
        .padding(10)
        .background(Color.clSecondaryBackground)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }
}

#Preview {
    SearchBar(placeholder: "Search leads...", text: .constant(""))
        .padding()
}

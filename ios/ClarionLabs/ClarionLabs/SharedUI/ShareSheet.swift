import SwiftUI
import UIKit

/// Identifiable wrapper so `.sheet(item:)` can present a file URL.
struct ShareableFile: Identifiable {
    let url: URL
    var id: String { url.absoluteString }
}

/// SwiftUI wrapper around UIActivityViewController for sharing files/URLs/text.
struct ShareSheet: UIViewControllerRepresentable {
    let items: [Any]
    var activities: [UIActivity]? = nil

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: activities)
    }

    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}

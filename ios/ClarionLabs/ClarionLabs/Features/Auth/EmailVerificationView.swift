import SwiftUI

struct EmailVerificationView: View {
    let email: String
    @Environment(AuthManager.self) private var authManager
    @Environment(\.dismiss) private var dismiss

    @State private var isResending = false
    @State private var resendSuccess = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            VStack(spacing: 32) {
                Spacer()

                Image(systemName: "envelope.badge")
                    .font(.system(size: 64))
                    .foregroundStyle(Color.clPrimary)

                VStack(spacing: 12) {
                    Text("Verify Your Email")
                        .font(.title2)
                        .fontWeight(.bold)

                    Text("We sent a verification link to:")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)

                    Text(email)
                        .font(.subheadline)
                        .fontWeight(.medium)

                    Text("Please check your inbox and click the link to verify your account.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .padding(.top, 4)
                }

                if let error = errorMessage {
                    Text(error)
                        .font(.caption)
                        .foregroundStyle(Color.clError)
                }

                if resendSuccess {
                    Label("Verification email sent!", systemImage: "checkmark.circle.fill")
                        .font(.caption)
                        .foregroundStyle(Color.clSuccess)
                }

                Button {
                    Task { await resendEmail() }
                } label: {
                    Group {
                        if isResending {
                            ProgressView()
                                .tint(.clPrimary)
                        } else {
                            Text("Resend Verification Email")
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 44)
                }
                .buttonStyle(.bordered)
                .tint(.clPrimary)
                .disabled(isResending)
                .padding(.horizontal)

                Spacer()
            }
            .padding()
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
        }
    }

    private func resendEmail() async {
        isResending = true
        errorMessage = nil
        resendSuccess = false

        do {
            try await authManager.resendVerification(email: email)
            resendSuccess = true
            Haptics.success()
        } catch {
            DebugLog.write("resendVerification FAILED: \(error)", tag: "AUTH")
            errorMessage = "Failed to resend. Please try again."
            Haptics.error()
        }

        isResending = false
    }
}

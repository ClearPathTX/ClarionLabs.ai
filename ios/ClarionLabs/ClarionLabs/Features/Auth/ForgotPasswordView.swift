import SwiftUI

struct ForgotPasswordView: View {
    @Environment(AuthManager.self) private var authManager
    @Environment(\.dismiss) private var dismiss

    @State private var email = ""
    @State private var isLoading = false
    @State private var successMessage: String?
    @State private var errorMessage: String?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            ScrollView {
                VStack(spacing: 24) {
                    Spacer().frame(height: 40)

                    // Header
                    VStack(spacing: 12) {
                        Image(systemName: "key.fill")
                            .font(.system(size: 48))
                            .foregroundStyle(Color.clCyan)
                            .shadow(color: Color.clCyan.opacity(0.5), radius: 15)

                        Text("Reset Password")
                            .font(.title2)
                            .fontWeight(.bold)
                            .foregroundStyle(Color.clTextPrimary)

                        Text("Enter your email and we'll send you a link to reset your password.")
                            .font(.subheadline)
                            .foregroundStyle(Color.clTextSecondary)
                            .multilineTextAlignment(.center)
                    }

                    // Form card
                    VStack(spacing: 16) {
                        if let error = errorMessage {
                            HStack(spacing: 8) {
                                Image(systemName: "exclamationmark.triangle.fill")
                                    .foregroundStyle(Color.clError)
                                Text(error)
                                    .font(.caption)
                                    .foregroundStyle(Color.clError)
                                Spacer()
                            }
                            .padding(12)
                            .background(Color.clError.opacity(0.1))
                            .clipShape(RoundedRectangle(cornerRadius: 10))
                        }

                        if let success = successMessage {
                            HStack(spacing: 8) {
                                Image(systemName: "checkmark.circle.fill")
                                    .foregroundStyle(Color.clGreen)
                                Text(success)
                                    .font(.caption)
                                    .foregroundStyle(Color.clGreen)
                                Spacer()
                            }
                            .padding(12)
                            .background(Color.clGreen.opacity(0.1))
                            .clipShape(RoundedRectangle(cornerRadius: 10))
                        }

                        VStack(alignment: .leading, spacing: 6) {
                            Text("Email")
                                .font(.caption)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextSecondary)

                            TextField("", text: $email, prompt: Text("Enter your email").foregroundStyle(Color.clTextTertiary))
                                .textFieldStyle(.plain)
                                .padding(12)
                                .background(Color.clBackground)
                                .foregroundStyle(Color.clTextPrimary)
                                .clipShape(RoundedRectangle(cornerRadius: 12))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 12)
                                        .stroke(Color.clNavy500.opacity(0.5), lineWidth: 1)
                                )
                                .textContentType(.emailAddress)
                                .keyboardType(.emailAddress)
                                .autocorrectionDisabled()
                                .textInputAutocapitalization(.never)
                        }

                        Button {
                            Task { await sendResetLink() }
                        } label: {
                            Group {
                                if isLoading {
                                    ProgressView().tint(.white)
                                } else {
                                    Text("Send Reset Link")
                                        .fontWeight(.semibold)
                                }
                            }
                            .frame(maxWidth: .infinity)
                            .frame(height: 48)
                            .foregroundStyle(.white)
                            .background(LinearGradient.clPrimaryGradient)
                            .clipShape(RoundedRectangle(cornerRadius: 12))
                        }
                        .disabled(email.trimmingCharacters(in: .whitespaces).isEmpty || isLoading)
                        .opacity(email.trimmingCharacters(in: .whitespaces).isEmpty ? 0.6 : 1.0)
                    }
                    .padding(24)
                    .background(Color.clSurface.opacity(0.8))
                    .clipShape(RoundedRectangle(cornerRadius: 20))
                    .overlay(
                        RoundedRectangle(cornerRadius: 20)
                            .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
                    )

                    Spacer()
                }
                .padding(.horizontal, 24)
            }
        }
        .navigationTitle("Forgot Password")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
    }

    private func sendResetLink() async {
        isLoading = true
        errorMessage = nil
        successMessage = nil

        do {
            try await authManager.forgotPassword(email: email.trimmingCharacters(in: .whitespaces))
            successMessage = "If an account exists with that email, you'll receive a reset link shortly."
            Haptics.success()
        } catch {
            DebugLog.write("forgotPassword FAILED: \(error)", tag: "AUTH")
            errorMessage = "Failed to send reset link. Please try again."
            Haptics.error()
        }

        isLoading = false
    }
}

import SwiftUI

struct RegisterView: View {
    @Environment(AuthManager.self) private var authManager
    @Environment(AppState.self) private var appState

    @State private var viewModel: RegisterViewModel?

    var body: some View {
        ScrollView {
            VStack(spacing: 24) {
                VStack(spacing: 8) {
                    Text("Create Account")
                        .font(.title)
                        .fontWeight(.bold)

                    Text("Start your 14-day free trial")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
                .padding(.top, 20)

                if let error = viewModel?.errorMessage {
                    ErrorBanner(message: error) {
                        viewModel?.errorMessage = nil
                    }
                }

                VStack(spacing: 12) {
                    HStack(spacing: 12) {
                        TextField("First Name", text: Binding(
                            get: { viewModel?.firstName ?? "" },
                            set: { viewModel?.firstName = $0 }
                        ))
                        .textFieldStyle(.roundedBorder)
                        .textContentType(.givenName)

                        TextField("Last Name", text: Binding(
                            get: { viewModel?.lastName ?? "" },
                            set: { viewModel?.lastName = $0 }
                        ))
                        .textFieldStyle(.roundedBorder)
                        .textContentType(.familyName)
                    }

                    TextField("Company Name", text: Binding(
                        get: { viewModel?.companyName ?? "" },
                        set: { viewModel?.companyName = $0 }
                    ))
                    .textFieldStyle(.roundedBorder)
                    .textContentType(.organizationName)

                    TextField("Email", text: Binding(
                        get: { viewModel?.email ?? "" },
                        set: { viewModel?.email = $0 }
                    ))
                    .textFieldStyle(.roundedBorder)
                    .textContentType(.emailAddress)
                    .keyboardType(.emailAddress)
                    .autocorrectionDisabled()
                    .textInputAutocapitalization(.never)

                    SecureField("Password (8+ characters)", text: Binding(
                        get: { viewModel?.password ?? "" },
                        set: { viewModel?.password = $0 }
                    ))
                    .textFieldStyle(.roundedBorder)
                    .textContentType(.newPassword)

                    SecureField("Confirm Password", text: Binding(
                        get: { viewModel?.confirmPassword ?? "" },
                        set: { viewModel?.confirmPassword = $0 }
                    ))
                    .textFieldStyle(.roundedBorder)
                    .textContentType(.newPassword)

                    if let passwordError = viewModel?.passwordError {
                        Text(passwordError)
                            .font(.caption)
                            .foregroundStyle(Color.clError)
                    }
                }
                .padding(.horizontal)

                // BAA Toggle
                Toggle(isOn: Binding(
                    get: { viewModel?.baaAccepted ?? false },
                    set: { viewModel?.baaAccepted = $0 }
                )) {
                    Text("I accept the Business Associate Agreement (BAA)")
                        .font(.caption)
                }
                .padding(.horizontal)

                Button {
                    Task { await viewModel?.register() }
                } label: {
                    Group {
                        if viewModel?.isLoading == true {
                            ProgressView()
                                .tint(.white)
                        } else {
                            Text("Create Account")
                                .fontWeight(.semibold)
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 44)
                }
                .buttonStyle(.borderedProminent)
                .tint(.clPrimary)
                .disabled(viewModel?.isFormValid != true || viewModel?.isLoading == true)
                .padding(.horizontal)
            }
            .padding(.bottom, 40)
        }
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: Binding(
            get: { viewModel?.showVerification == true },
            set: { if !$0 { viewModel?.showVerification = false } }
        )) {
            EmailVerificationView(email: viewModel?.email ?? "")
        }
        .onAppear {
            if viewModel == nil {
                viewModel = RegisterViewModel(authManager: authManager, appState: appState)
            }
        }
    }
}

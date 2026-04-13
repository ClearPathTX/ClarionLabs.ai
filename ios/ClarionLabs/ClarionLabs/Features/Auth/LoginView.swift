import SwiftUI

struct LoginView: View {
    @Environment(AuthManager.self) private var authManager
    @Environment(APIClient.self) private var apiClient
    @Environment(AppState.self) private var appState

    @State private var viewModel: LoginViewModel?
    @State private var showRegister = false
    @State private var logoScale: CGFloat = 0.5
    @State private var logoOpacity: Double = 0
    @State private var formOpacity: Double = 0

    var body: some View {
        NavigationStack {
            ZStack {
                // Dark background
                Color.clBackground
                    .ignoresSafeArea()

                // Subtle glow orbs
                backgroundGlowOrbs

                ScrollView(showsIndicators: false) {
                    VStack(spacing: 36) {
                        Spacer().frame(height: 40)

                        // Logo & Branding
                        logoSection

                        // Login Card
                        loginCard

                        // Register CTA
                        registerSection

                        Spacer().frame(height: 40)
                    }
                    .padding(.horizontal, 24)
                }
            }
            .navigationDestination(isPresented: $showRegister) {
                RegisterView()
            }
            .sheet(isPresented: Binding(
                get: { viewModel?.needsEmailVerification == true },
                set: { if !$0 { viewModel?.needsEmailVerification = false } }
            )) {
                EmailVerificationView(email: viewModel?.verificationEmail ?? "")
            }
        }
        .onAppear {
            if viewModel == nil {
                viewModel = LoginViewModel(authManager: authManager, appState: appState, apiClient: apiClient)
            }
            withAnimation(.easeOut(duration: 0.8)) {
                logoScale = 1.0
                logoOpacity = 1.0
            }
            withAnimation(.easeOut(duration: 0.8).delay(0.3)) {
                formOpacity = 1.0
            }
        }
    }

    // MARK: - Background Glow Orbs

    private var backgroundGlowOrbs: some View {
        ZStack {
            // Top-left cyan glow
            Circle()
                .fill(Color.clCyan.opacity(0.08))
                .frame(width: 300, height: 300)
                .blur(radius: 80)
                .offset(x: -100, y: -200)

            // Bottom-right blue glow
            Circle()
                .fill(Color.clPrimary.opacity(0.08))
                .frame(width: 350, height: 350)
                .blur(radius: 80)
                .offset(x: 100, y: 300)
        }
        .ignoresSafeArea()
    }

    // MARK: - Logo Section

    private var logoSection: some View {
        VStack(spacing: 16) {
            // Logo with glow
            Image("AppLogo")
                .resizable()
                .scaledToFit()
                .frame(height: 80)
                .shadow(color: Color.clCyan.opacity(0.6), radius: 20)
                .scaleEffect(logoScale)
                .opacity(logoOpacity)

            // Title with gradient
            Text("ClarionLabs.AI")
                .font(.largeTitle.weight(.bold))
                .foregroundStyle(LinearGradient.clPrimaryGradient)

            // Tagline
            HStack(spacing: 6) {
                Image(systemName: "sparkles")
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
                Text("Next-Gen Marketing Intelligence")
                    .font(.subheadline)
                    .fontWeight(.medium)
                Image(systemName: "sparkles")
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
            }
            .foregroundStyle(Color.clTextSecondary)
        }
    }

    // MARK: - Login Card

    private var loginCard: some View {
        VStack(spacing: 20) {
            if let error = viewModel?.errorMessage {
                ErrorBanner(message: error) {
                    viewModel?.errorMessage = nil
                }
            }

            // Email field
            VStack(alignment: .leading, spacing: 6) {
                Text("Email")
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextSecondary)

                TextField("", text: Binding(
                    get: { viewModel?.email ?? "" },
                    set: { viewModel?.email = $0 }
                ), prompt: Text("Enter your email").foregroundStyle(Color.clTextTertiary))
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

            // Password field
            VStack(alignment: .leading, spacing: 6) {
                Text("Password")
                    .font(.caption)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextSecondary)

                SecureField("", text: Binding(
                    get: { viewModel?.password ?? "" },
                    set: { viewModel?.password = $0 }
                ), prompt: Text("Enter your password").foregroundStyle(Color.clTextTertiary))
                .textFieldStyle(.plain)
                .padding(12)
                .background(Color.clBackground)
                .foregroundStyle(Color.clTextPrimary)
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .overlay(
                    RoundedRectangle(cornerRadius: 12)
                        .stroke(Color.clNavy500.opacity(0.5), lineWidth: 1)
                )
                .textContentType(.password)
            }

            // Forgot password
            HStack {
                Spacer()
                NavigationLink("Forgot Password?") {
                    ForgotPasswordView()
                }
                .font(.caption)
                .foregroundStyle(Color.clCyan)
            }

            // Sign In button with gradient
            Button {
                Task { await viewModel?.login() }
            } label: {
                Group {
                    if viewModel?.isLoading == true {
                        ProgressView()
                            .tint(.white)
                    } else {
                        HStack(spacing: 8) {
                            Image(systemName: "lock.open.fill")
                                .font(.subheadline)
                            Text("Access Platform")
                                .fontWeight(.semibold)
                        }
                    }
                }
                .frame(maxWidth: .infinity)
                .frame(height: 48)
                .foregroundStyle(.white)
                .background(LinearGradient.clPrimaryGradient)
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .shadow(color: Color.clCyan.opacity(0.4), radius: 15)
            }
            .disabled(viewModel?.isFormValid != true || viewModel?.isLoading == true)
            .opacity(viewModel?.isFormValid == true ? 1.0 : 0.6)
        }
        .padding(24)
        .background(Color.clSurface.opacity(0.8))
        .clipShape(RoundedRectangle(cornerRadius: 20))
        .overlay(
            RoundedRectangle(cornerRadius: 20)
                .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
        )
        .shadow(color: Color.clPrimary.opacity(0.15), radius: 20)
        .opacity(formOpacity)
    }

    // MARK: - Register Section

    private var registerSection: some View {
        VStack(spacing: 12) {
            // Divider with "or"
            HStack {
                Rectangle()
                    .fill(LinearGradient(colors: [.clear, Color.clNavy400], startPoint: .leading, endPoint: .trailing))
                    .frame(height: 1)
                Text("or")
                    .font(.caption)
                    .foregroundStyle(Color.clTextTertiary)
                Rectangle()
                    .fill(LinearGradient(colors: [Color.clNavy400, .clear], startPoint: .leading, endPoint: .trailing))
                    .frame(height: 1)
            }

            Button {
                showRegister = true
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "person.badge.plus")
                    Text("Create Account")
                        .fontWeight(.semibold)
                }
                .frame(maxWidth: .infinity)
                .frame(height: 48)
                .foregroundStyle(Color.clTextPrimary)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .overlay(
                    RoundedRectangle(cornerRadius: 12)
                        .stroke(Color.clNavy500.opacity(0.5), lineWidth: 1)
                )
            }

            Button {
                Task { await viewModel?.demoLogin() }
                Haptics.light()
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "flask")
                    Text("Try Interactive Demo")
                        .fontWeight(.semibold)
                }
                .frame(maxWidth: .infinity)
                .frame(height: 44)
                .foregroundStyle(Color.clCyan)
                .background(Color.clCyan.opacity(0.1))
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .overlay(
                    RoundedRectangle(cornerRadius: 12)
                        .stroke(Color.clCyan.opacity(0.3), lineWidth: 1)
                )
            }
            .disabled(viewModel?.isLoading == true)

            Text("No sign up required")
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)
        }
        .opacity(formOpacity)
    }
}

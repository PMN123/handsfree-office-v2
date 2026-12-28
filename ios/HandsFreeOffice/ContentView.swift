import AVFAudio
import SwiftUI

struct ContentView: View {
    @State private var streamer = MotionSpeechStreamer()
    @State private var panel: Panel?
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.dynamicTypeSize) private var typeSize

    private enum Panel: String, Identifiable {
        case guide, diagnostics
        var id: String { rawValue }
    }

    var body: some View {
        VStack(spacing: 0) {
            header
                .padding(.horizontal, 20)
                .padding(.vertical, 8)
            ScrollView {
                if streamer.connection.paired {
                    Controls(streamer: streamer)
                } else if case .verifying(let candidate) = streamer.connection {
                    ComputerVerification(streamer: streamer, candidate: candidate)
                        .id(candidate.attempt)
                } else {
                    PairingForm(streamer: streamer)
                }
            }
            .scrollDismissesKeyboard(.interactively)
            .id(streamer.connection.paired)
            if streamer.connection.paired {
                Button(action: streamer.stopAll) {
                    Label(streamer.stoppingAll ? "Stopping…" : "Stop all", systemImage: "stop.circle.fill")
                }
                .buttonStyle(ActionStyle(fill: .white, text: Color.alertInk, border: Color.alertInk.opacity(0.55)))
                .disabled(streamer.stoppingAll)
                .accessibilityHint("Stops all input and cancels pending email confirmation. Keeps the connection.")
                .padding(.horizontal, 20)
                .padding(.vertical, 8)
            }
        }
        .environment(streamer)
        .frame(maxWidth: 560)
        .frame(maxWidth: .infinity)
        .background(Color.paper)
        .foregroundStyle(Color.ink)
        .tint(Color.sea)
        .preferredColorScheme(.light)
        .sheet(item: $panel) { panel in
            NavigationStack {
                Group {
                    switch panel {
                    case .guide: Guide()
                    case .diagnostics: Diagnostics(streamer: streamer)
                    }
                }
                .navigationTitle(panel == .guide ? "Guide" : "Diagnostics")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    if streamer.connection.paired {
                        ToolbarItem(placement: .cancellationAction) {
                            Button("Stop all", action: streamer.stopAll)
                                .foregroundStyle(Color.alertInk)
                                .disabled(streamer.stoppingAll)
                        }
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button("Done") { self.panel = nil }
                    }
                }
            }
            .tint(Color.sea)
            .presentationDetents([.medium, .large])
            .presentationDragIndicator(.visible)
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { streamer.disconnect() }
        }
        .onReceive(NotificationCenter.default.publisher(for: AVAudioSession.interruptionNotification)) { note in
            if let raw = note.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt,
               raw == AVAudioSession.InterruptionType.began.rawValue, streamer.voice.active {
                streamer.toggleVoice()
            }
        }
        .onChange(of: panel) { _, _ in streamer.buttonTouched() }
        .onChange(of: keepAwake) { _, active in
            UIApplication.shared.isIdleTimerDisabled = active
        }
        .onChange(of: streamer.warning) { _, message in
            if let message { AccessibilityNotification.Announcement(message).post() }
        }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            streamer.disconnect()
        }
    }

    private var keepAwake: Bool {
        scenePhase == .active && (streamer.isMotionActive || streamer.camera == .on || streamer.voice.active)
    }

    private var header: some View {
        let layout = typeSize >= .xxxLarge ? AnyLayout(VStackLayout(alignment: .leading, spacing: 0))
                                                  : AnyLayout(HStackLayout(spacing: 0))
        return layout {
            HStack(spacing: 10) {
                Emblem()
                VStack(alignment: .leading, spacing: 1) {
                    Text("HandsFree")
                        .font(.title2.bold())
                        .tracking(-0.7)
                        .lineLimit(1)
                        .minimumScaleFactor(0.76)
                        .accessibilityAddTraits(.isHeader)
                    HStack(spacing: 6) {
                        Circle()
                            .fill(streamer.connection.paired ? Color.sea : Color.muted)
                            .frame(width: 7, height: 7)
                            .accessibilityHidden(true)
                        Text(streamer.connection.status)
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(streamer.connection.paired ? Color.sea : Color.muted)
                    }
                }
            }
            .layoutPriority(1)
            HStack(spacing: 2) {
                Spacer(minLength: 4)
                Button { panel = .guide } label: {
                    Image(systemName: "book")
                        .frame(width: 46, height: 46)
                        .contentShape(Rectangle())
                }
                .accessibilityLabel("Guide")
                Button { panel = .diagnostics } label: {
                    Image(systemName: "waveform.path.ecg")
                        .frame(width: 46, height: 46)
                        .contentShape(Rectangle())
                }
                .accessibilityLabel("Diagnostics")
            }
            .font(.title3.weight(.medium))
            .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        }
    }
}

private struct PairingForm: View {
    let streamer: MotionSpeechStreamer
    @State private var host = ""
    @State private var code = ""
    @FocusState private var field: Field?
    @Environment(\.scenePhase) private var scenePhase

    private enum Field { case host, code }

    private var trying: Bool {
        switch streamer.connection {
        case .inspecting, .connecting, .pairing, .retrying: true
        default: false
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            if field == nil {
                PairingIllustration().padding(.vertical, 10)
                Text("Connect to your computer")
                    .font(.largeTitle.weight(.bold))
                    .tracking(-1)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Text("Start HandsFree on your computer. Enter the address and code it shows.")
                    .foregroundStyle(Color.muted)
                    .multilineTextAlignment(.center)
                    .padding(.top, 10)
                    .padding(.bottom, 23)
            }

            VStack(alignment: .leading, spacing: 18) {
                VStack(alignment: .leading, spacing: 7) {
                    Text("Computer IP").font(.headline).accessibilityHidden(true)
                    HStack(spacing: 12) {
                        Image(systemName: "desktopcomputer").foregroundStyle(Color.sea)
                        TextField("192.168.1.20", text: $host)
                            .accessibilityLabel("Computer IP")
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.numbersAndPunctuation)
                            .focused($field, equals: .host)
                            .submitLabel(.next)
                            .onSubmit { field = .code }
                    }
                    .inputStyle(focused: field == .host)
                }
                VStack(alignment: .leading, spacing: 7) {
                    Text("Pairing code").font(.headline).accessibilityHidden(true)
                    HStack(spacing: 12) {
                        Image(systemName: "lock").foregroundStyle(Color.sea)
                        SecureField("6 digits", text: $code)
                            .accessibilityLabel("Pairing code")
                            .textContentType(.oneTimeCode)
                            .keyboardType(.asciiCapableNumberPad)
                            .focused($field, equals: .code)
                            .onChange(of: code) { _, value in
                                if Endpoint.isPairingCode(value) { field = nil }
                            }
                    }
                    .inputStyle(focused: field == .code)
                }
            }
            .disabled(trying)
            .padding(.top, field == nil ? 0 : 20)

            if case .failed(let problem) = streamer.connection {
                Notice(message: problem.message)
            } else if case .retrying(let seconds) = streamer.connection {
                Notice(message: "Can’t reach the computer. Check Wi-Fi and Local Network access. Retrying in \(seconds.formatted()) s.")
            } else if let warning = streamer.warning {
                Notice(message: warning)
            }
            if trying {
                Button {
                    streamer.disconnect()
                    code = ""
                } label: {
                    HStack {
                        ProgressView().tint(Color.sea)
                        Text("Cancel")
                    }
                }
                .buttonStyle(ActionStyle(fill: .white, text: Color.sea, border: Color.sea))
                .padding(.top, 22)
            } else {
                Button {
                    field = nil
                    streamer.connect(host: host, code: code)
                } label: {
                    HStack(spacing: 10) {
                        Text("Connect")
                        Image(systemName: "arrow.right")
                    }
                    .frame(minHeight: 36)
                }
                .buttonStyle(ActionStyle(fill: Color.sea, text: .white))
                .padding(.top, 22)
            }
            Label("Use the same Wi-Fi. Check the Computer ID before sharing your code.", systemImage: "lock.shield")
                .font(.footnote)
                .foregroundStyle(Color.muted)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 8)
                .padding(.top, 18)
        }
        .padding(.horizontal, 24)
        .padding(.bottom, 24)
        .onAppear { host = streamer.host }
        .onChange(of: streamer.connection) { _, state in
            if case .failed(let issue) = state {
                AccessibilityNotification.Announcement(issue.message).post()
                if issue != .invalidAddress { code = "" }
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { code = "" }
        }
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button(field == .host ? "Next" : "Done") { field = field == .host ? .code : nil }
            }
        }
    }
}

private extension View {
    func inputStyle(focused: Bool) -> some View {
        self.font(.title3.monospacedDigit())
            .padding(.horizontal, 17)
            .padding(.vertical, 10)
            .frame(minHeight: 56)
            .background(.white, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(focused ? Color.sea : Color.rule, lineWidth: focused ? 2 : 1.2))
    }
}

struct Notice: View {
    let message: String

    var body: some View {
        Label(message, systemImage: "exclamationmark.circle")
            .font(.subheadline.weight(.medium))
            .foregroundStyle(Color.alertInk)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 12)
            .accessibilityElement(children: .combine)
    }
}

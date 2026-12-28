import AVFAudio
import Foundation
import Observation
import Speech

/// One deliberate Listen action captures one utterance. Canceling or losing
/// the session invalidates callbacks, even if a permissions sheet is still up.
@MainActor @Observable
final class SpeechCapture {
    enum Status { case idle, requesting, listening }

    private(set) var status = Status.idle
    var active: Bool { status != .idle }

    @ObservationIgnored private lazy var recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let engine = AVAudioEngine()
    private let audioSession = AVAudioSession.sharedInstance()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var recognition: SFSpeechRecognitionTask?
    private var token: UUID?
    private var partial: Task<Void, Never>?
    private var deadline: Task<Void, Never>?
    private var lastHeard = ""
    private var audioActive = false
    private var hasTap = false
    private var awaitingFinal = false
    var onCommand: ((String) -> Void)?
    var onProblem: ((String) -> Void)?

    func listen() {
        guard !active else { return }
        let id = UUID()
        token = id
        status = .requesting
        Task { [weak self] in
            let authorized = await Self.authorizeSpeech()
            guard let self, self.token == id else { return }
            guard authorized else {
                self.fail("Allow Speech Recognition for HandsFree in Settings.")
                return
            }
            let granted = await AVAudioApplication.requestRecordPermission()
            guard self.token == id else { return }
            guard granted else {
                self.fail("Allow Microphone access for HandsFree in Settings.")
                return
            }
            self.begin(id: id)
        }
    }

    // Speech authorization can call back on any queue, regardless of the
    // recognizer's own callback queue. Only resume the continuation here.
    private nonisolated static func authorizeSpeech() async -> Bool {
        await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { result in
                continuation.resume(returning: result == .authorized)
            }
        }
    }

    private func begin(id: UUID) {
        guard let recognizer, recognizer.isAvailable else {
            fail("Speech recognition is unavailable. Check Siri and Dictation settings.")
            return
        }
        do {
            try audioSession.setCategory(.record, mode: .measurement)
            try audioSession.setActive(true)
            audioActive = true
            let input = engine.inputNode
            let format = input.outputFormat(forBus: 0)
            guard format.channelCount > 0, format.sampleRate > 0 else {
                fail("No microphone input. Check your audio device.")
                return
            }

            let request = SFSpeechAudioBufferRecognitionRequest()
            self.request = request
            request.shouldReportPartialResults = true
            request.requiresOnDeviceRecognition = recognizer.supportsOnDeviceRecognition
            request.contextualStrings = ["Gmail", "new tab", "Google Slides", "next slide", "confirm send"]
            Self.installTap(input, format: format, request: request)
            hasTap = true
            engine.prepare()
            try engine.start()
            status = .listening
            recognition = recognizer.recognitionTask(with: request) { [weak self] result, error in
                let text = result?.bestTranscription.formattedString
                let final = result?.isFinal == true
                Task { @MainActor in
                    guard let self, self.token == id else { return }
                    if let text, final { self.finish(text) }
                    else if error != nil { self.fail("Voice stopped. Tap Listen to try again.") }
                    else if let text { self.schedulePartial(text, id: id) }
                }
            }
            deadline = Task { [weak self] in
                try? await Task.sleep(for: .seconds(20))
                if !Task.isCancelled, self?.token == id {
                    self?.fail("Listening timed out. Tap Listen to try again.")
                }
            }
        } catch {
            fail("Couldn’t start the microphone. Check your audio device and permissions.")
        }
    }

    // AVAudioEngine calls the tap on its audio thread. Never capture actor-
    // isolated UI state or an old session's replacement recognition request.
    private nonisolated static func installTap(_ input: AVAudioInputNode, format: AVAudioFormat,
                                               request: SFSpeechAudioBufferRecognitionRequest) {
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
            request.append(buffer)
        }
    }

    private func schedulePartial(_ text: String, id: UUID) {
        guard !awaitingFinal, text != lastHeard else { return }
        lastHeard = text
        partial?.cancel()
        partial = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(1300))
            guard !Task.isCancelled, let self, self.token == id else { return }
            if SessionPolicy.needsFinalSpeech(text) {
                // Ask for a final transcription. A tentative hypothesis can
                // never confirm an email, even after a long pause.
                self.awaitingFinal = true
                self.endAudio()
            } else { self.finish(text) }
        }
    }

    private func finish(_ text: String) {
        let command = text.trimmingCharacters(in: .whitespacesAndNewlines)
        stop()
        if command.isEmpty { onProblem?("No speech detected. Tap Listen to try again.") }
        else { onCommand?(command) }
    }

    private func fail(_ message: String) {
        stop()
        onProblem?(message)
    }

    private func endAudio() {
        if engine.isRunning { engine.stop() }
        if hasTap {
            engine.inputNode.removeTap(onBus: 0)
            hasTap = false
        }
        request?.endAudio()
    }

    func stop() {
        token = nil
        partial?.cancel()
        partial = nil
        deadline?.cancel()
        deadline = nil
        if !awaitingFinal { endAudio() }
        awaitingFinal = false
        request = nil
        recognition?.cancel()
        recognition = nil
        if audioActive {
            try? audioSession.setActive(false, options: .notifyOthersOnDeactivation)
            audioActive = false
        }
        lastHeard = ""
        status = .idle
    }
}

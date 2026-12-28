import CoreMotion
import Foundation
import Observation

@MainActor @Observable
final class MotionSpeechStreamer {
    private(set) var connection = LinkState.offline
    private var cameraSession = CameraSession()
    var camera: CameraState { cameraSession.state }
    var gestureSettings: GestureSettings? { cameraSession.settings }
    var cameraDetail: String { connection.cameraLabel(camera, settings: gestureSettings) }
    private(set) var isMotionActive = false
    private(set) var stoppingAll = false
    private(set) var pose = Pose.zero
    private(set) var taps = 0
    private(set) var activity = "Ready"
    private(set) var lastResult = "No actions yet"
    private(set) var warning: String?
    private(set) var host = UserDefaults.standard.string(forKey: "computerHost") ?? ""

    let voice = SpeechCapture()
    private let link = DesktopLink()
    private let motion = CMMotionManager()
    private var motionRun: UUID?
    @ObservationIgnored private var filter = MotionFilter()
    @ObservationIgnored private var lastDisplay: TimeInterval = 0
    private var responseTimeout: Task<Void, Never>?
    private var motionTimeout: Task<Void, Never>?
    private var confirmationTimeout: Task<Void, Never>?
    private static let confirmationPrompt = "Say “confirm send” within 12 seconds. Tap Listen again to speak."
    private var ready: Bool { connection.paired && !stoppingAll }

    init() {
        link.onState = { [weak self] state in self?.updateConnection(state) }
        link.onResult = { [weak self] result in self?.accept(result) }
        voice.onCommand = { [weak self] command in
            guard let self, self.ready else { return }
            self.clearConfirmation()
            self.activity = "Command sent"
            self.link.send(.command(command))
        }
        voice.onProblem = { [weak self] message in self?.warning = message }
    }

    func connect(host: String, code: String) {
        self.host = host.trimmingCharacters(in: .whitespacesAndNewlines)
        link.connect(host: self.host, code: code)
    }

    func confirm(_ candidate: ComputerIdentity) {
        link.confirm(candidate)
    }

    func cancel(_ candidate: ComputerIdentity) {
        guard connection == .verifying(candidate) else { return }
        link.disconnect()
    }

    func disconnect() {
        link.disconnect()
    }

    private func updateConnection(_ state: LinkState) {
        connection = state
        clearConfirmation()
        warning = nil
        if state.paired {
            UserDefaults.standard.set(host, forKey: "computerHost")
            activity = "Connected. Controls are off."
            lastResult = "hello_ack"
            taps = 0
        } else {
            voice.stop()
            stopMotion()
            responseTimeout?.cancel()
            stoppingAll = false
            cameraSession = CameraSession()
            activity = "Controls are off"
            lastResult = "No actions yet"
        }
    }

    private func clearConfirmation() {
        confirmationTimeout?.cancel()
        confirmationTimeout = nil
        if warning == Self.confirmationPrompt { warning = nil }
    }

    private func accept(_ frame: ServerFrame) {
        guard frame.isCurrent(motionActive: isMotionActive, camera: camera),
              cameraSession.accept(frame) else { return }
        if frame.cancelsConfirmation { clearConfirmation() }
        if frame.result == "inputs_stopped" { stoppingAll = false }
        if !camera.pending { responseTimeout?.cancel() }
        let result = frame.result ?? frame.error ?? "unknown_result"
        lastResult = String(result.prefix(70))
        if result == "say_confirm_send" {
            clearConfirmation()
            warning = Self.confirmationPrompt
            activity = "Waiting for confirmation"
            confirmationTimeout = Task { [weak self] in
                try? await Task.sleep(for: .seconds(12))
                guard !Task.isCancelled, let self else { return }
                self.clearConfirmation()
                if self.activity == "Waiting for confirmation" { self.activity = "Confirmation expired" }
            }
        } else if result == "nothing_to_confirm" {
            warning = "No email is waiting for confirmation. Nothing was sent."
            activity = "Nothing to confirm"
        } else if result == "gestures_unavailable" || frame.error == "camera_unavailable" {
            warning = connection.cameraFailure
            activity = connection.isReplay ? "Video replay unavailable" : "Computer camera unavailable"
        } else if frame.error == "input_busy" {
            warning = "The computer is busy. Wait a moment and try again, or tap Stop all."
        } else if !frame.ok {
            if isMotionActive && (frame.error == "action_failed" || frame.error == "invalid_gesture") {
                stopMotion()
            }
            warning = frame.error == "action_failed"
                ? "Action failed. Check input permissions on the computer."
                : "Command failed. " + Self.readable(frame.error ?? "try_again")
        } else if result == "gestures_on" || result == "gestures_off" {
            activity = connection.cameraLabel(camera)
        } else {
            activity = Self.readable(result)
        }
    }

    private static func readable(_ result: String) -> String {
        switch result {
        case "inputs_stopped": return "All controls stopped"
        case "click_ok": return "Click"
        case "click_ignored": return "Click too soon"
        case "motion_started": return "Motion centered"
        case "history_back": return "Back"
        case "history_forward": return "Forward"
        case "prev_tab": return "Previous tab"
        case "app_switcher_commit": return "App selected"
        case "app_switcher_cancel": return "App switch canceled"
        default:
            let words = result.prefix(70).replacingOccurrences(of: "_", with: " ")
            return words.prefix(1).uppercased() + words.dropFirst()
        }
    }

    func toggleVoice() {
        guard ready else { return }
        warning = nil
        if voice.active {
            voice.stop()
            activity = "Voice stopped"
        } else { voice.listen() }
    }

    func toggleCamera() {
        guard ready, camera != .stopping else { return }
        warning = nil
        setCamera(enabled: camera == .off)
    }

    private func setCamera(enabled: Bool) {
        cameraSession.state = enabled ? .starting : .stopping
        link.send(.camera(enabled))
        expectResponse()
    }

    private func expectResponse() {
        responseTimeout?.cancel()
        responseTimeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(15))
            guard !Task.isCancelled, let self, self.camera.pending || self.stoppingAll else { return }
            // Never report a remote stop until the computer has confirmed it.
            self.disconnect()
            self.warning = "The computer didn’t respond. Disconnected for safety."
        }
    }

    func stopAll() {
        guard ready else { return }
        clearConfirmation()
        stopMotion()
        voice.stop()
        if camera != .off { cameraSession.state = .stopping }
        stoppingAll = true
        warning = nil
        activity = "Stopping controls…"
        link.send(.stopAll)
        expectResponse()
    }

    func buttonTouched() {
        guard isMotionActive else { return }
        filter.buttonTouched(at: ProcessInfo.processInfo.systemUptime)
    }

    func click() {
        guard ready else { return }
        taps += 1
        link.send(.tap)
    }

    func toggleMotion() {
        guard ready else { return }
        warning = nil
        if isMotionActive {
            stopMotion()
            activity = "Motion stopped"
            return
        }
        guard motion.isDeviceMotionAvailable else {
            warning = "Motion needs an iPhone with motion sensors. Click still works."
            return
        }

        let id = UUID()
        motionRun = id
        isMotionActive = true
        recenter()
        motion.deviceMotionUpdateInterval = 1.0 / 60
        motion.startDeviceMotionUpdates(using: .xArbitraryZVertical, to: .main) { [weak self] data, error in
            guard let self, self.motionRun == id else { return }
            guard let data, error == nil else {
                self.stopMotion()
                self.warning = "Can’t read motion. Check Motion & Fitness in Settings."
                return
            }
            self.processGyro(data)
        }
    }

    func recenter() {
        guard isMotionActive, ready, let id = motionRun else { return }
        filter.recenter(at: ProcessInfo.processInfo.systemUptime)
        pose = .zero
        lastDisplay = 0
        link.send(.motionStarted)
        motionTimeout?.cancel()
        motionTimeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(4))
            guard !Task.isCancelled, let self, self.motionRun == id else { return }
            self.stopMotion()
            self.warning = "No motion readings. Check Motion & Fitness in Settings."
        }
    }

    private func stopMotion() {
        motionTimeout?.cancel()
        motionTimeout = nil
        if motionRun != nil { motion.stopDeviceMotionUpdates() }
        motionRun = nil
        isMotionActive = false
        pose = .zero
    }

    private func processGyro(_ data: CMDeviceMotion) {
        let a = data.userAcceleration
        guard ProcessInfo.processInfo.systemUptime - data.timestamp < 0.15,
              let (next, tapped) = filter.sample(roll: data.attitude.roll,
                                                pitch: data.attitude.pitch,
                                                acceleration: sqrt(a.x*a.x + a.y*a.y + a.z*a.z),
                                                time: data.timestamp) else { return }
        motionTimeout?.cancel()
        motionTimeout = nil
        link.send(.tilt(next))
        if tapped { click() }
        if data.timestamp - lastDisplay >= 1.0 / 30 {
            lastDisplay = data.timestamp
            pose = next
        }
    }
}

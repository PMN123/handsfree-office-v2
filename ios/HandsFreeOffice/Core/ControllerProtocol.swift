import Foundation

/// A bare, canonical IPv4 address prevents URLs, alternate ports and user info from
/// being interpreted as part of the pairing destination. Loopback is for simulation.
struct Endpoint: Equatable, Sendable {
    let host: String
    let url: URL

    init?(_ input: String) {
        let host = input.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = host.split(separator: ".", omittingEmptySubsequences: false)
        let octets = parts.compactMap { UInt8($0) }
        guard parts.count == 4, octets.count == 4,
              octets.map(String.init).joined(separator: ".") == host,
              host == "127.0.0.1" || octets[0] == 10 ||
                (octets[0] == 172 && (16...31).contains(octets[1])) ||
                (octets[0] == 192 && octets[1] == 168),
              let url = URL(string: "wss://\(host):8765/") else { return nil }
        self.host = host
        self.url = url
    }

    static func isPairingCode(_ text: String) -> Bool {
        text.utf8.count == 6 && text.utf8.allSatisfy { (48...57).contains($0) }
    }
}

enum LinkIssue: Error, Equatable {
    case invalidAddress, invalidCode, incompatible, refused, limited, busy, ended
    case unreachable, invalidCertificate, certificateChanged

    var message: String {
        switch self {
        case .unreachable: "Can’t reach the computer securely. Check the server, Wi-Fi and Local Network access."
        case .invalidCertificate: "Couldn’t verify the computer’s certificate. Check its address and both device clocks."
        case .certificateChanged: "Computer ID changed. If you restarted HandsFree, reconnect and check the new ID."
        case .invalidAddress: "Enter your computer’s private IPv4 address, such as 192.168.1.20."
        case .invalidCode: "Enter all six digits of the pairing code."
        case .incompatible: "This computer didn’t identify itself as HandsFree v2. Check its address and update the server."
        case .refused: "The code didn’t match. Check the six digits on your computer."
        case .limited: "Too many attempts. Wait a moment before trying the current code."
        case .busy: "Another controller is connected. Disconnect it first."
        case .ended: "Session ended by your computer. Enter its current code to reconnect."
        }
    }
}

enum LinkState: Equatable {
    case offline
    case inspecting
    case verifying(ComputerIdentity)
    case connecting
    case pairing
    case connected(preview: Bool, replay: Bool = false)
    case retrying(seconds: Double)
    case failed(LinkIssue)

    var paired: Bool {
        if case .connected = self { return true }
        return false
    }

    var isReplay: Bool {
        self == .connected(preview: true, replay: true)
    }

    var controlSummary: String {
        switch self {
        case .connected(preview: true, _):
            isReplay ? "Simulated input · Video replay" : "Simulated input · Real camera"
        case .connected(preview: false, _): "Live computer control"
        default: status
        }
    }

    func cameraLabel(_ state: CameraState, settings: GestureSettings? = nil) -> String {
        switch state {
        case .off: isReplay ? "Video replay off" : "Computer camera off"
        case .starting: isReplay ? "Starting video replay…" : "Starting camera…"
        case .on:
            [isReplay ? "Video replay on" : "Computer camera on", settings?.status]
                .compactMap { $0 }.joined(separator: " · ")
        case .stopping: isReplay ? "Stopping video replay…" : "Stopping camera…"
        }
    }

    var cameraFailure: String {
        isReplay
            ? "Can’t play the video. Check the replay file on your computer."
            : "Can’t use the computer camera. Check its connection, permissions and setup."
    }

    var status: String {
        switch self {
        case .offline, .failed: "Offline"
        case .inspecting: "Checking"
        case .verifying: "Verify ID"
        case .connecting: "Connecting"
        case .pairing: "Pairing"
        case .connected(let preview, _): preview ? "Preview" : "Live"
        case .retrying: "Retrying"
        }
    }
}

enum SessionPolicy {
    static func ended(code: Int, reason: Data?) -> Bool {
        code == 1008 || (code == 1000 && reason == Data("session_ended".utf8))
    }

    static func needsFinalSpeech(_ text: String) -> Bool {
        let punctuation = CharacterSet.whitespacesAndNewlines.union(.punctuationCharacters)
        return text.lowercased().trimmingCharacters(in: punctuation) == "confirm send"
    }
}

struct RetrySchedule {
    private var seconds: Double = 0.5
    mutating func next() -> Double {
        defer { seconds = min(seconds * 2, 6) }
        return seconds
    }
}

struct ServerFrame: Decodable, Sendable {
    let ok: Bool
    let type: String?
    let from: String?
    let `protocol`: Int?
    let pairing_required: Bool?
    let preview: Bool?
    let mock_camera: Bool?
    let require_fist: Bool?
    let point_scroll: Bool?
    let enabled_count: Int?
    let result: String?
    let error: String?

    // DesktopActions.gesture clears a pending email, but a motion packet
    // or an ignored duplicate tap does not.
    var cancelsConfirmation: Bool {
        type == "camera_action" || result == "click_ok" || result == "inputs_stopped" ||
            result == "nothing_to_confirm"
    }

    /// A delayed start ACK describes a past request, not the current input.
    /// Do not replace “Motion stopped” or “All controls stopped” with it.
    func isCurrent(motionActive: Bool, camera: CameraState) -> Bool {
        if result == "motion_started" { return motionActive }
        if type == "camera_action" { return camera == .on }
        return true
    }

    var terminalIssue: LinkIssue? {
        guard !ok else { return nil }
        switch error {
        case "pairing_failed": return .refused
        case "pairing_limited": return .limited
        case "controller_busy": return .busy
        case "disconnected": return .ended
        default: return nil
        }
    }

    init(_ message: String) throws {
        self = try JSONDecoder().decode(Self.self, from: Data(message.utf8))
        if let enabled_count, !(0...GestureSettings.total).contains(enabled_count) {
            throw LinkIssue.incompatible
        }
    }
}

struct Pairing {
    private var expectedPreview: Bool?

    /// Validate the complete greeting before disclosing the code. The server
    /// cannot silently switch from a preview to live control in the reply.
    mutating func receive(_ frame: ServerFrame) throws -> LinkState {
        guard frame.ok else { throw frame.terminalIssue ?? .incompatible }
        guard frame.protocol == 2, let preview = frame.preview else { throw LinkIssue.incompatible }
        if let expectedPreview {
            let replay = frame.mock_camera ?? false
            guard frame.type == "hello_ack", preview == expectedPreview, preview || !replay else {
                throw LinkIssue.incompatible
            }
            return .connected(preview: preview, replay: replay)
        }
        guard frame.type == "hello", frame.from == "server",
              frame.pairing_required == true else { throw LinkIssue.incompatible }
        expectedPreview = preview
        return .pairing
    }
}

struct PhoneFrame: Encodable, Sendable {
    let type: String
    private(set) var kind: String?
    private var code: String?
    private var text: String?
    private var enabled: Bool?
    private var roll_deg: Double?
    private var pitch_deg: Double?
    private var dt: Double?

    static func hello(_ code: String) -> Self { Self(type: "hello", code: code) }
    static func command(_ text: String) -> Self { Self(type: "command", text: text) }
    static func camera(_ enabled: Bool) -> Self {
        Self(type: "gesture", kind: "gestures_toggle", enabled: enabled)
    }
    static let stopAll = Self(type: "gesture", kind: "stop_all")
    static let motionStarted = Self(type: "gesture", kind: "motion_started")
    static let tap = Self(type: "gesture", kind: "tap")
    static func tilt(_ pose: Pose) -> Self {
        Self(type: "gesture", kind: "tilt_angles", roll_deg: pose.roll, pitch_deg: pose.pitch, dt: pose.dt)
    }

    func encoded() throws -> String {
        String(decoding: try JSONEncoder().encode(self), as: UTF8.self)
    }
}

struct GestureSettings: Equatable {
    static let total = 7
    let enabledCount: Int
    let requireFist: Bool
    let pointScroll: Bool

    var status: String? {
        if enabledCount == 0 { return "Tracking only" }
        return requireFist ? "Fist lock" : nil
    }
}

struct CameraSession {
    var state = CameraState.off {
        didSet {
            if state != .on { settings = nil }
        }
    }
    private(set) var settings: GestureSettings?

    /// Capture one snapshot from an accepted start, never a delayed or duplicate reply.
    mutating func accept(_ frame: ServerFrame) -> Bool {
        guard state.accept(frame) else { return false }
        if frame.result == "gestures_on" {
            settings = GestureSettings(enabledCount: frame.enabled_count ?? GestureSettings.total,
                                       requireFist: frame.require_fist ?? false,
                                       pointScroll: frame.point_scroll ?? false)
        }
        return true
    }
}

enum CameraState: Equatable {
    case off, starting, on, stopping

    var pending: Bool { self == .starting || self == .stopping }

    /// Returns false for stale camera replies, leaving the in-flight
    /// request and its timeout intact. Other controls can still report.
    @discardableResult
    mutating func accept(_ frame: ServerFrame) -> Bool {
        switch frame.result {
        case "gestures_on":
            guard frame.ok, self == .starting else { return false }
            self = .on
        case "gestures_off":
            // End of playback and an explicit disable can both send off.
            // A new enable is awaiting on/unavailable. Canceling that enable
            // first moves us to stopping, where off is the expected reply.
            guard self != .starting else { return false }
            self = .off
        case "inputs_stopped":
            self = .off
        default:
            if frame.result == "gestures_unavailable" || frame.error == "camera_unavailable" {
                guard self != .stopping else { return false }
                self = .off
            }
        }
        return true
    }
}

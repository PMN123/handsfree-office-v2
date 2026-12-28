import Foundation
import OSLog

// The system WebSocket and the deterministic, in-memory test socket use
// exactly the same callback boundaries. No test server or network is needed.
@MainActor
protocol ControllerSocket: AnyObject, Sendable {
    var closeCode: URLSessionWebSocketTask.CloseCode { get }
    var closeReason: Data? { get }
    var certificate: Result<Data, LinkIssue>? { get }
    func resume()
    func cancel(with closeCode: URLSessionWebSocketTask.CloseCode, reason: Data?)
    func receive(completionHandler: @escaping @Sendable (Result<URLSessionWebSocketTask.Message, Error>) -> Void)
    func send(_ message: URLSessionWebSocketTask.Message, completionHandler: @escaping @Sendable (Error?) -> Void)
    func sendPing(pongReceiveHandler: @escaping @Sendable (Error?) -> Void)
}

/// One foreground socket. Every callback verifies its originating socket before
/// touching state, so late completions cannot revive a disconnected controller.
@MainActor
final class DesktopLink {
    private let log = Logger(subsystem: "com.praniil.HandsFreeOffice", category: "HFO/WS")
    private let discover: @Sendable (Endpoint) async throws -> Data
    private let makeSocket: (Endpoint, Data) -> any ControllerSocket
    private var discovery: Task<Void, Never>?
    private var attempt: UUID?
    private var pin: Data?
    private var pairedOnce = false

    private var endpoint: Endpoint?
    private var code = ""
    private var socket: (any ControllerSocket)?
    private var handshake = Pairing()
    private var retry = RetrySchedule()
    private var retryTask: Task<Void, Never>?
    private var watchdog: Task<Void, Never>?
    private var pendingTilts = 0
    private var awaitingStop = false

    var onState: ((LinkState) -> Void)?
    var onResult: ((ServerFrame) -> Void)?
    private(set) var state = LinkState.offline {
        didSet {
            log.debug("Connection: \(self.state.status, privacy: .public)")
            onState?(state)
        }
    }

    convenience init() {
        self.init(discover: { try await ComputerTLS.discover($0) }) { PinnedSocket($0, pin: $1) }
    }

    init(discover: @escaping @Sendable (Endpoint) async throws -> Data,
         makeSocket: @escaping (Endpoint, Data) -> any ControllerSocket) {
        self.discover = discover
        self.makeSocket = makeSocket
    }

    func connect(host: String, code: String) {
        disconnect()
        guard let endpoint = Endpoint(host) else { state = .failed(.invalidAddress); return }
        guard Endpoint.isPairingCode(code) else { state = .failed(.invalidCode); return }
        self.endpoint = endpoint
        self.code = code
        let id = UUID()
        attempt = id
        state = .inspecting
        discovery = Task { [weak self, discover] in
            do {
                let certificate = try await discover(endpoint)
                guard !Task.isCancelled, let self, self.attempt == id else { return }
                self.discovery = nil
                self.state = .verifying(ComputerIdentity(attempt: id, certificate: certificate))
            } catch {
                guard !Task.isCancelled, let self, self.attempt == id else { return }
                self.fail(error as? LinkIssue ?? .unreachable)
            }
        }
    }

    func confirm(_ candidate: ComputerIdentity) {
        guard state == .verifying(candidate), candidate.attempt == attempt else { return }
        pin = candidate.certificate
        open()
    }

    private func fail(_ issue: LinkIssue) {
        disconnect()
        state = .failed(issue)
    }

    func disconnect() {
        attempt = nil
        discovery?.cancel()
        discovery = nil
        closeSocket()
        pin = nil
        pairedOnce = false
        endpoint = nil
        code = ""
        retry = RetrySchedule()
        state = .offline
    }

    private func open() {
        guard let endpoint, let pin else { return }
        let ws = makeSocket(endpoint, pin)
        socket = ws
        handshake = Pairing()
        state = .connecting
        ws.resume()
        receive(from: ws)
        watchdog = Task { [weak self, weak ws] in
            try? await Task.sleep(for: .seconds(10))
            guard !Task.isCancelled, let self, let ws, self.socket === ws else { return }
            self.retryAfterLoss()
        }
    }

    private func closeSocket() {
        retryTask?.cancel()
        retryTask = nil
        watchdog?.cancel()
        watchdog = nil
        let oldSocket = socket
        socket = nil
        pendingTilts = 0
        awaitingStop = false
        oldSocket?.cancel(with: .goingAway, reason: nil)
    }

    private func retryAfterLoss() {
        if case .failure(let issue) = socket?.certificate { fail(issue); return }
        if let ws = socket, SessionPolicy.ended(code: ws.closeCode.rawValue, reason: ws.closeReason) {
            disconnect()
            state = .failed(.ended)
            return
        }
        guard pairedOnce else { fail(.unreachable); return }
        closeSocket()
        guard endpoint != nil else { return }
        let delay = retry.next()
        state = .retrying(seconds: delay)
        retryTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(delay))
            if !Task.isCancelled { self?.open() }
        }
    }

    private func schedulePing(_ ws: any ControllerSocket) {
        watchdog?.cancel()
        watchdog = Task { [weak self, weak ws] in
            do {
                try await Task.sleep(for: .seconds(5))
                guard let ws, self?.socket === ws else { return }
                ws.sendPing { [weak self, weak ws] error in
                    Task { @MainActor [weak self, weak ws] in
                        guard let self, let ws, self.socket === ws else { return }
                        if error != nil { self.retryAfterLoss() }
                        else { self.schedulePing(ws) }
                    }
                }
                try await Task.sleep(for: .seconds(5))
                if self?.socket === ws { self?.retryAfterLoss() }
            } catch { /* Canceled on pong, stop or reconnect. */ }
        }
    }

    private func receive(from ws: any ControllerSocket) {
        ws.receive { [weak self, weak ws] result in
            Task { @MainActor [weak self, weak ws] in
                guard let self, let ws, self.socket === ws else { return }
                switch result {
                case .failure:
                    self.retryAfterLoss()
                case .success(let message):
                    do {
                        guard case .string(let text) = message else { throw LinkIssue.incompatible }
                        try self.accept(ServerFrame(text), from: ws)
                        if self.socket === ws { self.receive(from: ws) }
                    } catch {
                        self.disconnect()
                        self.state = .failed(error as? LinkIssue ?? .incompatible)
                    }
                }
            }
        }
    }

    private func accept(_ frame: ServerFrame, from ws: any ControllerSocket) throws {
        guard let certificate = ws.certificate, let pin else { throw LinkIssue.invalidCertificate }
        guard try certificate.get() == pin else { throw LinkIssue.certificateChanged }
        if !state.paired {
            let next = try handshake.receive(frame)
            state = next
            if next == .pairing {
                write(.hello(code), to: ws)
            } else {
                pairedOnce = true
                retry = RetrySchedule()
                schedulePing(ws)
            }
            return
        }

        if let terminal = frame.terminalIssue { throw terminal }
        guard frame.type != "hello", frame.type != "hello_ack" else { throw LinkIssue.incompatible }
        if awaitingStop {
            // Older camera or speech replies can arrive before Stop all is
            // processed. None may rearm input or reopen a pending prompt.
            guard frame.ok, frame.result == "inputs_stopped" else { return }
            awaitingStop = false
        }
        if frame.result == "tilt_angles_ok" {
            pendingTilts = max(0, pendingTilts - 1)
            return
        }
        // A late motion_started or unrelated command error says nothing
        // about any tilt frames sent after that command.
        if frame.result == "inputs_stopped" || frame.error == "action_failed" || frame.error == "invalid_gesture" {
            pendingTilts = 0
        }
        onResult?(frame)
    }

    /// Keep at most two motion frames in flight. A slow computer should see
    /// a fresh sample when ready, never a backlog of old cursor movements.
    func send(_ frame: PhoneFrame) {
        guard let ws = socket, state.paired, !awaitingStop, frame.type != "hello" else { return }
        if frame.kind == "tilt_angles", pendingTilts >= 2 { return }
        write(frame, to: ws)
    }

    private func write(_ frame: PhoneFrame, to ws: any ControllerSocket) {
        guard socket === ws else { return }
        guard let pin, let certificate = ws.certificate else { fail(.invalidCertificate); return }
        switch certificate {
        case .failure(let issue): fail(issue); return
        case .success(let leaf) where leaf != pin: fail(.certificateChanged); return
        case .success: break
        }
        guard let text = try? frame.encoded() else { return }
        if frame.kind == "tilt_angles" { pendingTilts += 1 }
        if frame.kind == "stop_all" { awaitingStop = true }
        log.debug("Send \(frame.kind ?? frame.type, privacy: .public)")
        ws.send(.string(text)) { [weak self, weak ws] error in
            guard error != nil else { return }
            Task { @MainActor [weak self, weak ws] in
                guard let self, let ws, self.socket === ws else { return }
                self.retryAfterLoss()
            }
        }
    }
}

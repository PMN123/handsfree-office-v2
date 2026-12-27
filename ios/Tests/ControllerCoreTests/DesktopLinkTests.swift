import Foundation
import Testing
@testable import ControllerCore

private let testLeaf = Data([1, 2, 3])

@MainActor private func testLink(_ makeSocket: @escaping (Endpoint) -> any ControllerSocket) -> DesktopLink {
    DesktopLink(discover: { _ in testLeaf }) { endpoint, pin in
        #expect(pin == testLeaf)
        return makeSocket(endpoint)
    }
}

@MainActor private func waitUntil(_ condition: () -> Bool) async {
    let deadline = ContinuousClock.now.advanced(by: .seconds(2))
    while !condition() {
        guard ContinuousClock.now < deadline else { Issue.record("Timed out waiting for link state"); return }
        try? await Task.sleep(for: .milliseconds(2))
    }
}

@MainActor private func approve(_ link: DesktopLink, host: String, code: String) async {
    link.connect(host: host, code: code)
    await waitUntil { link.state != .inspecting }
    guard case .verifying(let id) = link.state else { Issue.record("Missing Computer ID"); return }
    link.confirm(id)
}

@MainActor
private final class TestSocket: ControllerSocket {
    typealias Message = URLSessionWebSocketTask.Message
    var closeCode = URLSessionWebSocketTask.CloseCode.invalid
    var closeReason: Data?
    var certificate: Result<Data, LinkIssue>? = .success(testLeaf)
    var closed = false
    var frames: [String] = []
    private var receiver: (@Sendable (Result<Message, Error>) -> Void)?

    func resume() {}
    func cancel(with closeCode: URLSessionWebSocketTask.CloseCode, reason: Data?) { closed = true }
    func receive(completionHandler: @escaping @Sendable (Result<Message, Error>) -> Void) {
        receiver = completionHandler
    }
    func send(_ message: Message, completionHandler: @escaping @Sendable (Error?) -> Void) {
        if case .string(let text) = message { frames.append(text) }
        completionHandler(nil)
    }
    func sendPing(pongReceiveHandler: @escaping @Sendable (Error?) -> Void) { pongReceiveHandler(nil) }

    func deliver(_ message: String? = nil) async {
        let callback = receiver
        receiver = nil
        if let message { callback?(.success(.string(message))) }
        else { callback?(.failure(URLError(.networkConnectionLost))) }
        // The transport hops to the main actor, as the real URLSession does.
        await Task.yield()
    }

    func pair() async {
        await deliver(#"{"type":"hello","from":"server","ok":true,"protocol":2,"pairing_required":true,"preview":true}"#)
        await deliver(#"{"type":"hello_ack","ok":true,"protocol":2,"preview":true}"#)
    }
}

@MainActor @Test func wrongServerNeverReceivesCode() async {
    let socket = TestSocket()
    let link = testLink { _ in socket }
    await approve(link, host: "127.0.0.1", code: "123450")
    link.send(.tap)
    #expect(socket.frames.isEmpty)
    await socket.deliver(#"{"type":"hello","ok":true}"#)
    #expect(socket.frames.isEmpty)
    #expect(socket.closed)
    #expect(link.state == .failed(.incompatible))
}

@MainActor @Test func limitsMotionAndSuppressesTiltFeedback() async {
    let socket = TestSocket()
    let link = testLink { _ in socket }
    var replies: [String] = []
    link.onResult = { replies.append($0.result ?? "error") }
    await approve(link, host: "127.0.0.1", code: "000001")
    await socket.pair()
    #expect(link.state == .connected(preview: true))
    #expect(socket.frames.count == 1)
    let tilt = PhoneFrame.tilt(Pose(roll: 20, pitch: 0, dt: 0.02))
    for _ in 0..<90 { link.send(tilt) }
    #expect(socket.frames.count == 3)
    await socket.deliver(#"{"ok":true,"result":"tilt_angles_ok"}"#)
    link.send(tilt)
    #expect(socket.frames.count == 4)
    await socket.deliver(#"{"ok":true,"type":"camera_action","result":"next_tab"}"#)
    #expect(replies == ["next_tab"])
    link.disconnect()
    link.send(.tap)
    #expect(socket.closed && socket.frames.count == 4)
}

@MainActor @Test func staleCallbackCannotDisconnectCurrentSession() async {
    let old = TestSocket()
    let current = TestSocket()
    let link = testLink { $0.host == "127.0.0.1" ? old : current }
    await approve(link, host: "127.0.0.1", code: "123456")
    await approve(link, host: "10.1.2.3", code: "000001")
    await current.pair()
    await old.deliver()
    #expect(old.closed)
    #expect(link.state == .connected(preview: true))
    current.closeCode = .normalClosure
    current.closeReason = Data("session_ended".utf8)
    await current.deliver()
    #expect(link.state == .failed(.ended))
}

@MainActor @Test func transportRetriesOnlyUntilCanceled() async throws {
    var sockets: [TestSocket] = []
    let link = testLink { _ in
        let socket = TestSocket()
        sockets.append(socket)
        return socket
    }
    await approve(link, host: "127.0.0.1", code: "123456")
    let first = try #require(sockets.first)
    await first.pair()
    await first.deliver()
    #expect(link.state == .retrying(seconds: 0.5))
    link.send(.tap)
    try await Task.sleep(for: .milliseconds(650))
    #expect(sockets.count == 2)
    let second = try #require(sockets.last)
    await second.pair()
    #expect(second.frames.count == 1)
    await second.deliver()
    link.disconnect()
    try await Task.sleep(for: .milliseconds(650))
    #expect(sockets.count == 2)
    #expect(link.state == .offline)
}

@MainActor @Test func terminalErrorsAlsoEndAnEstablishedSession() async {
    for (error, expected) in [("pairing_failed", LinkIssue.refused), ("controller_busy", .busy),
                              ("pairing_limited", .limited), ("disconnected", .ended)] {
        let socket = TestSocket()
        let link = testLink { _ in socket }
        await approve(link, host: "127.0.0.1", code: "123456")
        await socket.pair()
        await socket.deliver(#"{"ok":false,"error":"\#(error)"}"#)
        #expect(link.state == .failed(expected))
        #expect(socket.closed)
        link.disconnect()
    }
}

@MainActor @Test func unrelatedRepliesCannotOpenExtraMotionSlots() async {
    let socket = TestSocket()
    let link = testLink { _ in socket }
    await approve(link, host: "127.0.0.1", code: "123456")
    await socket.pair()
    link.send(.motionStarted)
    link.send(.command("unknown"))
    let tilt = PhoneFrame.tilt(Pose(roll: 18, pitch: 0, dt: 0.017))
    link.send(tilt)
    link.send(tilt)
    let before = socket.frames.count
    await socket.deliver(#"{"ok":true,"result":"motion_started"}"#)
    link.send(tilt)
    await socket.deliver(#"{"ok":false,"error":"command_not_recognized"}"#)
    link.send(tilt)
    await socket.deliver(#"{"ok":false,"error":"input_busy"}"#)
    link.send(tilt)
    #expect(socket.frames.count == before)
    await socket.deliver(#"{"ok":true,"result":"tilt_angles_ok","dropped":true}"#)
    link.send(tilt)
    #expect(socket.frames.count == before + 1)
    link.disconnect()
}

@MainActor @Test func stopAllBlocksQueuedInputUntilAcknowledged() async {
    let socket = TestSocket()
    let link = testLink { _ in socket }
    await approve(link, host: "127.0.0.1", code: "123456")
    await socket.pair()
    link.send(.stopAll)
    let before = socket.frames.count
    link.send(.stopAll)
    link.send(.tap)
    await socket.deliver(#"{"ok":true,"result":"gestures_on"}"#)
    await socket.deliver(#"{"ok":false,"error":"interrupted"}"#)
    #expect(link.state == .connected(preview: true))
    link.send(.command("new tab"))
    #expect(socket.frames.count == before)
    await socket.deliver(#"{"ok":true,"result":"inputs_stopped"}"#)
    link.send(.tap)
    #expect(socket.frames.count == before + 1)
    link.disconnect()
}

@MainActor @Test func backgroundDisconnectDiscardsPendingStopAndLateReplies() async {
    let old = TestSocket()
    let current = TestSocket()
    let link = testLink { $0.host == "127.0.0.1" ? old : current }
    var replies = 0
    link.onResult = { _ in replies += 1 }
    await approve(link, host: "127.0.0.1", code: "123456")
    await old.pair()
    link.send(.stopAll)
    link.disconnect()
    #expect(old.closed && link.state == .offline)
    await approve(link, host: "10.0.0.2", code: "555555")
    await current.pair()
    await old.deliver(#"{"ok":true,"result":"inputs_stopped"}"#)
    #expect(replies == 0)
    link.send(.tap)
    #expect(current.frames.count == 2)
    link.disconnect()
}

@MainActor @Test func stopAllClearsUnacknowledgedTiltsAndLateCameraStart() async {
    let socket = TestSocket()
    let link = testLink { _ in socket }
    var replies: [String] = []
    link.onResult = { replies.append($0.result ?? "error") }
    await approve(link, host: "127.0.0.1", code: "000001")
    await socket.pair()
    let tilt = PhoneFrame.tilt(Pose(roll: -15, pitch: 5, dt: 0.017))
    link.send(.camera(true))
    link.send(tilt)
    link.send(tilt)
    link.send(.stopAll)
    let count = socket.frames.count
    await socket.deliver(#"{"ok":true,"result":"gestures_off"}"#)
    await socket.deliver(#"{"ok":false,"error":"interrupted"}"#)
    link.send(tilt)
    #expect(socket.frames.count == count)
    #expect(replies.isEmpty)
    // Stop all discarded both outstanding tilts. No tilt ACKs will arrive.
    await socket.deliver(#"{"ok":true,"result":"inputs_stopped"}"#)
    #expect(replies == ["inputs_stopped"])
    link.send(.motionStarted)
    link.send(tilt)
    link.send(tilt)
    link.send(tilt)
    #expect(socket.frames.count == count + 3)
    link.disconnect()
}

@MainActor @Test func noSocketOrSecretBeforeExplicitCurrentConfirmation() async {
    let socket = TestSocket()
    var connections = 0
    let link = testLink { _ in connections += 1; return socket }
    link.connect(host: "127.0.0.1", code: "000001")
    await waitUntil { link.state != .inspecting }
    guard case .verifying(let old) = link.state else { Issue.record("Expected ID"); return }
    link.send(.tap)
    #expect(connections == 0 && socket.frames.isEmpty)

    link.disconnect()
    link.confirm(old)
    #expect(link.state == .offline && connections == 0)

    link.connect(host: "127.0.0.1", code: "000002")
    await waitUntil { link.state != .inspecting }
    guard case .verifying(let current) = link.state else { Issue.record("Expected fresh ID"); return }
    #expect(old.fullFingerprint == current.fullFingerprint && old.attempt != current.attempt)
    link.confirm(old)
    link.confirm(ComputerIdentity(attempt: current.attempt, certificate: Data([9])))
    #expect(connections == 0)
    link.confirm(current)
    link.confirm(current)
    #expect(connections == 1 && socket.frames.isEmpty)
    await socket.pair()
    #expect(socket.frames.count == 1)
    #expect(socket.frames.first?.contains("000002") == true)
    link.disconnect()
}

@MainActor @Test func invalidFieldsDoNotStartTLS() {
    let link = DesktopLink(discover: { _ in Issue.record("Unexpected probe"); return testLeaf }) { _, _ in
        Issue.record("Unexpected socket")
        return TestSocket()
    }
    link.connect(host: "192.0.2.1", code: "000001")
    #expect(link.state == .failed(.invalidAddress))
    link.connect(host: "127.0.0.1", code: "00000")
    #expect(link.state == .failed(.invalidCode))
}

@MainActor @Test func rejectedCandidateFailsBeforeConfirmation() async {
    let link = DesktopLink(discover: { _ in throw LinkIssue.invalidCertificate }) { _, _ in
        Issue.record("Unexpected socket")
        return TestSocket()
    }
    link.connect(host: "127.0.0.1", code: "000001")
    await waitUntil { link.state != .inspecting }
    #expect(link.state == .failed(.invalidCertificate))
}

@MainActor @Test func staleDiscoveryCannotReviveBackgroundedPairing() async {
    let gate = DiscoveryGate()
    let link = DesktopLink(discover: { _ in await gate.wait() }) { _, _ in
        Issue.record("Unexpected socket")
        return TestSocket()
    }
    link.connect(host: "127.0.0.1", code: "000001")
    await waitUntil { gate.pending != nil }
    link.disconnect()
    gate.pending?.resume(returning: testLeaf)
    await Task.yield()
    #expect(link.state == .offline)
}

@MainActor private final class DiscoveryGate {
    var pending: CheckedContinuation<Data, Never>?
    func wait() async -> Data {
        await withCheckedContinuation { pending = $0 }
    }
}

@MainActor @Test func missingOrUnpinnedTrustNeverReceivesHello() async {
    let attempts: [(Result<Data, LinkIssue>?, LinkIssue)] = [
        (nil, .invalidCertificate),
        (.success(Data([9])), .certificateChanged),
        (.failure(.invalidCertificate), .invalidCertificate)
    ]
    for (trust, issue) in attempts {
        let socket = TestSocket()
        socket.certificate = trust
        let link = testLink { _ in socket }
        await approve(link, host: "127.0.0.1", code: "000001")
        await socket.pair()
        #expect(link.state == .failed(issue))
        #expect(socket.closed && socket.frames.isEmpty)
    }
}

@MainActor @Test func changedComputerOnReconnectFailsWithoutPromptOrSecret() async {
    var sockets = [TestSocket]()
    let link = testLink { _ in
        let socket = TestSocket()
        sockets.append(socket)
        return socket
    }
    await approve(link, host: "127.0.0.1", code: "000001")
    guard let first = sockets.first else { Issue.record("Missing socket"); return }
    await first.pair()
    await first.deliver()
    await waitUntil { sockets.count == 2 }
    guard let second = sockets.last else { Issue.record("Missing retry socket"); return }
    second.certificate = .failure(.certificateChanged)
    await second.deliver()
    #expect(link.state == .failed(.certificateChanged))
    #expect(first.closed && second.closed && second.frames.isEmpty)
}

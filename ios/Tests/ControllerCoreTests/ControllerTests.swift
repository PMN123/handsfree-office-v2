import Foundation
import Testing
@testable import ControllerCore

private let greeting = #"{"type":"hello","from":"server","ok":true,"protocol":2,"pairing_required":true,"preview":true}"#
private let acknowledgment = #"{"type":"hello_ack","ok":true,"protocol":2,"preview":true}"#

@Test(arguments: ["192.168.10.42", "10.0.0.2", "172.16.0.1", "172.31.255.1", "127.0.0.1"])
func validDestinations(_ address: String) {
    #expect(Endpoint(" \(address)\n")?.url.absoluteString == "wss://\(address):8765/")
}

@Test(arguments: ["", "127.1", "127.0.0.2", "172.15.1.2", "172.32.1.2", "172.17.1.2:8080",
                  "192.168.0.256", "192.168.0.01", "10.0.0.2@host", "192.168.0.1/path",
                  "ws://192.168.0.1", "wss://192.168.0.1", "8.8.8.8", "0.0.0.0", "10.0.0.2."])
func rejectedDestinations(_ address: String) {
    #expect(Endpoint(address) == nil)
}

@Test func pairingCodeUsesSixASCIIDigits() throws {
    #expect(Endpoint.isPairingCode("000019"))
    for code in [" 12345", "1234567", "12345", "１２３４５６", "001234\n", "abc123"] {
        #expect(!Endpoint.isPairingCode(code))
    }
    let hello = try PhoneFrame.hello("000019").encoded()
    #expect(try JSONDecoder().decode([String: String].self, from: Data(hello.utf8)) ==
        ["type": "hello", "code": "000019"])
}

@Test func requiresGreetingAndAcknowledgment() throws {
    var pairing = Pairing()
    let before = try pairing.receive(ServerFrame(greeting))
    #expect(before == .pairing)
    #expect(!before.paired)
    let ready = try pairing.receive(ServerFrame(acknowledgment))
    #expect(ready == .connected(preview: true))
    #expect(ready.paired)
}

@Test(arguments: [
    acknowledgment, #"{"type":"hello","ok":true,"from":"server"}"#,
    #"{"type":"hello","from":"server","ok":true,"protocol":1,"pairing_required":true,"preview":true}"#,
    #"{"type":"hello","from":"server","ok":true,"protocol":2,"pairing_required":false,"preview":true}"#,
    #"{"type":"hello","from":"client","ok":true,"protocol":2,"pairing_required":true,"preview":true}"#,
    #"{"type":"hello","from":"server","ok":true,"protocol":2,"pairing_required":true}"#
])
func rejectForeignGreeting(_ message: String) throws {
    var pairing = Pairing()
    #expect(throws: LinkIssue.incompatible) { try pairing.receive(ServerFrame(message)) }
}

@Test func rejectRepeatedGreetingAndModeSwitch() throws {
    for invalid in [greeting, acknowledgment.replacingOccurrences(of: #""preview":true"#, with: #""preview":false"#)] {
        var pairing = Pairing()
        _ = try pairing.receive(ServerFrame(greeting))
        #expect(throws: LinkIssue.incompatible) { try pairing.receive(ServerFrame(invalid)) }
    }
}

@Test func terminalPairingFailures() throws {
    for (error, expected) in [("pairing_failed", LinkIssue.refused), ("pairing_limited", .limited), ("controller_busy", .busy)] {
        var pairing = Pairing()
        _ = try pairing.receive(ServerFrame(greeting))
        let message = #"{"ok":false,"error":"\#(error)"}"#
        #expect(throws: expected) { try pairing.receive(ServerFrame(message)) }
    }
}

@Test func boundedBackoff() {
    var retry = RetrySchedule()
    let delays = (0..<7).map { _ in retry.next() }
    #expect(delays == [0.5, 1, 2, 4, 6, 6, 6])
}

@Test func cameraOnlyActivatesOnAcknowledgment() throws {
    var state = CameraState.starting
    state.accept(try ServerFrame(#"{"ok":true,"result":"click_ok"}"#))
    #expect(state == .starting)
    let on = try ServerFrame(#"{"ok":true,"result":"gestures_on"}"#)
    state.accept(on)
    #expect(state == .on)
    state.accept(try ServerFrame(#"{"type":"camera_action","ok":true,"result":"next_tab"}"#))
    #expect(state == .on)
    state.accept(try ServerFrame(#"{"ok":false,"result":"gestures_unavailable","error":"camera_unavailable"}"#))
    #expect(state == .off)
    state = .stopping
    state.accept(on)
    #expect(state == .stopping)
    state.accept(try ServerFrame(#"{"ok":true,"result":"gestures_off"}"#))
    #expect(state == .off)
}

@Test func wireShapesStayCompatible() throws {
    let samples: [(PhoneFrame, String)] = [
        (.motionStarted, #"{"type":"gesture","kind":"motion_started"}"#),
        (.stopAll, #"{"type":"gesture","kind":"stop_all"}"#),
        (.tap, #"{"type":"gesture","kind":"tap"}"#),
        (.camera(true), #"{"type":"gesture","kind":"gestures_toggle","enabled":true}"#),
        (.command("type Hello"), #"{"type":"command","text":"type Hello"}"#),
        (.tilt(Pose(roll: 12, pitch: -11, dt: 0.017)),
         #"{"type":"gesture","kind":"tilt_angles","roll_deg":12,"pitch_deg":-11,"dt":0.017}"#)
    ]
    for (frame, expected) in samples {
        let actual = try JSONSerialization.jsonObject(with: Data(frame.encoded().utf8)) as? NSDictionary
        let wanted = try JSONSerialization.jsonObject(with: Data(expected.utf8)) as? NSDictionary
        #expect(actual == wanted)
    }
}

@Test func calibrationAndAxisSigns() throws {
    var filter = MotionFilter()
    let degrees = Double.pi / 180
    let centerSample = filter.sample(roll: 30 * degrees, pitch: 25 * degrees, acceleration: 0, time: 1)
    let center = try #require(centerSample)
    #expect(center.0.roll == 0 && center.0.pitch == 0)
    #expect(center.0.dt == 1.0 / 60.0)
    let rightDownSample = filter.sample(roll: 45 * degrees, pitch: 5 * degrees, acceleration: 0, time: 1.02)
    let rightDown = try #require(rightDownSample)
    #expect(abs(rightDown.0.roll - 15) < 0.0001)
    #expect(abs(rightDown.0.pitch - 20) < 0.0001)
    let leftUpSample = filter.sample(roll: 16 * degrees, pitch: 52 * degrees, acceleration: 0, time: 1.04)
    let leftUp = try #require(leftUpSample)
    #expect(abs(leftUp.0.roll + 14) < 0.0001)
    #expect(abs(leftUp.0.pitch + 27) < 0.0001)
    filter = MotionFilter()
    let recenteredSample = filter.sample(roll: 16 * degrees, pitch: 52 * degrees, acceleration: 0, time: 1.06)
    let recentered = try #require(recenteredSample)
    #expect(recentered.0.roll == 0 && recentered.0.pitch == 0)
}

@Test func wraparoundAndSampleTiming() throws {
    var filter = MotionFilter()
    let degrees = Double.pi / 180
    _ = filter.sample(roll: 179 * degrees, pitch: 0, acceleration: 0, time: 1)
    #expect(filter.sample(roll: 0, pitch: 0, acceleration: 0, time: 1.005) == nil)
    #expect(filter.sample(roll: .nan, pitch: 0, acceleration: 0, time: 1.02) == nil)
    let poseSample = filter.sample(roll: -179 * degrees, pitch: 0, acceleration: 0, time: 1.5)
    let pose = try #require(poseSample)
    #expect(abs(pose.0.roll - 2) < 0.0001)
    #expect(pose.0.dt == 1.0 / 30.0)
}

@Test func tapNeedsFreshImpulseAndCooldown() {
    var filter = MotionFilter()
    let events: [(Double, Double)] = [(1, 0), (1.02, 1.10), (1.04, 1.11), (1.36, 1.4),
                                       (1.40, 0), (1.45, 1.6), (1.5, 0), (1.6, 1.2),
                                       (1.7, 1.3), (1.8, 0), (1.85, 1.5)]
    let taps = events.compactMap { time, g in
        filter.sample(roll: 0, pitch: 0, acceleration: g, time: time)?.1
    }
    #expect(taps == [false, false, true, false, false, true, false, false, false, false, true])
}

@Test func emergencyStopDoesNotReconnect() {
    #expect(SessionPolicy.ended(code: 1000, reason: Data("session_ended".utf8)))
    #expect(SessionPolicy.ended(code: 1008, reason: nil))
    #expect(!SessionPolicy.ended(code: 1006, reason: nil))
    #expect(!SessionPolicy.ended(code: 1000, reason: nil))
}

@Test func confirmationRequiresFinalSpeech() {
    for utterance in ["Confirm send", "confirm send!", "\nCONFIRM SEND? ", "  Confirm send."] {
        #expect(SessionPolicy.needsFinalSpeech(utterance))
    }
    #expect(!SessionPolicy.needsFinalSpeech("new tab"))
}


@Test func stopAllAcknowledgmentDisarmsCamera() throws {
    var state = CameraState.on
    state.accept(try ServerFrame(#"{"ok":true,"result":"inputs_stopped"}"#))
    #expect(state == .off)
    state.accept(try ServerFrame(#"{"ok":true,"result":"gestures_on"}"#))
    #expect(state == .off)
}

@Test func centeringDiscardsQueuedReadingsAndButtonImpacts() throws {
    var filter = MotionFilter()
    filter.recenter(at: 10)
    #expect(filter.sample(roll: 1, pitch: 1, acceleration: 0, time: 9.95) == nil)
    let reading = filter.sample(roll: 0.2, pitch: 0.3, acceleration: 1.3, time: 10.01)
    let (center, knock) = try #require(reading)
    #expect(center.roll == 0 && center.pitch == 0)
    #expect(!knock)
    _ = filter.sample(roll: 0.2, pitch: 0.3, acceleration: 0, time: 10.05)
    filter.buttonTouched(at: 10.30)
    let pressed = filter.sample(roll: 0.5, pitch: 0.3, acceleration: 1.3, time: 10.40)
    #expect(pressed?.1 == false)
    #expect((pressed?.0.roll ?? 0) > 0)
    _ = filter.sample(roll: 0.2, pitch: 0.3, acceleration: 0, time: 10.45)
    let intentional = filter.sample(roll: 0.2, pitch: 0.3, acceleration: 1.3, time: 10.62)
    #expect(intentional?.1 == true)
}

@Test func gesturesClearStaleConfirmationPrompt() throws {
    for response in [#"{"ok":true,"result":"click_ok"}"#, #"{"ok":true,"result":"inputs_stopped"}"#,
                     #"{"ok":true,"type":"camera_action","result":"next_tab"}"#] {
        #expect(try ServerFrame(response).cancelsConfirmation)
    }
    #expect(try !ServerFrame(#"{"ok":true,"result":"click_ignored"}"#).cancelsConfirmation)
    #expect(try !ServerFrame(#"{"ok":true,"result":"tilt_angles_ok"}"#).cancelsConfirmation)
}

@Test func canceledCameraStartupWaitsForExplicitOff() throws {
    var state = CameraState.stopping
    state.accept(try ServerFrame(#"{"ok":true,"result":"gestures_unavailable"}"#))
    #expect(state == .stopping)
    state.accept(try ServerFrame(#"{"ok":true,"result":"gestures_off"}"#))
    #expect(state == .off)
}

@Test func previewReplayComesFromAcknowledgment() throws {
    var pairing = Pairing()
    _ = try pairing.receive(ServerFrame(greeting))
    let ack = #"{"type":"hello_ack","ok":true,"protocol":2,"preview":true,"mock_camera":true}"#
    let ready = try pairing.receive(ServerFrame(ack))
    #expect(ready.paired)
    #expect(ready.isReplay)
    #expect(ready.status == "Preview")
    #expect(ready.controlSummary == "Simulated input · Video replay")
    #expect(ready.cameraLabel(.off) == "Video replay off")
    #expect(ready.cameraLabel(.on) == "Video replay on")
    #expect(ready.cameraLabel(.starting) == "Starting video replay…")
    #expect(ready.cameraLabel(.stopping) == "Stopping video replay…")
    #expect(ready.cameraFailure.contains("video"))
    #expect(!ready.cameraFailure.contains("camera"))
}

@Test func olderAndExplicitlyRealPreviewsKeepCameraLabels() throws {
    for response in [acknowledgment, #"{"type":"hello_ack","ok":true,"protocol":2,"preview":true,"mock_camera":false}"#] {
        var pairing = Pairing()
        _ = try pairing.receive(ServerFrame(greeting))
        let ready = try pairing.receive(ServerFrame(response))
        #expect(!ready.isReplay)
        #expect(ready.controlSummary == "Simulated input · Real camera")
        #expect(ready.cameraLabel(.on) == "Computer camera on")
        #expect(ready.cameraFailure.contains("camera"))
    }
}

@Test func liveSessionCannotClaimReplay() throws {
    var pairing = Pairing()
    _ = try pairing.receive(ServerFrame(greeting.replacingOccurrences(of: #""preview":true"#, with: #""preview":false"#)))
    let response = #"{"type":"hello_ack","ok":true,"protocol":2,"preview":false,"mock_camera":true}"#
    #expect(throws: LinkIssue.incompatible) { try pairing.receive(ServerFrame(response)) }
    #expect(LinkState.connected(preview: false).controlSummary == "Live computer control")
}

@Test func duplicateReplayEndCannotMaskNewCameraStart() throws {
    var camera = CameraState.stopping
    let ended = try ServerFrame(#"{"ok":true,"result":"gestures_off"}"#)
    // Playback finishes at the same time as an explicit disable. Both
    // results are valid, but only the first belongs to this stop.
    camera.accept(ended)
    #expect(camera == .off)
    camera = .starting
    camera.accept(ended)
    #expect(camera == .starting)
    camera.accept(try ServerFrame(#"{"ok":true,"result":"gestures_on"}"#))
    #expect(camera == .on)
    camera.accept(ended)
    #expect(camera == .off)
}

@Test func canceledEnableAndStopAllAlwaysLeaveCameraOff() throws {
    let off = try ServerFrame(#"{"ok":true,"result":"gestures_off"}"#)
    let stopped = try ServerFrame(#"{"ok":true,"result":"inputs_stopped"}"#)
    var camera = CameraState.starting
    camera = .stopping // user cancels before the first frame
    camera.accept(off)
    #expect(camera == .off)
    for pending in [CameraState.starting, .stopping] {
        camera = pending
        camera.accept(stopped)
        #expect(camera == .off)
        camera.accept(try ServerFrame(#"{"ok":true,"result":"gestures_on"}"#))
        #expect(camera == .off)
    }
}

@Test func lateFeedbackCannotReplaceStoppedActivity() throws {
    let centered = try ServerFrame(#"{"ok":true,"result":"motion_started"}"#)
    let gesture = try ServerFrame(#"{"ok":true,"type":"camera_action","result":"next_tab"}"#)
    #expect(centered.isCurrent(motionActive: true, camera: .off))
    #expect(!centered.isCurrent(motionActive: false, camera: .on))
    #expect(gesture.isCurrent(motionActive: false, camera: .on))
    #expect(!gesture.isCurrent(motionActive: false, camera: .off))
    #expect(!gesture.isCurrent(motionActive: true, camera: .stopping))
}

@Test func olderCameraAcknowledgmentUsesAllGesturesAndNoLock() throws {
    var session = CameraSession()
    session.state = .starting
    let on = try ServerFrame(#"{"ok":true,"result":"gestures_on"}"#)
    let acceptedOn = session.accept(on)
    #expect(acceptedOn)
    let settings = try #require(session.settings)
    #expect(settings.enabledCount == 7 && !settings.requireFist && !settings.pointScroll)
    #expect(settings.status == nil)
    #expect(LinkState.connected(preview: true).cameraLabel(session.state, settings: settings) == "Computer camera on")
}

@Test func activeSettingsPreserveReplayLabelAndTrackingOnlyTakesPriority() throws {
    let replay = LinkState.connected(preview: true, replay: true)
    for count in 0...7 {
        var session = CameraSession()
        session.state = .starting
        let start = try ServerFrame(#"{"ok":true,"result":"gestures_on","enabled_count":\#(count),"require_fist":true,"point_scroll":true}"#)
        let acceptedStart = session.accept(start)
        #expect(acceptedStart)
        let settings = try #require(session.settings)
        #expect(settings.enabledCount == count && settings.requireFist && settings.pointScroll)
        let status = count == 0 ? "Tracking only" : "Fist lock"
        #expect(replay.cameraLabel(session.state, settings: settings) == "Video replay on · \(status)")
    }
}

@Test func staleCameraRepliesCannotChangeTheActiveConfiguration() throws {
    let start = try ServerFrame(#"{"ok":true,"result":"gestures_on","point_scroll":true}"#)
    let duplicate = try ServerFrame(#"{"ok":true,"result":"gestures_on","enabled_count":0}"#)
    var session = CameraSession()
    let acceptedEarlyStart = session.accept(start)
    #expect(!acceptedEarlyStart)
    session.state = .starting
    let denied = try ServerFrame(#"{"ok":false,"result":"gestures_on","require_fist":true}"#)
    let acceptedDenied = session.accept(denied)
    #expect(!acceptedDenied)
    #expect(session.settings == nil)
    let acceptedStart = session.accept(start)
    #expect(acceptedStart)
    let acceptedDuplicate = session.accept(duplicate)
    #expect(!acceptedDuplicate)
    #expect(session.settings == GestureSettings(enabledCount: 7, requireFist: false, pointScroll: true))
    session.state = .stopping
    let acceptedLateStart = session.accept(start)
    #expect(!acceptedLateStart)
    #expect(session.settings == nil)
}

@Test func gestureSettingsClearOnStopLossAndRestart() throws {
    let start = try ServerFrame(#"{"ok":true,"result":"gestures_on","enabled_count":2,"require_fist":true}"#)
    for message in [#"{"ok":true,"result":"gestures_off"}"#, #"{"ok":true,"result":"inputs_stopped"}"#,
                    #"{"ok":false,"error":"camera_unavailable"}"#, #"{"ok":true,"result":"gestures_unavailable"}"#] {
        var session = CameraSession()
        session.state = .starting
        let acceptedStart = session.accept(start)
        #expect(acceptedStart)
        #expect(session.settings?.requireFist == true)
        let end = try ServerFrame(message)
        let acceptedEnd = session.accept(end)
        #expect(acceptedEnd)
        #expect(session.state == .off && session.settings == nil)
        let acceptedLateStart = session.accept(start)
        #expect(!acceptedLateStart)
        session.state = .starting
        let next = try ServerFrame(#"{"ok":true,"result":"gestures_on"}"#)
        let acceptedNext = session.accept(next)
        #expect(acceptedNext)
        #expect(session.settings?.requireFist == false)
        #expect(session.settings?.enabledCount == 7)
    }
}

@Test func invalidCameraMetadataCannotDescribeAnActiveConfiguration() {
    for field in [#""enabled_count":-1"#, #""enabled_count":8"#, #""enabled_count":1.5"#,
                  #""require_fist":1"#, #""point_scroll":"yes""#] {
        #expect(throws: (any Error).self) { try ServerFrame(#"{"ok":true,"result":"gestures_on",\#(field)}"#) }
    }
}

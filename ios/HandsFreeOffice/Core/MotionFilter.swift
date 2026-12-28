import Foundation

struct Pose: Equatable, Sendable {
    let roll: Double
    let pitch: Double
    let dt: Double
    static let zero = Pose(roll: 0, pitch: 0, dt: 0)
}

struct MotionFilter {
    private var neutral: (roll: Double, pitch: Double)?
    private var lastSample: TimeInterval?
    private var lastTap: TimeInterval?
    private var tapArmed = true
    private var centeredAt = -TimeInterval.infinity
    private var ignoreKnocksUntil = -TimeInterval.infinity

    mutating func recenter(at time: TimeInterval) {
        self = MotionFilter()
        centeredAt = time
        buttonTouched(at: time)
    }

    // A touchscreen press can register as a knock on the phone. Suppress
    // impact clicks briefly at both press and release, without delaying tilt.
    mutating func buttonTouched(at time: TimeInterval) {
        ignoreKnocksUntil = time + 0.25
    }

    // Shortest distance across the discontinuity at ±180°.
    private static func delta(_ radians: Double) -> Double {
        atan2(sin(radians), cos(radians)) * 180 / .pi
    }

    /// Feed Core Motion attitude in radians, time in monotonic seconds and
    /// gravity-free acceleration magnitude in g. A new filter recenters.
    mutating func sample(roll: Double, pitch: Double, acceleration: Double, time: TimeInterval) -> (Pose, Bool)? {
        guard roll.isFinite, pitch.isFinite, acceleration.isFinite, time.isFinite,
              time >= centeredAt else { return nil }
        let interval = lastSample.map { time - $0 } ?? 1.0 / 60.0
        // Hardware requests 60 Hz. Allow a little timestamp jitter so a
        // nominal 60 Hz stream doesn't collapse to 30 Hz.
        guard interval >= 0.015 else { return nil }
        lastSample = time

        let reference = neutral ?? (roll: roll, pitch: pitch)
        neutral = reference
        let pose = Pose(roll: Self.delta(roll - reference.roll),
                        pitch: Self.delta(reference.pitch - pitch),
                        dt: interval <= 0.2 ? interval : 1.0 / 30.0)

        // A sustained impact or shake must settle before the next click.
        let impact = acceleration > 1.10 && tapArmed
        if acceleration < 0.65 { tapArmed = true }
        if impact { tapArmed = false }
        let tapped = impact && time >= ignoreKnocksUntil && time - (lastTap ?? -.infinity) >= 0.25
        if tapped { lastTap = time }
        return (pose, tapped)
    }
}

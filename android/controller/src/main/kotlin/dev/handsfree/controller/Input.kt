package dev.handsfree.controller

import kotlin.math.sqrt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

data class Tilt(val roll: Double = 0.0, val pitch: Double = 0.0, val dt: Double = 0.0)

private const val FRAME_NS = 1_000_000_000L / 60
private const val EARLY_NS = 1_750_000L

class Motion {
    private var centerRoll = 0.0
    private var centerPitch = 0.0
    private var lastSample: Long? = null
    private var nextSample = 0L
    private var impulse = false
    private var lastTap: Long? = null

    fun recenter() {
        lastSample = null
        nextSample = 0L
        impulse = false
        lastTap = null
    }

    // getOrientation returns [azimuth, pitch, roll] radians. With the display
    // axes remapped to the display, right-edge-down and top-edge-down stay positive.
    fun sample(orientation: FloatArray, nanos: Long): Tilt? {
        val roll = Math.toDegrees(orientation[2].toDouble())
        val pitch = Math.toDegrees(orientation[1].toDouble())
        if (!roll.isFinite() || !pitch.isFinite()) return null
        val previous = lastSample
        if (previous != null && (nanos < nextSample - EARLY_NS || nanos - previous < FRAME_NS / 2)) return null
        if (previous == null) {
            centerRoll = roll
            centerPitch = pitch
        }
        val seconds = previous?.let { (nanos - it) / 1e9 } ?: 1.0 / 60
        // Preserve the 60 Hz phase across slightly early or late samples.
        // After missing a whole interval, restart without a catch-up burst.
        val anchor = if (previous == null || nanos - nextSample >= FRAME_NS) nanos else nextSample
        nextSample = anchor + FRAME_NS
        lastSample = nanos
        return Tilt(
            roll = shortest(roll - centerRoll),
            pitch = shortest(pitch - centerPitch),
            dt = seconds.takeIf { it in 0.0005..0.2 } ?: 1.0 / 30
        )
    }

    private fun shortest(degrees: Double) = (degrees + 540.0) % 360.0 - 180.0

    // Linear acceleration excludes gravity. Hysteresis prevents one sustained
    // impulse or a ringing sensor from producing repeated clicks.
    fun tap(x: Float, y: Float, z: Float, nanos: Long): Boolean {
        if (lastSample == null) return false
        val g = sqrt((x * x + y * y + z * z).toDouble()) / 9.80665
        if (!g.isFinite()) return false
        if (g < 0.65) impulse = false
        if (impulse || g <= 1.10) return false
        impulse = true
        val previous = lastTap
        if (previous != null && nanos - previous < 250_000_000) return false
        lastTap = nanos
        return true
    }
}

/** One instance per utterance. Repeated identical hypotheses don't reset the timer. */
class Utterance(private val scope: CoroutineScope, private val complete: (String?) -> Unit) {
    private var partial = ""
    private var closed = false
    private var stable: Job? = null

    fun update(text: String) {
        if (closed || text.trim() == partial) return
        partial = text.trim()
        stable?.cancel()
        // Never confirm a send from a potentially incomplete transcript.
        if (partial.isBlank() || partial.trim { !it.isLetterOrDigit() }.equals("confirm send", true)) return
        stable = scope.launch {
            delay(1_300)
            finish(partial)
        }
    }

    fun finish(final: String) {
        if (closed) return
        cancel()
        complete(final.trim().ifEmpty { null })
    }

    fun cancel() {
        stable?.cancel()
        closed = true
        partial = ""
    }
}

enum class Camera {
    OFF, STARTING, ON, STOPPING;

    val pending get() = this == STARTING || this == STOPPING

    fun onReply(reply: Reply): Camera = when {
        reply.confirmsStop -> OFF
        // EOF and a simultaneous disable can each send gestures_off. A second
        // off from that playback must not erase a new pending enable.
        reply.ok && reply.result == "gestures_off" && this != STARTING -> OFF
        this == STOPPING -> STOPPING // Wait for the explicit disable acknowledgment.
        reply.result == "gestures_unavailable" || reply.error == "camera_unavailable" ||
            reply.error == "gestures_unavailable" -> OFF
        reply.ok && reply.result == "gestures_on" && this == STARTING -> ON
        else -> this
    }
}

package dev.handsfree.controller

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

@OptIn(ExperimentalCoroutinesApi::class)
class InputTest {
    private val motion = Motion()
    private fun orientation(roll: Double, pitch: Double) = floatArrayOf(
        1.2f, Math.toRadians(pitch).toFloat(), Math.toRadians(roll).toFloat()
    )

    @Test fun firstReadingAndRecenterAreNeutral() {
        val neutral = orientation(35.0, -22.0)
        assertEquals(Tilt(dt = 1.0 / 60), motion.sample(neutral, 0))
        val tilt = assertNotNull(motion.sample(orientation(48.0, -15.0), 20_000_000))
        assertEquals(13.0, tilt.roll, 0.001)
        assertEquals(7.0, tilt.pitch, 0.001)
        assertEquals(0.02, tilt.dt)
        motion.recenter()
        assertEquals(Tilt(dt = 1.0 / 60), motion.sample(orientation(-12.0, 15.0), 30_000_000))
    }

    @Test fun axesMatchRemappedScreenCoordinates() {
        motion.sample(orientation(0.0, 0.0), 0)
        listOf(17.0 to 0.0, -17.0 to 0.0, 0.0 to 17.0, 0.0 to -17.0).forEachIndexed { i, (x, y) ->
            val tilt = assertNotNull(motion.sample(orientation(x, y), (i + 1) * 20_000_000L))
            assertEquals(x, tilt.roll, 0.001)
            assertEquals(y, tilt.pitch, 0.001)
        }
    }

    @Test fun turningThePhoneFlatWithoutRotatingTheDisplayPreservesCalibration() {
        val pose = orientation(20.0, -15.0)
        motion.sample(pose, 0)
        for ((index, yaw) in listOf(0f, 1.57f, 3.14f, -3.14f, -1.57f).withIndex()) {
            pose[0] = yaw
            assertEquals(Tilt(dt = 0.02), motion.sample(pose, (index + 1) * 20_000_000L))
        }
        val sample = assertNotNull(motion.sample(orientation(24.0, -20.0), 120_000_000))
        assertEquals(4.0, sample.roll, 0.001)
        assertEquals(-5.0, sample.pitch, 0.001)
    }

    @Test fun shortestArcAndLongGapFallback() {
        motion.sample(orientation(179.0, 0.0), 0)
        val tilt = assertNotNull(motion.sample(orientation(-179.0, 0.0), 300_000_000))
        assertEquals(2.0, tilt.roll, 0.001)
        assertEquals(1.0 / 30, tilt.dt)
    }

    @Test fun dropsInvalidOversampledAndOutOfOrderValues() {
        assertNull(motion.sample(orientation(Double.NaN, 0.0), 0))
        val flat = orientation(0.0, 0.0)
        val samples = (0..999).count { motion.sample(flat, it * 1_000_000L) != null }
        assertTrue(samples in 59..61)
        assertNull(motion.sample(flat, 100))
    }

    @Test fun nominalSixtyHertzSurvivesSensorJitterWithoutBursts() {
        val flat = orientation(0.0, 0.0)
        // Alternating 15.5 and 17.833 ms intervals average 60 Hz.
        val received = (0 until 120).count { index ->
            val nanos = 1_000_000_000L + index / 2 * 33_333_333L + index % 2 * 15_500_000L
            motion.sample(flat, nanos) != null
        }
        assertEquals(120, received)
        assertNotNull(motion.sample(flat, 4_000_000_000L))
        assertNull(motion.sample(flat, 4_001_000_000L))
    }

    @Test fun sustainedImpulseSendsOnlyOnceAndRespectsCooldown() {
        fun impulse(ms: Long, value: Float = 12f) = motion.tap(0f, value, 0f, ms * 1_000_000)
        assertFalse(impulse(0))
        motion.sample(orientation(0.0, 0.0), 0)
        assertFalse(impulse(1, 10f))
        assertTrue(impulse(2))
        assertFalse(impulse(3, 0f))
        assertFalse(impulse(151))
        assertFalse(impulse(350))
        assertFalse(impulse(360, 0f))
        assertTrue(impulse(361))
        motion.recenter()
        assertFalse(impulse(900))
    }

    @Test fun cameraOnlyTurnsOnForAnExpectedAck() {
        val on = Reply.parse("""{"ok":true,"result":"gestures_on"}""")!!
        val fail = Reply.parse("""{"ok":false,"error":"camera_unavailable"}""")!!
        val off = Reply.parse("""{"ok":true,"result":"gestures_off"}""")!!
        assertTrue(Camera.STARTING.pending)
        assertTrue(Camera.STOPPING.pending)
        assertFalse(Camera.ON.pending)
        assertFalse(Camera.OFF.pending)
        assertEquals(Camera.ON, Camera.STARTING.onReply(on))
        assertEquals(Camera.OFF, Camera.ON.onReply(fail))
        assertEquals(Camera.OFF, Camera.OFF.onReply(on))
        assertEquals(Camera.STOPPING, Camera.STOPPING.onReply(on))
        assertEquals(Camera.OFF, Camera.STOPPING.onReply(off))
    }

    @Test fun delayedCameraShutdownCannotCancelTheNextStart() {
        val off = Reply.parse("""{"ok":true,"result":"gestures_off"}""")!!
        val on = Reply.parse("""{"ok":true,"result":"gestures_on"}""")!!
        val lost = Reply.parse("""{"ok":false,"result":"gestures_unavailable","error":"camera_unavailable"}""")!!
        // The video can end while an explicit disable is in flight.
        assertEquals(Camera.OFF, Camera.STOPPING.onReply(off))
        assertFalse(off.updatesActivity(false, Camera.STARTING))
        assertFalse(lost.updatesActivity(false, Camera.STOPPING))
        assertTrue(off.updatesActivity(false, Camera.ON))
        assertTrue(lost.updatesActivity(false, Camera.STARTING))
        val restarting = Camera.STARTING.onReply(off)
        assertEquals(Camera.STARTING, restarting)
        assertEquals(Camera.ON, restarting.onReply(on))
        assertEquals(Camera.OFF, Camera.ON.onReply(off))
        assertEquals(Camera.STOPPING, Camera.STOPPING.onReply(lost))
        assertEquals(Camera.OFF, Camera.STARTING.onReply(lost))
    }

    @Test fun stoppingMotionSuppressesLateCenterAndTiltFeedback() {
        val centered = Reply.parse("""{"ok":true,"result":"motion_started"}""")!!
        val dropped = Reply.parse("""{"ok":true,"result":"tilt_angles_ok","dropped":true}""")!!
        assertTrue(centered.updatesActivity(true, Camera.OFF))
        assertFalse(centered.updatesActivity(false, Camera.OFF))
        assertFalse(dropped.updatesActivity(false, Camera.ON))
        assertFalse(dropped.updatesActivity(true, Camera.OFF))
    }

    @Test fun unsuccessfulStopIsNotAnAcknowledgment() {
        val failed = Reply.parse("""{"ok":false,"result":"inputs_stopped","error":"action_failed"}""")!!
        assertFalse(failed.confirmsStop)
        assertEquals(Camera.STOPPING, Camera.STOPPING.onReply(failed))
        assertEquals(Camera.ON, Camera.ON.onReply(failed))
    }

    @Test fun stablePartialAndFinalNeverBothSend() = runTest {
        val sent = mutableListOf<String?>()
        val voice = Utterance(this) { sent.add(it) }
        voice.update("new")
        advanceTimeBy(500)
        voice.update("new tab")
        advanceTimeBy(900)
        voice.update("  new tab  ")
        advanceTimeBy(399)
        assertTrue(sent.isEmpty())
        advanceTimeBy(2)
        voice.finish("new tab")
        voice.update("new tab")
        assertEquals(listOf<String?>("new tab"), sent)
    }

    @Test fun finalOverridesPartialAndCancellationDropsSpeech() = runTest {
        val sent = mutableListOf<String?>()
        val voice = Utterance(this) { sent.add(it) }
        voice.update("next")
        voice.finish(" next tab ")
        val cancelled = Utterance(this) { sent.add(it) }
        cancelled.update("open")
        cancelled.cancel()
        cancelled.finish("open mail")
        advanceTimeBy(1_500)
        assertEquals(listOf<String?>("next tab"), sent)
    }

    @Test fun sendingEmailCanOnlyBeConfirmedByFinalSpeech() = runTest {
        val sent = mutableListOf<String?>()
        val voice = Utterance(this) { sent.add(it) }
        voice.update("Confirm send!")
        advanceTimeBy(2_000)
        voice.update("“Confirm send”")
        advanceTimeBy(2_000)
        assertTrue(sent.isEmpty())
        voice.finish("Confirm send.")
        assertEquals(listOf<String?>("Confirm send."), sent)
    }
}

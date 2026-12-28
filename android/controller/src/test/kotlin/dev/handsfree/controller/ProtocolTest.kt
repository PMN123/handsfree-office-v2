package dev.handsfree.controller

import kotlinx.serialization.json.Json
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

internal const val greeting =
    """{"type":"hello","from":"server","ok":true,"protocol":2,"pairing_required":true,"preview":true}"""
internal const val ack = """{"type":"hello_ack","ok":true,"protocol":2,"preview":true}"""

class ProtocolTest {
    @Test fun endpointsArePrivateLiteralIpv4Only() {
        listOf("10.0.2.2", "127.0.0.1", "192.168.1.23", "172.16.1.2", "172.31.5.4").forEach {
            assertTrue(privateAddress(it), it)
        }
        listOf("172.15.0.1", "172.32.0.1", "127.0.0.2", "8.8.8.8", "localhost", "10.00.0.1",
            "10.0.0.1:8765", "10.0.0.1/", "10.0.0.256", "10.0.2.2@other", "::1", "10..1.2").forEach {
            assertFalse(privateAddress(it), it)
        }
        assertTrue(validCode("012345"))
        listOf("12345", "0123456", " 12345", "01234x", "١٢٣٤٥٦").forEach { assertFalse(validCode(it), it) }
    }

    @Test fun incompatibleOrMalformedHelloNeverAuthorizesPairing() {
        assertTrue(Reply.parse(greeting)!!.validGreeting)
        listOf(
            greeting.replace("2", "1"), greeting.replace("2", "\"2\""),
            greeting.replace("server", "client"), greeting.replace("true", "\"true\""),
            greeting.replace("preview", "missing"), greeting.replace("pairing_required", "missing"),
            greeting.replace("hello", "hello_ack"), greeting.replace("true", "false")
        ).forEach { assertFalse(Reply.parse(it)?.validGreeting == true, it) }
        assertTrue(Reply.parse(ack)!!.validAck)
        assertFalse(Reply.parse(ack.replace("preview", "missing"))!!.validAck)
        listOf("null", "[]", "{}", "}", "invalid", "x".repeat(16_385)).forEach { assertNull(Reply.parse(it)) }
    }

    @Test fun replayIsOptInOnlyOnAPreviewAcknowledgment() {
        val replay = ack.dropLast(1) + ""","mock_camera":true}"""
        assertTrue(Reply.parse(replay)!!.mockCamera)
        assertFalse(Reply.parse(ack)!!.mockCamera)
        assertFalse(Reply.parse(ack.dropLast(1) + ""","mock_camera":"true"}""")!!.mockCamera)
        assertFalse(Reply.parse(greeting.dropLast(1) + ""","mock_camera":true}""")!!.mockCamera)
        assertFalse(Reply.parse(replay.replace("\"preview\":true", "\"preview\":false"))!!.mockCamera)
        assertFalse(Reply.parse(replay.replace("\"protocol\":2", "\"protocol\":1"))!!.mockCamera)
    }

    @Test fun cameraSettingsAreFreshOnlyOnSuccessfulStartup() {
        val full = """{"ok":true,"result":"gestures_on","require_fist":true,"point_scroll":true,"enabled_count":2}"""
        assertEquals(GestureSettings(true, true, 2), Reply.parse(full)!!.gestureSettings)
        assertEquals(GestureSettings(enabledCount = 0),
            Reply.parse("""{"ok":true,"result":"gestures_on","enabled_count":0}""")!!.gestureSettings)
        assertEquals(GestureSettings(), Reply.parse("""{"ok":true,"result":"gestures_on"}""")!!.gestureSettings)
        assertNull(Reply.parse(full.replaceFirst("true", "false"))!!.gestureSettings)
        for (other in listOf("gestures_off", "inputs_stopped", "gestures_unavailable", "next_tab")) {
            assertNull(Reply.parse(full.replace("gestures_on", other))!!.gestureSettings)
        }
    }

    @Test fun cameraMetadataRequiresBooleansAndAnIntegerBetweenZeroAndSeven() {
        fun reply(key: String, value: String) =
            Reply.parse("""{"ok":true,"result":"gestures_on","$key":$value}""")
        for (count in 0..7) assertEquals(count, reply("enabled_count", "$count")!!.gestureSettings?.enabledCount)
        for (value in listOf("-1", "8", "2.0", "\"2\"", "false", "null", "[]")) {
            assertNull(reply("enabled_count", value), value)
        }
        for (flag in listOf("require_fist", "point_scroll")) {
            assertEquals(GestureSettings(), reply(flag, "false")!!.gestureSettings)
            for (value in listOf("null", "1", "\"true\"", "[]")) assertNull(reply(flag, value))
        }
    }

    @Test fun framesMatchWireContractExactly() {
        fun same(frame: Frame, expected: String) {
            assertEquals(Json.parseToJsonElement(expected), Json.parseToJsonElement(frame.payload))
        }
        same(Frame.hello("012345"), """{"type":"hello","code":"012345"}""")
        same(Frame.command("new tab"), """{"type":"command","text":"new tab"}""")
        same(Frame.stopAll(), """{"type":"gesture","kind":"stop_all"}""")
        same(Frame.click(), """{"type":"gesture","kind":"tap"}""")
        same(Frame.start(), """{"type":"gesture","kind":"motion_started"}""")
        same(Frame.camera(false), """{"type":"gesture","kind":"gestures_toggle","enabled":false}""")
        same(Frame.tilt(Tilt(15.0, -2.5, 0.017)),
            """{"type":"gesture","kind":"tilt_angles","roll_deg":15.0,"pitch_deg":-2.5,"dt":0.017}""")
    }

    @Test fun retryBackoffCapsAtSixSeconds() {
        assertEquals(listOf(500L, 1000L, 2000L, 4000L, 6000L, 6000L),
            (0..5).map(ControllerSocket::retryDelay))
    }
}

package dev.handsfree.controller

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

private val octet = Regex("0|[1-9][0-9]{0,2}")

fun privateAddress(host: String): Boolean {
    val parts = host.split('.')
    if (parts.size != 4 || parts.any { !octet.matches(it) || it.toInt() > 255 }) return false
    val (first, second) = parts.map(String::toInt)
    return first == 10 || first == 172 && second in 16..31 ||
        first == 192 && second == 168 || host == "127.0.0.1"
}

fun validCode(code: String) = code.length == 6 && code.all { it in '0'..'9' }

/** Logs use the frame tag only. Keep the secret and dictated text out of toString(). */
class Frame private constructor(internal val tag: String, internal val payload: String) {
    companion object {
        internal fun hello(code: String) = Frame("hello", buildJsonObject {
            put("type", "hello")
            put("code", code)
        }.toString())

        fun command(text: String) = Frame("command", buildJsonObject {
            put("type", "command")
            put("text", text)
        }.toString())

        fun start() = gesture("motion_started")
        fun stopAll() = gesture("stop_all")
        fun click() = gesture("tap")
        fun camera(enabled: Boolean) = gesture("gestures_toggle", "enabled" to JsonPrimitive(enabled))
        fun tilt(sample: Tilt) = gesture(
            "tilt_angles",
            "roll_deg" to JsonPrimitive(sample.roll),
            "pitch_deg" to JsonPrimitive(sample.pitch),
            "dt" to JsonPrimitive(sample.dt)
        )

        private fun gesture(kind: String, vararg args: Pair<String, JsonPrimitive>) =
            Frame(kind, buildJsonObject {
                put("type", "gesture")
                put("kind", kind)
                args.forEach { (key, value) -> put(key, value) }
            }.toString())
    }
}

/** Snapshot at camera startup. The desktop can change it between starts. */
data class GestureSettings(
    val requireFist: Boolean = false,
    val pointScroll: Boolean = false,
    val enabledCount: Int = 7
)

data class Reply(
    val ok: Boolean,
    val type: String?,
    val result: String?,
    val error: String?,
    val preview: Boolean?,
    val validGreeting: Boolean,
    val validAck: Boolean,
    val mockCamera: Boolean = false,
    val gestureSettings: GestureSettings? = null
) {
    val confirmsStop get() = ok && result == "inputs_stopped"

    /** Keep delayed feedback from overwriting a more recent local action. */
    fun updatesActivity(motionActive: Boolean, camera: Camera): Boolean = when (result ?: error) {
        "tilt_angles_ok" -> false
        "motion_started" -> motionActive
        "gestures_on", "gestures_off", "gestures_unavailable", "camera_unavailable" ->
            camera.onReply(this) != camera
        else -> true
    }

    companion object {
        fun parse(text: String): Reply? {
            if (text.length > 16_384) return null
            val json = try {
                Json.parseToJsonElement(text) as? JsonObject ?: return null
            } catch (_: SerializationException) {
                return null
            }
            fun string(key: String) = (json[key] as? JsonPrimitive)?.takeIf { it.isString }?.content
            fun bool(key: String) = (json[key] as? JsonPrimitive)?.takeUnless { it.isString }?.booleanOrNull
            val ok = bool("ok") ?: return null
            val type = string("type")
            val result = string("result")
            val preview = bool("preview")
            val v2 = ok && preview != null && json["protocol"] == JsonPrimitive(2)
            val ack = v2 && type == "hello_ack"
            val settings = if (ok && result == "gestures_on") {
                val count = json["enabled_count"] ?: JsonPrimitive(7)
                GestureSettings(
                    requireFist = if ("require_fist" in json) bool("require_fist") ?: return null else false,
                    pointScroll = if ("point_scroll" in json) bool("point_scroll") ?: return null else false,
                    enabledCount = (0..7).firstOrNull { count == JsonPrimitive(it) } ?: return null
                )
            } else null
            return Reply(
                ok, type, result, string("error"), preview,
                validGreeting = v2 && type == "hello" && string("from") == "server" &&
                    bool("pairing_required") == true,
                validAck = ack,
                // Never hide the physical camera warning on a live or older server.
                mockCamera = ack && preview == true && bool("mock_camera") == true,
                gestureSettings = settings
            )
        }
    }
}

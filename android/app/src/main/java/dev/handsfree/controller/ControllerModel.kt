package dev.handsfree.controller

import android.app.Application
import android.content.Context
import android.os.SystemClock
import android.view.Display
import androidx.core.content.edit
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

internal data class ControllerState(
    val host: String,
    val available: Boolean = false,
    val connection: Connection = Connection(),
    val stopping: Boolean = false,
    val motion: Boolean = false,
    val tapAvailable: Boolean = true,
    val listening: Boolean = false,
    val camera: Camera = Camera.OFF,
    val gestureSettings: GestureSettings? = null,
    val sample: Tilt = Tilt(),
    val clicks: Int = 0,
    val lastResult: String = "—",
    val activity: String = "Ready for input"
) {
    val paired get() = connection.phase == Phase.PAIRED
    val active get() = listening || motion || camera != Camera.OFF
    val ready get() = paired && !stopping
}

internal class ControllerModel(app: Application) : AndroidViewModel(app), ControllerSocket.Observer {
    private val settings = app.getSharedPreferences("controller", Context.MODE_PRIVATE)
    private val mutable = MutableStateFlow(ControllerState(settings.getString("host", null).orEmpty()))
    val state = mutable.asStateFlow()
    private var link: ControllerSocket? = null
    private var permissionRequested = false
    private var cameraTimeout: Job? = null
    private var motionTimeout: Job? = null
    private var lastDisplay = 0L
    private var suppressUntil = 0L
    private val motion = MotionReader(app, ::tilt, onRotation = {
        stopMotion("Display changed. Tap Start motion to recalibrate.")
    }) {
        if (SystemClock.elapsedRealtime() >= suppressUntil) click()
    }
    private val voice = VoiceReader(app, viewModelScope, ::sendSpeech, ::voiceError)

    fun attach(socket: ControllerSocket) {
        link = socket
        mutable.update { it.copy(available = true) }
    }

    fun detach() {
        disconnect()
        link = null
        mutable.update { it.copy(available = false) }
    }

    fun connect(host: String, code: String, requestAccess: () -> Unit) {
        if (mutable.value.connection.phase != Phase.OFFLINE) return
        if (!privateAddress(host) || !validCode(code)) return
        mutable.update { it.copy(host = host) }
        link?.connect(host, code, this, requestAccess)
    }

    fun onNetworkPermission(granted: Boolean) {
        link?.onNetworkPermission(granted)
    }

    fun confirmComputer(id: ComputerId) {
        link?.confirmComputer(id)
    }

    fun onDisplayChanged(display: Display?) {
        if (mutable.value.motion) motion.checkDisplay(display)
    }

    fun recheckNetworkAccess() {
        link?.recheckNetworkAccess()
    }

    fun disconnect() {
        stopLocal()
        link?.disconnect()
        mutable.update { ControllerState(it.host, available = it.available) }
    }

    override fun onCleared() = detach()

    override fun onConnection(connection: Connection) {
        if (connection.phase != Phase.PAIRED) stopLocal()
        else settings.edit { putString("host", mutable.value.host) }
        mutable.update { ControllerState(it.host, available = true, connection = connection) }
    }

    override fun onReply(reply: Reply) {
        val current = mutable.value
        if (!reply.updatesActivity(current.motion, current.camera)) return
        val result = reply.error ?: reply.result ?: return
        if (mutable.value.motion && (result == "action_failed" || result == "invalid_gesture")) {
            stopMotion()
        }
        val camera = current.camera.onReply(reply)
        val settings = if (camera == Camera.ON) reply.gestureSettings ?: current.gestureSettings else null
        if (!camera.pending) cameraTimeout?.cancel()
        // Some older command handlers include user-provided text in their result.
        val status = if (result.matches(Regex("[a-z0-9_:.-]{1,60}"))) result else "response_received"
        mutable.update {
            it.copy(camera = camera, gestureSettings = settings, stopping = false,
                lastResult = status, activity = activityLabel(status, it.connection.mockCamera))
        }
    }

    private fun stopMotion(message: String = "Motion stopped") {
        motion.stop()
        motionTimeout?.cancel()
        mutable.update { it.copy(motion = false, sample = Tilt(), activity = message) }
    }

    fun toggleMotion(display: Display?) {
        if (!mutable.value.ready) return
        if (mutable.value.motion) return stopMotion()
        val started = try {
            motion.start(display)
        } catch (_: SecurityException) {
            motion.stop()
            false
        }
        if (!started) {
            mutable.update { it.copy(activity = "Motion sensor unavailable. You can still use Click.") }
            return
        }
        mutable.update { it.copy(motion = true, tapAvailable = motion.tapAvailable) }
        recenter()
    }

    fun recenter() {
        if (!mutable.value.motion) return
        motion.recenter()
        lastDisplay = 0
        mutable.update { it.copy(sample = Tilt(), activity = "Centering…") }
        if (link?.send(Frame.start()) != true) return
        motionTimeout?.cancel()
        motionTimeout = viewModelScope.launch {
            delay(3_000)
            if (mutable.value.sample.dt == 0.0) {
                motion.stop()
                mutable.update { it.copy(motion = false, activity = "No motion data. Check sensor access.") }
            }
        }
    }

    private fun tilt(sample: Tilt) {
        if (!mutable.value.motion || link?.send(Frame.tilt(sample)) != true) return
        val now = SystemClock.elapsedRealtime()
        if (now - lastDisplay >= 50) {
            lastDisplay = now
            mutable.update { it.copy(sample = sample) }
        }
    }

    // Pressing Stop or another touchscreen control can itself jostle the phone.
    fun touchscreen(active: Boolean) {
        suppressUntil = if (active) Long.MAX_VALUE else SystemClock.elapsedRealtime() + 250
    }

    fun click() {
        if (mutable.value.ready && link?.send(Frame.click()) == true) mutable.update { it.copy(clicks = it.clicks + 1) }
    }

    fun toggleVoice(granted: Boolean, requestPermission: () -> Unit) {
        if (!mutable.value.ready) return
        when {
            mutable.value.listening -> {
                voice.stop()
                voiceError("Voice stopped")
            }
            granted -> startVoice()
            else -> {
                permissionRequested = true
                requestPermission()
            }
        }
    }

    fun onPermission(granted: Boolean) {
        if (!permissionRequested || !mutable.value.ready) return
        permissionRequested = false
        if (granted) startVoice() else voiceError("Allow microphone access in Android Settings to use Voice.")
    }

    private fun startVoice() {
        mutable.update { it.copy(listening = true, activity = "Listening for one command…") }
        voice.start()
    }

    private fun sendSpeech(text: String) {
        mutable.update { it.copy(listening = false, activity = "Sending command…") }
        link?.send(Frame.command(text))
    }

    private fun voiceError(message: String) {
        mutable.update { it.copy(listening = false, activity = message) }
    }

    fun toggleCamera() {
        if (!mutable.value.ready || mutable.value.camera.pending) return
        val enable = mutable.value.camera == Camera.OFF
        if (link?.send(Frame.camera(enable)) != true) return
        mutable.update { it.copy(camera = if (enable) Camera.STARTING else Camera.STOPPING, gestureSettings = null) }
        cameraTimeout?.cancel()
        cameraTimeout = viewModelScope.launch {
            delay(15_000)
            // Fail closed if the computer cannot confirm the actual camera state.
            link?.disconnect(if (mutable.value.connection.mockCamera) "replay_timeout" else "camera_timeout")
        }
    }

    fun stopAll() {
        if (!mutable.value.ready) return
        stopLocal()
        if (link?.send(Frame.stopAll()) != true) return
        mutable.update {
            it.copy(stopping = true, motion = false, sample = Tilt(), listening = false,
                camera = if (it.camera == Camera.OFF) Camera.OFF else Camera.STOPPING,
                gestureSettings = null,
                activity = "Stopping inputs…")
        }
        cameraTimeout = viewModelScope.launch {
            delay(15_000)
            link?.disconnect("stop_timeout")
        }
    }

    private fun stopLocal() {
        cameraTimeout?.cancel()
        permissionRequested = false
        suppressUntil = 0L
        motionTimeout?.cancel()
        motion.stop()
        voice.stop()
    }
}

internal fun Camera.label(mockCamera: Boolean, settings: GestureSettings? = null): String = when (this) {
    Camera.OFF -> if (mockCamera) "Video replay off" else "Computer camera off"
    Camera.STARTING -> if (mockCamera) "Starting recording playback…" else "Starting camera…"
    Camera.ON -> (if (mockCamera) "Playing recording" else "Computer camera on") + when {
        settings?.enabledCount == 0 -> " · Tracking only"
        settings?.requireFist == true -> " · Fist lock"
        else -> ""
    }
    Camera.STOPPING -> if (mockCamera) "Stopping video replay…" else "Stopping camera…"
}

private fun activityLabel(result: String, mockCamera: Boolean) = when (result) {
    "gestures_on" -> Camera.ON.label(mockCamera)
    "gestures_off" -> Camera.OFF.label(mockCamera)
    "gestures_unavailable", "camera_unavailable" -> if (mockCamera) {
        "Can’t play the recording. Check the video file on your computer."
    } else "Check the computer camera and its permissions."
    "click_ok" -> "Click"
    "click_ignored" -> "Repeated click ignored"
    "motion_started" -> "Motion centered"
    "inputs_stopped" -> "Inputs stopped"
    "input_busy" -> "Computer busy. Try again or tap Stop all."
    "action_failed" -> "Action failed. Check the computer’s input permissions."
    "say_confirm_send" -> "Tap Listen. Say “confirm send” within 12 seconds."
    "nothing_to_confirm" -> "Nothing to confirm. Start a new send request."
    "command_not_recognized", "nlu_failed:llm_unavailable" -> "Command not recognized. Try “new tab”."
    else -> result.replace('_', ' ').replaceFirstChar { it.uppercase() }
}

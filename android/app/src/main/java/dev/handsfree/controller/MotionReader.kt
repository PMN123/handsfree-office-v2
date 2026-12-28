package dev.handsfree.controller

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.hardware.display.DisplayManager
import android.os.SystemClock
import android.view.Display
import android.view.Surface

/** Sensor events and the controller live on the main looper. */
internal class MotionReader(
    context: Context,
    private val tilt: (Tilt) -> Unit,
    private val onRotation: () -> Unit,
    private val click: () -> Unit
) : SensorEventListener, DisplayManager.DisplayListener {
    private val sensors = context.getSystemService(SensorManager::class.java)
    private val displays = context.getSystemService(DisplayManager::class.java)
    private val matrix = FloatArray(9)
    private val oriented = FloatArray(9)
    private val angles = FloatArray(3)
    private val motion = Motion()
    private var activeDisplay: Display? = null
    private var rotation = Surface.ROTATION_0
    private var startedAt = Long.MAX_VALUE
    var tapAvailable = false
        private set

    fun start(display: Display?): Boolean {
        stop()
        if (display?.isValid != true) return false
        val rotationSensor = sensors.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
            ?: sensors.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR)
            ?: return false
        rotation = display.rotation
        activeDisplay = display
        displays.registerDisplayListener(this, null)
        recenter()
        if (!sensors.registerListener(this, rotationSensor, 16_666)) {
            stop()
            return false
        }
        tapAvailable = sensors.getDefaultSensor(Sensor.TYPE_LINEAR_ACCELERATION)?.let {
            sensors.registerListener(this, it, 10_000)
        } ?: false
        return true
    }

    fun recenter() {
        startedAt = SystemClock.elapsedRealtimeNanos()
        motion.recenter()
    }

    fun stop() {
        startedAt = Long.MAX_VALUE
        sensors.unregisterListener(this)
        if (activeDisplay != null) displays.unregisterDisplayListener(this)
        activeDisplay = null
    }

    // A 180° flip changes the display rotation without necessarily changing
    // the activity configuration. Physical yaw alone never invalidates motion.
    override fun onDisplayChanged(displayId: Int) {
        if (activeDisplay?.displayId == displayId) checkDisplay(activeDisplay)
    }

    override fun onDisplayAdded(displayId: Int) = Unit

    override fun onDisplayRemoved(displayId: Int) {
        if (activeDisplay?.displayId == displayId) onRotation()
    }

    fun checkDisplay(display: Display?): Boolean {
        val active = activeDisplay ?: return false
        if (display?.isValid == true && display.displayId == active.displayId && display.rotation == rotation) return true
        onRotation()
        return false
    }

    override fun onSensorChanged(event: SensorEvent) {
        if (event.timestamp < startedAt || SystemClock.elapsedRealtimeNanos() - event.timestamp > 125_000_000) return
        // A sensor event may be queued ahead of the display listener. Block
        // both stale tilt and knock input until a fresh, explicit Start motion.
        if (!checkDisplay(activeDisplay)) return
        if (event.sensor.type == Sensor.TYPE_LINEAR_ACCELERATION) {
            val (x, y, z) = event.values
            if (motion.tap(x, y, z, event.timestamp)) click()
            return
        }
        SensorManager.getRotationMatrixFromVector(matrix, event.values)
        val (xAxis, yAxis) = when (rotation) {
            Surface.ROTATION_90 -> SensorManager.AXIS_Y to SensorManager.AXIS_MINUS_X
            Surface.ROTATION_180 -> SensorManager.AXIS_MINUS_X to SensorManager.AXIS_MINUS_Y
            Surface.ROTATION_270 -> SensorManager.AXIS_MINUS_Y to SensorManager.AXIS_X
            else -> SensorManager.AXIS_X to SensorManager.AXIS_Y
        }
        SensorManager.remapCoordinateSystem(matrix, xAxis, yAxis, oriented)
        SensorManager.getOrientation(oriented, angles)
        motion.sample(angles, event.timestamp)?.let(tilt)
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
}

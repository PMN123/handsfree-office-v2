package dev.handsfree.controller

import android.Manifest
import android.content.ComponentName
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.os.Bundle
import android.os.IBinder
import android.view.MotionEvent
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle

class MainActivity : ComponentActivity(), ServiceConnection {
    private val model by viewModels<ControllerModel>()
    private val network = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        model.onNetworkPermission(it)
    }
    private val microphone = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        model.onPermission(it)
    }
    private var bound = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val light = SystemBarStyle.light(android.graphics.Color.TRANSPARENT, android.graphics.Color.BLACK)
        enableEdgeToEdge(light, light)
        setContent {
            val state by model.state.collectAsStateWithLifecycle()
            LaunchedEffect(state.active) { window.decorView.keepScreenOn = state.active }
            HandsFree(
                state, model,
                onConnect = { host, code ->
                    model.connect(host, code) { localNetworkPermission?.let { network.launch(it) } }
                },
                onMotion = { model.toggleMotion(window.decorView.display) },
                onVoice = {
                    val granted = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    model.toggleVoice(granted) { microphone.launch(Manifest.permission.RECORD_AUDIO) }
                }
            )
        }
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> model.touchscreen(true)
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> model.touchscreen(false)
        }
        return super.dispatchTouchEvent(event)
    }

    override fun onStart() {
        super.onStart()
        bound = bindService(Intent(this, ControllerService::class.java), this, BIND_AUTO_CREATE)
    }

    override fun onServiceConnected(name: ComponentName, service: IBinder) {
        if (bound) model.attach((service as ControllerService.LocalBinder).link)
    }

    override fun onServiceDisconnected(name: ComponentName) = model.detach()

    // Compose relays out in place, keeping the pending comparison in memory.
    // The tilt calibration cannot safely carry over to another display rotation.
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        model.onDisplayChanged(window.decorView.display)
    }

    override fun onResume() {
        super.onResume()
        model.recheckNetworkAccess()
    }

    override fun onStop() {
        window.decorView.keepScreenOn = false
        model.detach()
        if (bound) unbindService(this)
        bound = false
        super.onStop()
    }
}

package dev.handsfree.controller

import android.Manifest
import android.app.Service
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Binder
import android.os.Build
import android.util.Log
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.cancel

internal val localNetworkPermission = if (Build.VERSION.SDK_INT >= 37) {
    Manifest.permission.ACCESS_LOCAL_NETWORK
} else null

/** A local, bound-only service. No background controller or notification. */
class ControllerService : Service() {
    private val scope = MainScope()
    private val socket = ControllerSocket(scope, ::canConnect) { event ->
        if (BuildConfig.DEBUG) Log.d("HFO/WS", event)
    }

    private fun canConnect(host: String) = canAccessHost(host, localNetworkPermission) {
        checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED
    }

    inner class LocalBinder : Binder() {
        val link get() = socket
    }

    override fun onBind(intent: Intent) = LocalBinder()

    override fun onDestroy() {
        socket.dispose()
        scope.cancel()
        super.onDestroy()
    }
}

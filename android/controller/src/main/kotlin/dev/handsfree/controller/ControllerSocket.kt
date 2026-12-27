package dev.handsfree.controller

import java.io.IOException
import java.net.Proxy
import java.security.GeneralSecurityException
import java.security.cert.CertificateException
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import okhttp3.Call
import okhttp3.Callback
import okhttp3.ConnectionSpec
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString

enum class Phase { OFFLINE, REQUESTING_ACCESS, CHECKING_ID, CONFIRMING_ID, CONNECTING, PAIRING, RETRYING, PAIRED }

/** Android versions before 17 lack this permission. The emulator's 10.0.2.2 is a LAN destination. */
fun canAccessHost(host: String, networkPermission: String?, granted: (String) -> Boolean) =
    host == "127.0.0.1" || networkPermission == null || granted(networkPermission)

data class Connection(
    val phase: Phase = Phase.OFFLINE,
    val preview: Boolean? = null,
    val error: String? = null,
    val mockCamera: Boolean = false,
    val computerId: ComputerId? = null
)

/**
 * Owns one controller session. All state changes and callbacks are serialized on
 * the caller's UI scope. OkHttp does network work on its own dispatcher.
 */
class ControllerSocket internal constructor(
    private val scope: CoroutineScope,
    private val log: (String) -> Unit,
    private val port: Int,
    private val canConnect: (String) -> Boolean
) {
    constructor(scope: CoroutineScope, canConnect: (String) -> Boolean, log: (String) -> Unit) :
        this(scope, log, 8765, canConnect)

    interface Observer {
        fun onConnection(connection: Connection)
        fun onReply(reply: Reply)
    }

    private val client = OkHttpClient.Builder()
        .proxy(Proxy.NO_PROXY)
        .connectionSpecs(listOf(ConnectionSpec.MODERN_TLS)) // TLS 1.3 and 1.2 only
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
        .connectTimeout(5, TimeUnit.SECONDS)
        .pingInterval(4, TimeUnit.SECONDS)
        .build()

    private var probe: Call? = null
    private var pendingId: ComputerId? = null
    private var confirmedId: ComputerId? = null
    private var socket: WebSocket? = null
    private var observer: Observer? = null
    private var phase = Phase.OFFLINE
    private var code = ""
    private var host = ""
    private var preview: Boolean? = null
    private var timer: Job? = null
    private var retries = 0
    private var pendingTilts = 0
    private var awaitingStop = false

    fun connect(host: String, code: String, observer: Observer, requestAccess: () -> Unit) {
        require(privateAddress(host) && validCode(code))
        disconnect()
        this.host = host
        this.code = code
        this.observer = observer
        // Only a manual Connect can launch the permission dialog. Keep the
        // code here in memory so cancellation and backgrounding discard it.
        if (canConnect(host)) discover() else {
            change(Phase.REQUESTING_ACCESS)
            requestAccess()
        }
    }

    fun onNetworkPermission(granted: Boolean) {
        if (phase != Phase.REQUESTING_ACCESS) return
        if (granted) discover() else disconnect("network_denied")
    }

    fun recheckNetworkAccess() {
        if (phase != Phase.OFFLINE && phase != Phase.REQUESTING_ACCESS && !canConnect(host)) {
            disconnect("network_denied")
        }
    }

    private fun discover() {
        if (!canConnect(host)) return disconnect("network_denied")
        val trust = ComputerProbe(host)
        val request = Request.Builder().url("https://$host:$port/").head().build()
        val attempt = try {
            client.withTrust(trust).newCall(request)
        } catch (_: GeneralSecurityException) {
            return disconnect("identity_unavailable")
        }
        attempt.timeout().timeout(8, TimeUnit.SECONDS)
        probe = attempt
        change(Phase.CHECKING_ID)
        attempt.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                scope.launch {
                    if (probe !== call) return@launch
                    probe = null
                    when {
                        !canConnect(host) -> disconnect("network_denied")
                        call.isCanceled() -> disconnect("identity_unavailable")
                        trust.candidate != null -> {
                            pendingId = trust.candidate
                            change(Phase.CONFIRMING_ID)
                        }
                        trust.receivedCertificate -> disconnect("identity_invalid")
                        else -> disconnect("identity_unavailable")
                    }
                }
            }

            override fun onResponse(call: Call, response: Response) {
                // The probe must always fail before an HTTP exchange.
                response.close()
                scope.launch {
                    if (probe === call) disconnect("identity_invalid")
                }
            }
        })
    }

    fun confirmComputer(id: ComputerId) {
        // Ignore a delayed tap from an older pairing attempt, even with the same ID.
        if (phase != Phase.CONFIRMING_ID || pendingId !== id) return
        pendingId = null
        confirmedId = id
        open()
    }

    private fun open() {
        if (!canConnect(host)) return disconnect("network_denied")
        val id = confirmedId ?: return disconnect("identity_invalid")
        val pinned = try {
            id.pinnedClient(client)
        } catch (_: GeneralSecurityException) {
            return disconnect("identity_invalid")
        } catch (_: IOException) {
            return disconnect("identity_unavailable")
        }
        change(Phase.CONNECTING)
        val request = Request.Builder().url("wss://$host:$port/").build()
        socket = pinned.newWebSocket(request, listener)
        timer = scope.launch {
            delay(8_000)
            // A silent transport can recover. A malformed greeting is handled
            // separately, before disclosing the pairing code.
            retry()
        }
    }

    private val listener = object : WebSocketListener() {
        override fun onMessage(webSocket: WebSocket, text: String) {
            scope.launch {
                if (webSocket === socket) receive(Reply.parse(text))
            }
        }

        override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
            scope.launch {
                if (webSocket === socket) disconnect("incompatible_server")
            }
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            scope.launch {
                if (webSocket !== socket) return@launch
                when {
                    code == 1000 && reason == "session_ended" -> disconnect("session_ended")
                    code == 1008 -> disconnect(if (phase == Phase.PAIRED) "session_ended" else "pairing_failed")
                    else -> retry()
                }
            }
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            scope.launch {
                if (webSocket !== socket) return@launch
                when {
                    !canConnect(host) -> disconnect("network_denied")
                    t is SSLHandshakeException || t is SSLPeerUnverifiedException ||
                        t.cause is CertificateException -> disconnect("identity_changed")
                    response != null -> disconnect("incompatible_server")
                    else -> retry()
                }
            }
        }
    }

    private fun receive(reply: Reply?) {
        if (reply == null) return disconnect("incompatible_server")
        if (!reply.ok && reply.error == "disconnected") return disconnect("session_ended")
        if (!reply.ok && reply.error in terminalErrors) return disconnect(reply.error)
        when (phase) {
            Phase.CONNECTING -> {
                if (!reply.validGreeting) return disconnect("incompatible_server")
                if (!canConnect(host)) return disconnect("network_denied")
                preview = reply.preview
                change(Phase.PAIRING)
                write(Frame.hello(code))
            }
            Phase.PAIRING -> {
                if (!reply.validAck || reply.preview != preview) return disconnect("incompatible_server")
                if (!canConnect(host)) return disconnect("network_denied")
                timer?.cancel()
                retries = 0
                change(Phase.PAIRED, mockCamera = reply.mockCamera)
            }
            Phase.PAIRED -> {
                if (reply.type == "hello" || reply.type == "hello_ack") {
                    return disconnect("incompatible_server")
                }
                // Stop all can overtake a pending command or camera startup.
                // Neither their replies nor interrupted input complete the stop.
                if (awaitingStop) {
                    if (!reply.confirmsStop) return
                    awaitingStop = false
                    pendingTilts = 0
                } else if (reply.confirmsStop) {
                    return // An old acknowledgment cannot reset a new stream.
                }
                // A dropped sample receives the same acknowledgment as a move.
                if (reply.result == "tilt_angles_ok" && pendingTilts > 0) pendingTilts--
                if (reply.error == "action_failed" || reply.error == "invalid_gesture") pendingTilts = 0
                observer?.onReply(reply)
            }
            else -> Unit
        }
    }

    fun send(frame: Frame): Boolean = phase == Phase.PAIRED && !awaitingStop && write(frame)

    private fun write(frame: Frame): Boolean {
        val current = socket ?: return false
        // Bound both the network queue and unacknowledged motion. The OS can
        // accept a write even when the desktop is still opening its camera.
        val tilt = frame.tag == "tilt_angles"
        if (tilt && (current.queueSize() > 0 || pendingTilts >= 2)) return false
        if (!current.send(frame.payload)) {
            retry()
            return false
        }
        if (tilt) pendingTilts++
        if (frame.tag == "stop_all") awaitingStop = true
        log("sent ${frame.tag}")
        return true
    }

    private fun retry() {
        if (!canConnect(host)) return disconnect("network_denied")
        clearTransport()
        change(Phase.RETRYING)
        timer = scope.launch {
            delay(retryDelay(retries++))
            open()
        }
    }

    private fun clearTransport() {
        timer?.cancel()
        val old = socket
        socket = null
        pendingTilts = 0
        awaitingStop = false
        old?.cancel()
        preview = null
    }

    fun disconnect(error: String? = null) {
        val old = probe
        probe = null
        old?.cancel()
        pendingId = null
        confirmedId = null
        clearTransport()
        retries = 0
        host = ""
        code = ""
        change(Phase.OFFLINE, error)
        observer = null
    }

    fun dispose() {
        disconnect()
        client.dispatcher.executorService.shutdown()
        client.connectionPool.evictAll()
    }

    private fun change(next: Phase, error: String? = null, mockCamera: Boolean = false) {
        phase = next
        log(next.name)
        observer?.onConnection(Connection(
            next, preview.takeIf { next == Phase.PAIRED }, error, mockCamera,
            pendingId.takeIf { next == Phase.CONFIRMING_ID }
        ))
    }

    companion object {
        private val terminalErrors = setOf("pairing_failed", "pairing_limited", "controller_busy")
        internal fun retryDelay(attempt: Int) = minOf(6_000L, 500L shl attempt.coerceIn(0, 4))
    }
}

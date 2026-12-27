package dev.handsfree.controller

import java.net.InetAddress
import java.net.ServerSocket
import java.security.MessageDigest
import java.util.HexFormat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

private fun testCertificate(ip: String = "127.0.0.1") = HeldCertificate.Builder()
    .ecdsa256().commonName("HandsFree computer").addSubjectAlternativeName(ip)

private fun MockWebServer.present(certificate: HeldCertificate) {
    val tls = HandshakeCertificates.Builder().heldCertificate(certificate).build()
    useHttps(tls.sslSocketFactory(), false)
}

/** Loopback-only integration tests run the same TLS and WebSocket transport as Android. */
class SocketTest {
    private class Pairing(scope: CoroutineScope, val server: MockWebServer) : ControllerSocket.Observer {
        val certificate = testCertificate().build()
        val log = mutableListOf<String>()
        // Simulate the OS grant independently of the test server's loopback IP.
        var granted = true
        var prompts = 0
        val link = ControllerSocket(scope, { log.add(it) }, server.port) { granted }
        val phases = Channel<Connection>(Channel.UNLIMITED)
        val replies = Channel<Reply>(Channel.UNLIMITED)
        val frames = Channel<String>(Channel.UNLIMITED)

        val peers = Channel<WebSocket>(Channel.UNLIMITED)

        fun endpoint(first: String? = greeting, response: String = ack, manual: Boolean = false) {
            server.enqueue(MockResponse().withWebSocketUpgrade(object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    if (manual) peers.trySend(webSocket)
                    if (first != null) webSocket.send(first)
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    frames.trySend(text)
                    if (manual && text != Frame.hello("012345").payload) return
                    when (text) {
                        Frame.hello("012345").payload -> webSocket.send(response)
                        Frame.stopAll().payload -> webSocket.send("""{"ok":true,"result":"inputs_stopped"}""")
                        Frame.click().payload -> webSocket.send("""{"ok":true,"result":"click_ok"}""")
                        Frame.camera(true).payload -> webSocket.close(1008, "test policy close")
                        Frame.camera(false).payload -> webSocket.close(1000, "session_ended")
                        Frame.start().payload -> webSocket.close(1001, "test network loss")
                    }
                }
            }))
        }

        fun connect() = link.connect("127.0.0.1", "012345", this) { prompts++ }

        suspend fun candidate(): ComputerId {
            expect(Phase.CHECKING_ID)
            return checkNotNull(expect(Phase.CONFIRMING_ID).computerId)
        }

        suspend fun start() {
            connect()
            if (granted) link.confirmComputer(candidate())
        }

        suspend fun expect(phase: Phase): Connection = phases.receive().also { assertEquals(phase, it.phase) }

        suspend fun paired(mockCamera: Boolean = false) {
            expect(Phase.CONNECTING)
            expect(Phase.PAIRING)
            val connected = expect(Phase.PAIRED)
            assertEquals(true, connected.preview)
            assertEquals(mockCamera, connected.mockCamera)
            assertEquals(Frame.hello("012345").payload, frames.receive())
        }

        override fun onConnection(connection: Connection) {
            phases.trySend(connection)
        }

        override fun onReply(reply: Reply) {
            replies.trySend(reply)
        }
    }

    private fun loopback(timeoutMs: Long = 6_000, test: suspend Pairing.() -> Unit) = runBlocking {
        MockWebServer().use { server ->
            server.start(InetAddress.getByName("127.0.0.1"), 0)
            val session = Pairing(this, server)
            server.present(session.certificate)
            try {
                withTimeout(timeoutMs) { session.test() }
            } finally {
                session.link.dispose()
            }
        }
    }

    @Test fun networkPermissionCoversPrivateHostsWhenSupportedAndBypassesLoopback() {
        val permission = "android.permission.ACCESS_LOCAL_NETWORK"
        for (host in listOf("10.0.2.2", "192.168.1.9", "172.16.0.5")) {
            assertTrue(canAccessHost(host, null) { error("No permission on Android 16 or earlier") })
            assertFalse(canAccessHost(host, permission) { false })
            assertTrue(canAccessHost(host, permission) { it == permission })
        }
        assertTrue(canAccessHost("127.0.0.1", permission) { error("Loopback needs no permission") })
    }

    @Test fun onlyManualConnectCanRequestAccessAndGrantOpensOnce() = loopback {
        endpoint()
        granted = false
        assertEquals(0, prompts)
        start()
        expect(Phase.REQUESTING_ACCESS)
        link.recheckNetworkAccess()
        assertEquals(1, prompts)
        assertEquals(0, server.requestCount)
        assertFalse(link.send(Frame.click()))
        granted = true
        link.onNetworkPermission(true)
        link.onNetworkPermission(true)
        link.confirmComputer(candidate())
        paired()
        assertEquals(1, server.requestCount)
        assertTrue(frames.tryReceive().isFailure)
    }

    @Test fun denialRevocationAndBackgroundingDuringPromptDiscardPairing() = loopback {
        granted = false
        for (reportedGrant in listOf(false, true)) {
            start()
            expect(Phase.REQUESTING_ACCESS)
            link.onNetworkPermission(reportedGrant)
            assertEquals("network_denied", expect(Phase.OFFLINE).error)
        }
        start()
        expect(Phase.REQUESTING_ACCESS)
        link.disconnect()
        expect(Phase.OFFLINE)
        granted = true
        link.onNetworkPermission(true)
        link.recheckNetworkAccess()
        assertEquals(3, prompts)
        assertEquals(0, server.requestCount)
        assertTrue(phases.tryReceive().isFailure)
        assertTrue(log.none { it.contains("012345") })
    }

    @Test fun revocationBeforeGreetingWithholdsTheCode() = loopback {
        endpoint(first = null, manual = true)
        start()
        expect(Phase.CONNECTING)
        val peer = peers.receive()
        granted = false
        assertTrue(peer.send(greeting))
        assertEquals("network_denied", expect(Phase.OFFLINE).error)
        assertTrue(log.none { it.startsWith("sent") })
        assertEquals(0, prompts)
    }

    @Test fun revocationOnResumeEndsPairingAndDoesNotRearmInputs() = loopback {
        endpoint()
        start()
        paired()
        granted = false
        link.recheckNetworkAccess()
        assertEquals("network_denied", expect(Phase.OFFLINE).error)
        granted = true
        link.recheckNetworkAccess()
        assertFalse(link.send(Frame.start()))
        assertTrue(phases.tryReceive().isFailure)
        assertEquals(0, prompts)
    }

    @Test fun revocationDuringBackoffBlocksRetryWithoutPrompting() = loopback {
        endpoint()
        start()
        paired()
        assertTrue(link.send(Frame.start()))
        expect(Phase.RETRYING)
        granted = false
        assertEquals("network_denied", expect(Phase.OFFLINE).error)
        assertEquals(1, server.requestCount)
        assertEquals(0, prompts)
    }

    @Test fun comparesTheLeafBeforeAnyHttpRequestAndCancelForgetsIt() = loopback {
        endpoint()
        connect()
        val id = candidate()
        val expected = HexFormat.of().withUpperCase().formatHex(
            MessageDigest.getInstance("SHA-256").digest(certificate.certificate.encoded)
        )
        assertEquals(expected, id.fingerprint)
        assertEquals(expected.take(16).chunked(4).joinToString(" "), id.display)
        assertEquals(0, server.requestCount)
        assertFalse(link.send(Frame.click()))
        link.disconnect()
        expect(Phase.OFFLINE)
        link.confirmComputer(id)
        connect()
        val next = candidate()
        assertEquals(id.display, next.display)
        link.confirmComputer(id)
        assertTrue(phases.tryReceive().isFailure)
        assertEquals(0, server.requestCount)
        assertTrue(frames.tryReceive().isFailure)
        link.confirmComputer(next)
        paired()
    }

    @Test fun cancellationDuringTlsProbeIgnoresLateCallbacks() = loopback {
        endpoint()
        connect()
        expect(Phase.CHECKING_ID)
        link.disconnect()
        expect(Phase.OFFLINE)
        start()
        paired()
        assertEquals(1, server.requestCount)
    }

    @Test fun plaintextServerSeesOnlyTlsAndNeverGetsAFallback() = runBlocking {
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { server ->
            server.soTimeout = 5_000
            val firstByte = async(Dispatchers.IO) {
                server.accept().use { peer ->
                    peer.soTimeout = 5_000
                    val start = peer.getInputStream().read()
                    peer.getOutputStream().write("HTTP/1.1 400 Bad Request\r\n\r\n".toByteArray())
                    start
                }
            }
            val states = Channel<Connection>(Channel.UNLIMITED)
            val observer = object : ControllerSocket.Observer {
                override fun onConnection(connection: Connection) { states.trySend(connection) }
                override fun onReply(reply: Reply) = error("Plaintext must not reach the protocol")
            }
            val link = ControllerSocket(this, {}, server.localPort) { true }
            try {
                link.connect("127.0.0.1", "012345", observer) { error("Unexpected prompt") }
                assertEquals(22, firstByte.await()) // TLS handshake record
                withTimeout(5_000) {
                    assertEquals(Phase.CHECKING_ID, states.receive().phase)
                    assertEquals(Connection(error = "identity_unavailable"), states.receive())
                }
                delay(600)
                assertTrue(states.tryReceive().isFailure)
            } finally {
                link.dispose()
            }
        }
    }

    @Test fun websocketRedirectsNeverReceiveTheCode() = loopback {
        for (scheme in listOf("https", "http")) {
            server.enqueue(MockResponse().setResponseCode(307)
                .addHeader("Location", "$scheme://127.0.0.1:${server.port}/elsewhere"))
            start()
            expect(Phase.CONNECTING)
            assertEquals("incompatible_server", expect(Phase.OFFLINE).error)
        }
        assertEquals(2, server.requestCount)
        assertTrue(log.none { it.startsWith("sent") })
    }

    @Test fun revocationAtConfirmationCannotSendTheCode() = loopback {
        endpoint()
        connect()
        val id = candidate()
        granted = false
        link.confirmComputer(id)
        assertEquals("network_denied", expect(Phase.OFFLINE).error)
        assertEquals(0, server.requestCount)
        assertTrue(frames.tryReceive().isFailure)
    }

    @Test fun wrongIpAndExpiredCertificatesNeverReachConfirmation() = loopback {
        val now = System.currentTimeMillis()
        for (invalid in listOf(
            testCertificate("192.168.7.8").build(),
            testCertificate().validityInterval(now - 120_000, now - 60_000).build()
        )) {
            server.present(invalid)
            connect()
            expect(Phase.CHECKING_ID)
            assertEquals("identity_invalid", expect(Phase.OFFLINE).error)
        }
        assertEquals(0, server.requestCount)
    }

    @Test fun certificateSwapBetweenComparisonAndPairingBlocksEvenTheSameKey() = loopback {
        endpoint()
        connect()
        val id = candidate()
        server.present(testCertificate().keyPair(certificate.keyPair).serialNumber(12345).build())
        link.confirmComputer(id)
        expect(Phase.CONNECTING)
        assertEquals("identity_changed", expect(Phase.OFFLINE).error)
        assertEquals(0, server.requestCount)
        assertTrue(frames.tryReceive().isFailure)
    }

    @Test fun reconnectNeverAcceptsOrPromptsForAChangedComputer() = loopback {
        endpoint()
        endpoint()
        start()
        paired()
        server.present(testCertificate().build())
        assertTrue(link.send(Frame.start()))
        assertEquals(Frame.start().payload, frames.receive())
        expect(Phase.RETRYING)
        expect(Phase.CONNECTING)
        assertEquals("identity_changed", expect(Phase.OFFLINE).error)
        assertEquals(1, server.requestCount)
        assertTrue(frames.tryReceive().isFailure)
        assertEquals(0, prompts)
        start()
        paired()
    }

    @Test fun pairsThenExchangesFramesAndNeverLogsPayloads() = loopback {
        endpoint()
        start()
        assertFalse(link.send(Frame.click()))
        paired()
        assertTrue(link.send(Frame.command("typed content")))
        assertTrue(link.send(Frame.click()))
        assertEquals(Frame.command("typed content").payload, frames.receive())
        assertEquals(Frame.click().payload, frames.receive())
        assertEquals("click_ok", replies.receive().result)
        assertTrue(log.any { it == "sent command" })
        assertTrue(log.none { it.contains("012345") || it.contains("typed content") })
        link.disconnect()
        expect(Phase.OFFLINE)
        assertFalse(link.send(Frame.click()))
    }

    @Test fun oldProtocolDoesNotReceiveThePairingCode() = loopback {
        endpoint(first = """{"ok":true,"type":"hello","from":"server"}""")
        start()
        expect(Phase.CONNECTING)
        assertEquals("incompatible_server", expect(Phase.OFFLINE).error)
        assertTrue(log.none { it.startsWith("sent") })
        assertTrue(frames.tryReceive().isFailure)
    }

    @Test fun pairingErrorsNeverRetry() = loopback {
        listOf("pairing_failed", "controller_busy", "pairing_limited").forEach { error ->
            endpoint(response = """{"ok":false,"error":"$error"}""")
            start()
            expect(Phase.CONNECTING)
            expect(Phase.PAIRING)
            assertEquals(error, expect(Phase.OFFLINE).error)
        }
        delay(600)
        assertEquals(3, server.requestCount)
    }

    @Test fun disconnectCancelsRetriesAndMovementIsNeverReplayed() = loopback {
        endpoint()
        endpoint()
        start()
        paired()
        assertTrue(link.send(Frame.start()))
        assertEquals(Frame.start().payload, frames.receive())
        expect(Phase.RETRYING)
        assertFalse(link.send(Frame.click()))
        paired()
        assertTrue(link.send(Frame.start()))
        assertEquals(Frame.start().payload, frames.receive())
        expect(Phase.RETRYING)
        link.disconnect()
        expect(Phase.OFFLINE)
        delay(600)
        assertEquals(2, server.requestCount)
        assertTrue(frames.tryReceive().isFailure)
    }

    @Test fun stopAllClearsMovementWithoutLosingPairing() = loopback {
        endpoint()
        start()
        paired()
        val move = Frame.tilt(Tilt(0.0, 27.0, 0.017))
        repeat(2) {
            assertTrue(link.send(move))
            assertEquals(move.payload, frames.receive())
        }
        assertFalse(link.send(move))
        assertTrue(link.send(Frame.stopAll()))
        assertEquals(Frame.stopAll().payload, frames.receive())
        val reply = replies.receive()
        assertEquals("inputs_stopped", reply.result)
        assertEquals(Camera.OFF, Camera.STOPPING.onReply(reply))
        assertTrue(link.send(move))
        assertEquals(move.payload, frames.receive())
        assertEquals(1, server.requestCount)
    }

    @Test fun emergencyStopEndsSessionWithoutRetrying() = loopback {
        endpoint()
        start()
        paired()
        assertTrue(link.send(Frame.camera(false)))
        assertEquals("session_ended", expect(Phase.OFFLINE).error)
        delay(600)
        assertEquals(1, server.requestCount)
    }

    @Test fun unacknowledgedMovementDoesNotBackUpOrBlockOtherControls() = loopback {
        endpoint()
        start()
        paired()
        val tilt = Frame.tilt(Tilt(30.0, 0.0, 0.016))
        repeat(2) {
            assertTrue(link.send(tilt))
            assertEquals(tilt.payload, frames.receive())
        }
        assertFalse(link.send(tilt))
        assertTrue(link.send(Frame.click()))
        assertEquals(Frame.click().payload, frames.receive())
    }

    @Test fun stalledGreetingRetriesWithoutDisclosingCode() = loopback(timeoutMs = 13_000) {
        endpoint(first = null)
        endpoint()
        start()
        expect(Phase.CONNECTING)
        expect(Phase.RETRYING)
        assertTrue(frames.tryReceive().isFailure)
        paired()
        assertEquals(2, server.requestCount)
    }

    @Test fun policyCloseAfterPairingEndsSessionWithoutRetrying() = loopback {
        endpoint()
        start()
        paired()
        assertTrue(link.send(Frame.camera(true)))
        assertEquals("session_ended", expect(Phase.OFFLINE).error)
        delay(600)
        assertEquals(1, server.requestCount)
    }

    @Test fun delayedCameraAndInterruptedSpeechCannotRearmInputDuringStop() = loopback {
        endpoint(manual = true)
        start()
        paired()
        val peer = peers.receive()
        assertTrue(link.send(Frame.camera(true)))
        assertEquals(Frame.camera(true).payload, frames.receive())
        assertTrue(link.send(Frame.stopAll()))
        assertEquals(Frame.stopAll().payload, frames.receive())
        assertFalse(link.send(Frame.stopAll()))
        assertFalse(link.send(Frame.click()))
        assertFalse(link.send(Frame.command("new tab")))
        assertFalse(link.send(Frame.tilt(Tilt(14.0, 0.0, 0.016))))
        peer.send("""{"ok":true,"result":"gestures_on"}""")
        peer.send("""{"ok":false,"error":"interrupted"}""")
        peer.send("""{"ok":true,"result":"gestures_off"}""")
        peer.send("""{"ok":true,"result":"inputs_stopped"}""")
        assertTrue(replies.receive().confirmsStop)
        assertTrue(link.send(Frame.click()))
        assertEquals(Frame.click().payload, frames.receive())
    }

    @Test fun busyRepliesDoNotRetireTiltsAndADroppedTiltRetiresExactlyOne() = loopback {
        endpoint(manual = true)
        start()
        paired()
        val peer = peers.receive()
        val tilt = Frame.tilt(Tilt(-14.0, 0.0, 0.016))
        suspend fun move() {
            assertTrue(link.send(tilt))
            assertEquals(tilt.payload, frames.receive())
        }
        move()
        move()
        peer.send("""{"ok":true,"result":"motion_started"}""")
        peer.send("""{"ok":false,"error":"input_busy"}""")
        assertEquals("motion_started", replies.receive().result)
        assertEquals("input_busy", replies.receive().error)
        assertFalse(link.send(tilt))
        peer.send("""{"ok":true,"result":"tilt_angles_ok","dropped":true}""")
        assertEquals("tilt_angles_ok", replies.receive().result)
        move()
        assertFalse(link.send(tilt))
    }

    @Test fun backgroundDisconnectClearsPendingStopAndIgnoresOldReplies() = loopback {
        endpoint(manual = true)
        endpoint()
        start()
        paired()
        val oldPeer = peers.receive()
        assertTrue(link.send(Frame.stopAll()))
        assertEquals(Frame.stopAll().payload, frames.receive())
        oldPeer.send("""{"ok":true,"result":"inputs_stopped"}""")
        link.disconnect()
        expect(Phase.OFFLINE)
        assertFalse(link.send(Frame.click()))
        start()
        paired()
        assertTrue(link.send(Frame.click()))
        assertEquals("click_ok", replies.receive().result)
    }

    @Test fun sessionRejectionDuringStopIsTerminal() = loopback {
        endpoint(manual = true)
        start()
        paired()
        assertTrue(link.send(Frame.stopAll()))
        peers.receive().send("""{"ok":false,"error":"disconnected"}""")
        assertEquals("session_ended", expect(Phase.OFFLINE).error)
        assertFalse(link.send(Frame.click()))
    }

    @Test fun replayModeIsRenegotiatedOnEveryReconnect() = loopback {
        val replay = ack.dropLast(1) + ""","mock_camera":true}"""
        endpoint(response = replay)
        endpoint()
        endpoint(response = replay)
        start()
        paired(mockCamera = true)
        for (next in listOf(false, true)) {
            assertTrue(link.send(Frame.start()))
            assertEquals(Frame.start().payload, frames.receive())
            assertFalse(expect(Phase.RETRYING).mockCamera)
            paired(mockCamera = next)
        }
    }

    @Test fun previewCannotSilentlyChangeToLiveAtAck() = loopback {
        endpoint(response = ack.replace("\"preview\":true", "\"preview\":false"))
        start()
        expect(Phase.CONNECTING)
        expect(Phase.PAIRING)
        assertEquals("incompatible_server", expect(Phase.OFFLINE).error)
    }
}

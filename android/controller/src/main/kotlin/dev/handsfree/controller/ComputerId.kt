package dev.handsfree.controller

import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.Locale
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager
import okhttp3.OkHttpClient

/** A fresh object for each manual attempt, even when the desktop hasn't restarted. */
class ComputerId internal constructor(private val leaf: X509Certificate, host: String) {
    val fingerprint: String
    val display: String

    init {
        leaf.checkValidity()
        if (leaf.subjectX500Principal != leaf.issuerX500Principal || leaf.basicConstraints >= 0) {
            throw CertificateException("Expected a self-signed end-entity certificate")
        }
        leaf.verify(leaf.publicKey)
        // RFC 5280 iPAddress SAN, never a common name or DNS wildcard.
        if (leaf.subjectAlternativeNames?.any { it.getOrNull(0) == 7 && it.getOrNull(1) == host } != true) {
            throw CertificateException("Computer IP does not match")
        }
        if (leaf.extendedKeyUsage?.contains("1.3.6.1.5.5.7.3.1") == false) {
            throw CertificateException("Certificate does not allow TLS server authentication")
        }
        fingerprint = MessageDigest.getInstance("SHA-256").digest(leaf.encoded)
            .joinToString("") { "%02X".format(Locale.ROOT, it.toInt() and 0xff) }
        display = fingerprint.take(16).chunked(4).joinToString(" ")
    }

    /** No platform roots or persistent keystore. Re-check an expiring pin on every reconnect. */
    internal fun pinnedClient(base: OkHttpClient): OkHttpClient {
        leaf.checkValidity()
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setCertificateEntry("computer", leaf)
        }
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(store)
        val trust = factory.trustManagers.filterIsInstance<X509TrustManager>().singleOrNull()
            ?: throw CertificateException("No unique device trust manager")
        return base.withTrust(object : X509TrustManager by trust {
            override fun checkServerTrusted(chain: Array<out X509Certificate>, authType: String) {
                // Trust stores and public-key pins alone can accept a reissued
                // certificate. Require the entire user-confirmed DER leaf.
                if (chain.isEmpty() || !leaf.encoded.contentEquals(chain[0].encoded)) {
                    throw CertificateException("Computer ID changed")
                }
                chain[0].checkValidity()
                trust.checkServerTrusted(chain, authType)
            }
        })
    }
}

/** The probe always aborts the handshake. No HTTP or WebSocket data can follow it. */
internal class ComputerProbe(private val host: String) : X509TrustManager {
    @Volatile var candidate: ComputerId? = null
        private set
    @Volatile var receivedCertificate = false
        private set

    override fun checkServerTrusted(chain: Array<out X509Certificate>, authType: String) {
        receivedCertificate = true
        val leaf = chain.firstOrNull() ?: throw CertificateException("Missing certificate")
        try {
            candidate = ComputerId(leaf, host)
        } catch (error: GeneralSecurityException) {
            throw CertificateException("Invalid computer certificate", error)
        }
        throw CertificateException("Waiting for user confirmation")
    }

    override fun checkClientTrusted(chain: Array<out X509Certificate>, authType: String) {
        throw CertificateException("Client authentication is unsupported")
    }

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

/** A new context prevents session resumption across attempts. Keep OkHttp's hostname checks. */
internal fun OkHttpClient.withTrust(trust: X509TrustManager): OkHttpClient {
    val context = SSLContext.getInstance("TLS")
    context.init(null, arrayOf(trust), null)
    return newBuilder().sslSocketFactory(context.socketFactory, trust).build()
}

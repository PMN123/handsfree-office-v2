import CryptoKit
import Foundation
import os
import Security

/// A distinct confirmation is required even when the same computer is selected twice.
struct ComputerIdentity: Equatable, Sendable {
    let attempt: UUID
    let certificate: Data
    let fullFingerprint: String

    init(attempt: UUID, certificate: Data) {
        self.attempt = attempt
        self.certificate = certificate
        self.fullFingerprint = SHA256.hash(data: certificate).map { String(format: "%02X", $0) }.joined()
    }

    var groups: [String] {
        stride(from: 0, to: fullFingerprint.count, by: 4).map {
            String(fullFingerprint.dropFirst($0).prefix(4))
        }
    }

    var shortFingerprint: String { groups.prefix(4).joined(separator: " ") }
}

/// Each connection owns a new delegate and session, including every reconnect.
/// The discovery session records a validated candidate and always cancels the
/// challenge. Only a confirmed, byte-for-byte match can authorize transport.
nonisolated final class ComputerTLS: NSObject, URLSessionTaskDelegate, Sendable {
    private let host: String
    private let pin: Data?
    private let checked = OSAllocatedUnfairLock<Result<Data, LinkIssue>?>(initialState: nil)
    var result: Result<Data, LinkIssue>? { checked.withLock { $0 } }

    init(host: String, pin: Data?) {
        self.host = host
        self.pin = pin
    }

    func session() -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.waitsForConnectivity = false
        config.tlsMinimumSupportedProtocolVersion = .TLSv12
        config.httpShouldSetCookies = false
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }

    static func discover(_ endpoint: Endpoint) async throws -> Data {
        let delegate = ComputerTLS(host: endpoint.host, pin: nil)
        let session = delegate.session()
        defer { session.invalidateAndCancel() }
        guard let url = URL(string: "https://\(endpoint.host):8765/") else { throw LinkIssue.invalidAddress }
        var request = URLRequest(url: url, timeoutInterval: 10)
        request.httpMethod = "HEAD"
        do {
            _ = try await session.data(for: request)
        } catch {
            try Task.checkCancellation()
            // Candidate discovery deliberately ends at the trust challenge.
            guard let result = delegate.result else { throw LinkIssue.unreachable }
            return try result.get()
        }
        // Never accept a transport which skipped our trust challenge.
        throw LinkIssue.invalidCertificate
    }

    static func validate(_ trust: SecTrust, host: String, pin: Data?) throws -> Data {
        // Standard server SSL policy checks the IP SAN, validity interval,
        // intended use and signature. Do not fetch external issuers or use
        // system roots for this per-run, self-signed desktop certificate.
        guard SecTrustSetNetworkFetchAllowed(trust, false) == errSecSuccess,
              SecTrustSetPolicies(trust, SecPolicyCreateSSL(true, host as CFString)) == errSecSuccess,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate],
              let leaf = chain.first else { throw LinkIssue.invalidCertificate }
        let der = SecCertificateCopyData(leaf) as Data
        if let pin, der != pin { throw LinkIssue.certificateChanged }
        guard SecTrustSetAnchorCertificates(trust, [leaf] as CFArray) == errSecSuccess,
              SecTrustSetAnchorCertificatesOnly(trust, true) == errSecSuccess,
              SecTrustEvaluateWithError(trust, nil) else { throw LinkIssue.invalidCertificate }
        return der
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping @Sendable (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let space = challenge.protectionSpace
        do {
            guard space.authenticationMethod == NSURLAuthenticationMethodServerTrust,
                  space.host == host, space.port == 8765,
                  let trust = space.serverTrust else { throw LinkIssue.invalidCertificate }
            let certificate = try Self.validate(trust, host: host, pin: pin)
            let approved = checked.withLock { result in
                if case .failure = result { return false }
                result = .success(certificate)
                return pin != nil
            }
            guard approved else {
                completionHandler(.cancelAuthenticationChallenge, nil)
                return
            }
            completionHandler(.useCredential, URLCredential(trust: trust))
        } catch {
            let issue = error as? LinkIssue ?? .invalidCertificate
            checked.withLock { $0 = .failure(issue) }
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping @Sendable (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        urlSession(session, didReceive: challenge, completionHandler: completionHandler)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        checked.withLock { $0 = .failure(.incompatible) }
        completionHandler(nil)
    }
}

@MainActor
final class PinnedSocket: ControllerSocket {
    private let tls: ComputerTLS
    private let session: URLSession
    private let task: URLSessionWebSocketTask

    init(_ endpoint: Endpoint, pin: Data) {
        tls = ComputerTLS(host: endpoint.host, pin: pin)
        session = tls.session()
        task = session.webSocketTask(with: endpoint.url)
        task.maximumMessageSize = 16_384
    }

    var certificate: Result<Data, LinkIssue>? { tls.result }
    var closeCode: URLSessionWebSocketTask.CloseCode { task.closeCode }
    var closeReason: Data? { task.closeReason }
    func resume() { task.resume() }
    func cancel(with code: URLSessionWebSocketTask.CloseCode, reason: Data?) {
        task.cancel(with: code, reason: reason)
        session.invalidateAndCancel()
    }
    func receive(completionHandler: @escaping @Sendable (Result<URLSessionWebSocketTask.Message, Error>) -> Void) {
        task.receive(completionHandler: completionHandler)
    }
    func send(_ message: URLSessionWebSocketTask.Message, completionHandler: @escaping @Sendable (Error?) -> Void) {
        task.send(message, completionHandler: completionHandler)
    }
    func sendPing(pongReceiveHandler: @escaping @Sendable (Error?) -> Void) {
        task.sendPing(pongReceiveHandler: pongReceiveHandler)
    }
}

import Foundation
import Security
import Testing
@testable import ControllerCore

// Evaluate these synthetic public certificates at a fixed point in their
// validity window. The application always uses the current system time.
private let referenceDate = Date(timeIntervalSince1970: 1_798_363_904)

private func makeTrust(_ data: Data, on date: Date = referenceDate) throws -> SecTrust {
    let certificate = try #require(SecCertificateCreateWithData(nil, data as CFData))
    var result: SecTrust?
    let status = SecTrustCreateWithCertificates(certificate, SecPolicyCreateBasicX509(), &result)
    try #require(status == errSecSuccess)
    let trust = try #require(result)
    let configured = SecTrustSetVerifyDate(trust, date as CFDate)
    try #require(configured == errSecSuccess)
    return trust
}

@Test func desktopIDUsesAllCertificateBytesAndUppercaseGroups() {
    let identity = ComputerIdentity(attempt: UUID(), certificate: good)
    #expect(identity.fullFingerprint == "BDB5AC577D7CD30B516FAC9673855E04B0009A2F36B012C40A49CCDAE851D157")
    #expect(identity.shortFingerprint == "BDB5 AC57 7D7C D30B")
    #expect(identity.groups.count == 16)
    #expect(identity.groups.joined() == identity.fullFingerprint)
}

@Test func trustRequiresValidServerIPAndExactLeaf() throws {
    for ip in ["127.0.0.1", "10.0.2.2"] {
        let candidate = try ComputerTLS.validate(makeTrust(good), host: ip, pin: nil)
        #expect(candidate == good)
        let verified = try ComputerTLS.validate(makeTrust(good), host: ip, pin: candidate)
        #expect(verified == good)
    }
    #expect(throws: LinkIssue.certificateChanged) {
        try ComputerTLS.validate(makeTrust(changed), host: "127.0.0.1", pin: good)
    }
    #expect(throws: LinkIssue.invalidCertificate) {
        try ComputerTLS.validate(makeTrust(good), host: "10.0.0.1", pin: good)
    }
}

@Test func wrongIdentityTypeOrPurposeFailsDiscoveryAndPinning() throws {
    for leaf in [cnOnly, dns, wrongEKU] {
        for pin: Data? in [nil, leaf] {
            #expect(throws: LinkIssue.invalidCertificate) {
                try ComputerTLS.validate(makeTrust(leaf), host: "127.0.0.1", pin: pin)
            }
        }
    }
}

@Test func expiredAndFutureCertificatesFailEvenWhenPinned() throws {
    for offset: TimeInterval in [-604_800, 604_800] {
        #expect(throws: LinkIssue.invalidCertificate) {
            try ComputerTLS.validate(makeTrust(good, on: referenceDate.addingTimeInterval(offset)),
                                     host: "127.0.0.1", pin: good)
        }
    }
}

// Public DER only. Self-signed P-256, 25–29 Dec 2026, CN 127.0.0.1.
// The first two have both IP SANs and serverAuth. The remaining three
// have no SAN, an IP entered as a DNS name, and clientAuth only.
private let good = Data(base64Encoded: """
MIIBZTCCAQygAwIBAgIUeBPv+WlwzASE55lqkG3czXcIj9AwCgYIKoZIzj0EAwIwFDESMBAGA1UEAwwJ
MTI3LjAuMC4xMB4XDTI2MTIyNTA5MjY1OFoXDTI2MTIyOTA5MjY1OFowFDESMBAGA1UEAwwJMTI3LjAu
MC4xMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE1YY/CtXmr5UefowpmGqHoVD0S5cJxDabmbKKD6D1
d9Gcu3OD607FF6ehCO6xJdFzCLExNYG3b44Z2RJlQ2GDraM8MDowDAYDVR0TAQH/BAIwADATBgNVHSUE
DDAKBggrBgEFBQcDATAVBgNVHREEDjAMhwQKAAIChwR/AAABMAoGCCqGSM49BAMCA0cAMEQCIADwNFFI
972PPqgpKq4Mgzl00eEJiS1ssyvONU+7u/EoAiB8Kd1jML1nRzZu58aYCK1DqnHzwwxA7hS6ku9CdupI
ag==
""", options: .ignoreUnknownCharacters)!

private let changed = Data(base64Encoded: """
MIIBZjCCAQygAwIBAgIUKqmacaXvjlzi+FNH0X42raCJJX0wCgYIKoZIzj0EAwIwFDESMBAGA1UEAwwJ
MTI3LjAuMC4xMB4XDTI2MTIyNTA5MjY1OFoXDTI2MTIyOTA5MjY1OFowFDESMBAGA1UEAwwJMTI3LjAu
MC4xMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEZItNxcUa4G6yhvT5XvnDsu2sKhseQjL6svQraxSC
/GmzVw41VVgYMYKHOQc5F7/vF3BDpClzx9Qzwe3LBOpXn6M8MDowDAYDVR0TAQH/BAIwADATBgNVHSUE
DDAKBggrBgEFBQcDATAVBgNVHREEDjAMhwQKAAIChwR/AAABMAoGCCqGSM49BAMCA0gAMEUCIDr2kRCK
4jPJPyP2J+daAjoBP4KKcB/kaSUbW+pGmklxAiEAuvRQm1IABQ0MvIuOWygth+0KerJSGX5DrgyVfNnC
nx8=
""", options: .ignoreUnknownCharacters)!

private let cnOnly = Data(base64Encoded: """
MIIBTTCB9aADAgECAhQmCTFPIjVWh8rb+e7sN5FWlRxG7TAKBggqhkjOPQQDAjAUMRIwEAYDVQQDDAkx
MjcuMC4wLjEwHhcNMjYxMjI1MDkyNjU4WhcNMjYxMjI5MDkyNjU4WjAUMRIwEAYDVQQDDAkxMjcuMC4w
LjEwWTATBgcqhkjOPQIBBggqhkjOPQMBBwNCAATzT9lAdf0jyhTGyhVZmRETp5DAEe58s6ZAjmASdDgO
BckNsH+gDqveCuDaHkYqYoZKr6gVXwiXDgT6XTo0BngvoyUwIzAMBgNVHRMBAf8EAjAAMBMGA1UdJQQM
MAoGCCsGAQUFBwMBMAoGCCqGSM49BAMCA0cAMEQCIEXxNwnXQiTU+8coY23Mu7sXysj5x8im2cnuzyiC
TWQsAiBoeeNp16jx/P2KA4gZ6rBwtwx5OIzQ2QRuwc872lqB+w==
""", options: .ignoreUnknownCharacters)!

private let dns = Data(base64Encoded: """
MIIBZTCCAQugAwIBAgIUdKbCKoT45kNge8QKdqrGUaOkrlIwCgYIKoZIzj0EAwIwFDESMBAGA1UEAwwJ
MTI3LjAuMC4xMB4XDTI2MTIyNTA5MjY1OFoXDTI2MTIyOTA5MjY1OFowFDESMBAGA1UEAwwJMTI3LjAu
MC4xMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE7K6MX+rQL5EylmFzM3NJKxExJ6BJgrdWlhy2tGX1
gMXk0krtvYY/R11AlZoyyRilYS+cZHFroKGbvAoK4aq5J6M7MDkwDAYDVR0TAQH/BAIwADATBgNVHSUE
DDAKBggrBgEFBQcDATAUBgNVHREEDTALggkxMjcuMC4wLjEwCgYIKoZIzj0EAwIDSAAwRQIgO57d/gln
ndxLg7mavNStVGhAGkhmVDSOMTUmlYA2f9MCIQCzmxTVW83ADPtdr59IWEVR4YGCgCep7QH6AORuHhs6
AA==
""", options: .ignoreUnknownCharacters)!

private let wrongEKU = Data(base64Encoded: """
MIIBZzCCAQygAwIBAgIUEVC71D6bkmEXuQm7R35AvW1iZC4wCgYIKoZIzj0EAwIwFDESMBAGA1UEAwwJ
MTI3LjAuMC4xMB4XDTI2MTIyNTA5MjY1OFoXDTI2MTIyOTA5MjY1OFowFDESMBAGA1UEAwwJMTI3LjAu
MC4xMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEnfJQa2i7RFVUV4Dkg0y0TJgIOFv4Lif14b7TxE6l
0E+sco13jXU5XrWhlH48P1Hb75ajjhc++gVuq1b8sIEE9aM8MDowDAYDVR0TAQH/BAIwADATBgNVHSUE
DDAKBggrBgEFBQcDAjAVBgNVHREEDjAMhwQKAAIChwR/AAABMAoGCCqGSM49BAMCA0kAMEYCIQDIjM7Q
21gbRzB5UKRFMysZuAWzdxCD5T8/DHipTpWfAwIhAMaE2fBPl30rnfGKxpd3CGknNPrXRduJ2MD6zL8K
deh6
""", options: .ignoreUnknownCharacters)!

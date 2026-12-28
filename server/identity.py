"""One short-lived TLS identity per desktop run, with no system trust changes."""
import secrets
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


@dataclass(frozen=True)
class Identity:
    context: ssl.SSLContext
    fingerprint: str

    @property
    def computer_id(self):
        return " ".join(self.fingerprint[i:i+4] for i in range(0, 16, 4))


def create_identity(hosts):
    # Android emulators route 10.0.2.2 to the developer host's loopback.
    # These names are for certificate validation. They do not affect binding.
    addresses = {IPv4Address(ip) for ip in (*hosts, "127.0.0.1", "10.0.2.2")}
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "HandsFree")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=24))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip) for ip in sorted(addresses)]),
                       critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False,
        ), critical=True)
        .sign(key, hashes.SHA256())
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # SSLContext requires a path. Only an encrypted copy of the key touches
    # disk, and the temporary directory is removed before the listener starts.
    password = secrets.token_urlsafe(32).encode("ascii")
    with TemporaryDirectory(prefix="handsfree-") as tmp:
        bundle = Path(tmp) / "identity.pem"
        bundle.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(password),
        ))
        context.load_cert_chain(bundle, password=password)
    return Identity(context, cert.fingerprint(hashes.SHA256()).hex().upper())

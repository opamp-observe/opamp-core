# Copyright 2026 opamp.info
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tests for consumer certificate expiry and CSR utilities."""

# ruff: noqa: S101

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from cryptography.x509.oid import NameOID

from opamp_consumer.certificate_utils import generate_csr, get_certificate_expiry_date

TEST_COMMON_NAME = "consumer.example.test"
TEST_DNS_NAME = "agent.example.test"
TEST_PASSWORD = b"test-passphrase"
TEST_KEY_SIZE = 2048
TEST_PUBLIC_EXPONENT = 65537
CERTIFICATE_LIFETIME_DAYS = 30
CERTIFICATE_START_OFFSET_DAYS = 1


def _make_certificate() -> x509.Certificate:
    """Create a self-signed certificate with a predictable UTC expiry for tests."""
    private_key = rsa.generate_private_key(
        public_exponent=TEST_PUBLIC_EXPONENT, key_size=TEST_KEY_SIZE
    )
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, TEST_COMMON_NAME)])
    issued_at = datetime.now(UTC).replace(microsecond=0)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(issued_at - timedelta(days=CERTIFICATE_START_OFFSET_DAYS))
        .not_valid_after(issued_at + timedelta(days=CERTIFICATE_LIFETIME_DAYS))
        .sign(private_key, hashes.SHA256())
    )


@pytest.mark.parametrize("encoding", [serialization.Encoding.PEM, serialization.Encoding.DER])
def test_get_certificate_expiry_date_reads_certificate_and_logs_debug_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, encoding: serialization.Encoding
) -> None:
    """Return the certificate's UTC expiry from PEM or DER and emit only debug results."""
    certificate = _make_certificate()
    certificate_path = tmp_path / "certificate.crt"
    certificate_path.write_bytes(certificate.public_bytes(encoding))

    with caplog.at_level(logging.DEBUG, logger="opamp_consumer.certificate_utils"):
        expiry_date = get_certificate_expiry_date(certificate_path)

    assert expiry_date == certificate.not_valid_after_utc
    assert expiry_date.tzinfo == UTC
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.DEBUG
    assert expiry_date.isoformat() in caplog.records[0].message


def test_get_certificate_expiry_date_rejects_invalid_certificate(tmp_path: Path) -> None:
    """Reject certificate bytes that cannot be decoded as DER or PEM."""
    certificate_path = tmp_path / "invalid.crt"
    certificate_path.write_bytes(b"invalid certificate")

    with pytest.raises(ValueError):
        get_certificate_expiry_date(certificate_path)


def test_generate_csr_writes_signed_pem_with_dns_names_and_debug_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Create a verifiable RSA CSR with the requested subject and DNS name."""
    private_key = rsa.generate_private_key(
        public_exponent=TEST_PUBLIC_EXPONENT, key_size=TEST_KEY_SIZE
    )
    private_key_path = tmp_path / "private.pem"
    private_key_path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    csr_path = tmp_path / "request.csr"

    with caplog.at_level(logging.DEBUG, logger="opamp_consumer.certificate_utils"):
        result_path = generate_csr(
            private_key_path, csr_path, TEST_COMMON_NAME, dns_names=[TEST_DNS_NAME]
        )

    csr = x509.load_pem_x509_csr(csr_path.read_bytes())
    assert result_path == csr_path
    assert csr.is_signature_valid
    assert csr.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == TEST_COMMON_NAME
    assert csr.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(
        x509.DNSName
    ) == [TEST_DNS_NAME]
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.DEBUG
    assert str(csr_path) in caplog.records[0].message
    assert csr_path.read_text(encoding="ascii") in caplog.records[0].message


def test_generate_csr_supports_encrypted_ed25519_key_without_dns_names(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Sign with an encrypted Ed25519 key and omit the optional DNS extension."""
    private_key = ed25519.Ed25519PrivateKey.generate()
    private_key_path = tmp_path / "encrypted.pem"
    private_key_path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(TEST_PASSWORD),
        )
    )
    csr_path = tmp_path / "request.csr"

    with caplog.at_level(logging.DEBUG, logger="opamp_consumer.certificate_utils"):
        generate_csr(private_key_path, csr_path, TEST_COMMON_NAME, password=TEST_PASSWORD)

    csr = x509.load_pem_x509_csr(csr_path.read_bytes())
    assert csr.is_signature_valid
    assert len(csr.extensions) == 0
    assert TEST_PASSWORD.decode() not in caplog.text


def test_generate_csr_rejects_empty_common_name(tmp_path: Path) -> None:
    """Reject a blank subject before reading private key material or writing a CSR."""
    csr_path = tmp_path / "request.csr"

    with pytest.raises(ValueError, match="common_name"):
        generate_csr(tmp_path / "missing.pem", csr_path, " ")

    assert not csr_path.exists()

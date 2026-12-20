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

"""Certificate expiry lookup and certificate signing request creation."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed448, ed25519
from cryptography.x509.oid import NameOID

LOGGER = logging.getLogger(__name__)
PEM_CERTIFICATE_MARKER = b"-----BEGIN CERTIFICATE-----"


def get_certificate_expiry_date(certificate_path: str | Path) -> datetime:
    """Read a PEM or DER certificate at certificate_path and return its UTC expiry."""
    resolved_path = Path(certificate_path)
    certificate_bytes = resolved_path.read_bytes()
    if PEM_CERTIFICATE_MARKER in certificate_bytes:
        certificate = x509.load_pem_x509_certificate(certificate_bytes)
    else:
        certificate = x509.load_der_x509_certificate(certificate_bytes)
    expiry_date = certificate.not_valid_after_utc
    LOGGER.debug("Certificate at %s expires at %s", resolved_path, expiry_date.isoformat())
    return expiry_date


def generate_csr(
    private_key_path: str | Path,
    csr_path: str | Path,
    common_name: str,
    *,
    dns_names: Iterable[str] = (),
    password: bytes | None = None,
) -> Path:
    """Sign a PEM CSR for common_name with the existing key and write it to csr_path.

    dns_names adds optional subject alternative DNS names. password unlocks an
    encrypted PEM private key; it is never included in logs.
    """
    if not common_name.strip():
        raise ValueError("common_name must not be empty")

    private_key = serialization.load_pem_private_key(
        Path(private_key_path).read_bytes(), password=password
    )
    csr_builder = x509.CertificateSigningRequestBuilder().subject_name(
        x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])
    )
    alternative_names = tuple(dns_names)
    if alternative_names:
        csr_builder = csr_builder.add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName(dns_name) for dns_name in alternative_names]
            ),
            critical=False,
        )

    signing_algorithm = (
        None
        if isinstance(private_key, (ed25519.Ed25519PrivateKey, ed448.Ed448PrivateKey))
        else hashes.SHA256()
    )
    csr = csr_builder.sign(private_key, signing_algorithm)
    csr_pem = csr.public_bytes(serialization.Encoding.PEM)
    resolved_path = Path(csr_path)
    resolved_path.write_bytes(csr_pem)
    LOGGER.debug(
        "Generated CSR at %s for %s:\n%s", resolved_path, common_name, csr_pem.decode("ascii")
    )
    return resolved_path
